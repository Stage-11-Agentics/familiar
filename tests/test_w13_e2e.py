"""Wave 13 end to end: a session driven as the phone drives it, over the WebSocket, through the real server and the
real gated listener (`gate.GatedListener` over `gate.GatedEngine`) with test_w13_gate's scripted models and scripted
Jev. The transcript is a script heard as its audio is sent (`--stt script:`); a room's clocks are cut to seconds."""
import asyncio
import json
import threading
from collections.abc import Awaitable, Callable
from dataclasses import replace

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w13_gate import (
    ASK,
    ASKED,
    FACT,
    FAILS,
    HAIKU,
    KEEP,
    LINE,
    OPUS,
    PENDING,
    QUICK_FACT,
    Model,
    Rig,
    dossier_folder,
    reads_dossier,
    said,
    turns,
)

from familiar import engines, gate, protocol, server
from familiar import listener as fl
from familiar.store import Session

RATE = 16000
START = {"realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file", "sample_rate": RATE,
         "start_id": "e2e-1"}
FAST = fl.Rules(pause_gap=0.4, min_speech_for_pause=3.0, interval=60.0, card_gap=1.0, retry_after=1.0,
                decide_within=20.0)
WAIT_S = 8.0          # the longest anything is waited for
WRITER_S = 0.5        # the writer answers this long after it is asked: ten ticks after the quick card
DEMO = '{"kind": "question", "text": "Ask how long the demo ran over."}'
FLIGHT = '{"kind": "remember", "text": "His flight back is on Sunday."}'
SHADOWED = '{"kind": "fact", "text": "The shadow would say it was the Lisbon group."}'


@pytest.fixture(autouse=True)
def room_clock(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.delenv("FAMILIAR_DECIDE_BY", raising=False)
    monkeypatch.delenv("FAMILIAR_PEOPLE", raising=False)
    monkeypatch.setattr(server, "TICK_EVERY", 0.05)
    monkeypatch.setattr(gate, "GATE_WAIT_S", 1.0)
    monkeypatch.setattr(gate, "GATE_KEEP_S", 10.0)
    monkeypatch.setattr(gate, "PRIVATE_GAP_S", 30.0)


def text(card: str) -> str:
    return json.loads(card)["text"]


class Room(Rig):
    """test_w13_gate's Rig on the room's clock (`FAST`), its writer a little slower than the deciding model, and any
    model held until the test lets its answer land."""

    def __init__(self, by: str, **kw):
        super().__init__(by, **kw)
        self.opus.delay = WRITER_S
        self.held: list[threading.Event] = []

    @staticmethod
    def _engine(cls, decide: Model, compose: Model | None):
        engine = Rig._engine(cls, decide, compose)
        engine.rules = FAST
        return engine

    def hold(self, model: Model) -> threading.Event:
        """The model is counted as asked at once, and answers once the event is set."""
        go, asked = threading.Event(), model.call

        def call(request: dict) -> fl.Answer:
            answer = asked(request)
            go.wait(WAIT_S)
            return answer

        model.call = call
        self.held.append(go)
        return go

    def free(self) -> None:
        for go in self.held:
            go.set()

    def asked(self) -> tuple[int, int, int, int]:
        """Calls begun: the deciding model, the writer, the shadow, and Jev's looks."""
        return len(self.haiku.requests), len(self.opus.requests), len(self.shadow.requests), len(self.jev.states)

    def spaced(self) -> bool:
        """Inside the card spacing on the server's clock: an open would wait."""
        return self.engine.spaced(asyncio.get_running_loop().time())


class Phone:
    """The phone's side of one session: what it sends, and every message the server sent it, in order."""

    def __init__(self, client: TestClient, ws: aiohttp.ClientWebSocketResponse):
        self.client, self.ws = client, ws
        self.got: list[dict] = []
        self.sample = 0
        self.sid = ""
        self.reader = asyncio.ensure_future(self._read())

    async def _read(self) -> None:
        async for msg in self.ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                self.got.append(json.loads(msg.data))

    def of(self, type_: str, since: int = 0, **match) -> list[dict]:
        return [m for m in self.got[since:]
                if m.get("type") == type_ and all(m.get(k) == v for k, v in match.items())]

    async def until(self, what: str, check: Callable[[], object]) -> None:
        loop = asyncio.get_running_loop()
        end = loop.time() + WAIT_S
        while not check():
            assert loop.time() < end, f"waited {WAIT_S} s for {what}"
            await asyncio.sleep(0.02)

    async def wait(self, type_: str, since: int = 0, **match) -> dict:
        """The first such message at or after `since`, once it has come."""
        await self.until(f"{type_} {match}", lambda: self.of(type_, since, **match))
        return self.of(type_, since, **match)[0]

    async def send(self, type_: str, **fields) -> int:
        """Sends a message; returns where what follows it begins in `got`."""
        mark = len(self.got)
        await self.ws.send_json({"type": type_, **fields})
        return mark

    async def speak(self, until: float, lines: int) -> None:
        """Audio up to `until` seconds of the session, then waits until `lines` transcript lines have come in all."""
        end = int(until * RATE)
        while self.sample < end:
            n = min(RATE, end - self.sample)
            await self.ws.send_bytes(protocol.pack_frame(self.sample, b"\x10\x00" * n))
            self.sample += n
        await self.until(f"{lines} lines", lambda: len(self.of("transcript")) >= lines)

    async def switch(self, by: str, *, answer: str | None = None, jev: bool = True) -> None:
        """`decide`: its event says who decides now, and the status after it says so too."""
        mark = await self.send("decide", by=by)
        event = await self.wait("event", mark, kind="decide")
        assert event["by"] == (answer or by)
        status = await self.wait("status", self.got.index(event))
        assert (status["decide_by"], status["jev"]) == (answer or by, jev)

    def rows(self, name: str) -> list[dict]:
        found = Session.find(self.sid)
        path = found.path / name if found is not None else None
        if path is None or not path.exists():
            return []
        return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]

    def decisions(self, **want) -> list[dict]:
        return [d for d in self.rows("decisions.jsonl") if all(d.get(k) == v for k, v in want.items())]

    async def looked(self, audio_end: float) -> None:
        """Waits until Jev's look at the line that ended at `audio_end` has its row."""
        await self.until(f"the look at {audio_end}", lambda: self.decisions(trigger="line", audio_end=audio_end))

    async def stop(self) -> None:
        mark = await self.send("stop")
        await self.wait("stopped", mark)


def play(tmp_path, room: Room, talk: list, by: str, scenario: Callable[[Phone], Awaitable[None]]) -> Phone:
    """One session on a server whose transcript is `talk`, and whose listener is the room's."""
    ref = tmp_path / "talk.json"
    ref.write_text(json.dumps({"turns": turns(talk)}))
    hub = server.Hub(engines.stt_factory(f"script:{ref}"), lambda info: room.listener)

    async def run() -> Phone:
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = Phone(client, await client.ws_connect("/ws"))
            try:
                await phone.send("start", **START, decide_by=by)
                phone.sid = (await phone.wait("started"))["session_id"]
                await scenario(phone)
            finally:
                room.free()
                await phone.ws.close()
                phone.reader.cancel()
            return phone

    return asyncio.run(run())


# --- one session, all three ways --------------------------------------------------------------------------------

ROOM = [
    (0.0, 4.0, "Morning. Did you catch the keynote, or were you still on the train?"),
    (4.5, 8.0, "Still on the train. I heard the demo went long."),
    (9.0, 13.0, "Who first proposed that benchmark? I can't remember the name."),
    (14.0, 18.0, "You should talk to Imre Vasko about it, he ran the follow-up."),
    (19.0, 24.0, "Good idea. My flight back is on Sunday, so there is time."),
    (25.0, 29.0, "Right, I should find coffee before the next session starts."),
]


def test_one_session_switched_through_all_three_ways(tmp_path):
    room = Room("model", haiku={"demo went long": DEMO, "can't remember": QUICK_FACT, "flight back": FLIGHT},
                opus={"can't remember": FACT, "You should talk to": KEEP}, shadow={"can't remember": SHADOWED})

    async def scenario(phone: Phone) -> None:
        # model: the deciding model at its pause; Jev looks on
        await phone.speak(8.0, 2)
        await phone.wait("card", text=text(DEMO))
        await phone.looked(8.0)
        assert room.opus.requests == [] and room.shadow.requests == []
        # jev: the gate, the quick card, then the writer's in its place; the deciding model shadows
        await phone.switch("jev")
        await phone.until("the card spacing", lambda: not room.spaced())
        mark = len(phone.got)
        await phone.speak(13.0, 3)
        quick = await phone.wait("card", mark, text=text(QUICK_FACT))
        wrote = await phone.wait("card", mark, text=text(FACT))
        (gate, *_) = phone.of("listener", mark, state="thinking", trigger="gate")
        # (F60) the quick card takes the pending card's place (talk mode too), the writer's the quick card's
        assert (quick["replaces"], wrote["replaces"]) == (gate["id"], quick["id"]) and gate.get("jev")
        assert phone.got.index(quick) < phone.got.index(wrote)
        await phone.until("the shadow's row", lambda: phone.decisions(by="model", role="shadow"))
        # both: Jev's gate and the deciding model's own pause, one spacing
        await phone.switch("both")
        await phone.until("the card spacing", lambda: not room.spaced())
        mark = len(phone.got)
        await phone.speak(18.0, 4)
        keep = await phone.wait("card", mark, text=text(KEEP))   # the writer's at Jev's gate, with no quick card:
        assert keep.get("replaces") in {m["id"] for m in phone.of("listener", mark, state="thinking", trigger="gate")}
        await phone.until("the card spacing", lambda: not room.spaced())
        await phone.speak(24.0, 5)
        await phone.wait("card", mark, text=text(FLIGHT))
        # model again
        await phone.switch("model")
        mark = len(phone.got)
        await phone.speak(29.0, 6)
        await phone.looked(29.0)
        await phone.wait("listener", mark, state="done")
        await phone.until("the listener at rest", lambda: not room.listener.working)
        await phone.stop()
        page = await phone.client.get("/compare", params={"session": phone.sid})
        assert page.status == 200 and page.content_type == "text/html" and phone.sid in await page.text()

    phone = play(tmp_path, room, ROOM, "model", scenario)
    cards = phone.of("card")
    assert [c["text"] for c in cards] == [text(DEMO), text(QUICK_FACT), text(FACT), text(KEEP), text(FLIGHT)]
    assert text(SHADOWED) not in json.dumps(phone.got) and room.shadow.requests   # asked, and never shown
    decisions = phone.rows("decisions.jsonl")
    # Jev's look at each line: logged only while the model decides, deciding while Jev does
    lines = sorted((d["audio_end"], d["by"], d["role"]) for d in decisions if d["trigger"] == "line")
    assert lines == [(4.0, "jev", "shadow"), (8.0, "jev", "shadow"), (13.0, "jev", "decide"), (18.0, "jev", "decide"),
                     (24.0, "jev", "decide"), (29.0, "jev", "shadow")]
    assert all(d["listener_id"] is None and d["card_id"] is None for d in decisions if d["trigger"] == "line")
    # the deciding model: deciding at its pauses, except while Jev decides, when it is the shadow and shows nothing
    model = [(d["audio_end"], d["role"], d["trigger"], d["shown"]) for d in decisions if d["by"] == "model"]
    assert model == [(8.0, "decide", "pause", True), (13.0, "shadow", "pause", False), (24.0, "decide", "pause", True),
                     (29.0, "decide", "pause", False)]
    for d in decisions:
        if d["by"] == "model":
            assert (d["listener_id"] is None) == (d["role"] == "shadow")
    shown = {d["card_id"]: d for d in decisions if d.get("shown")}
    assert set(shown) == {c["id"] for c in cards}
    assert [shown[c["id"]]["by"] for c in cards] == ["model", "jev", "jev", "jev", "model"]
    # the gate, a row for each model asked: the quick card, then the writer's in its place; in `both` the quick
    # model said nothing beside the writer's card
    gates = [d for d in decisions if d["trigger"] == "gate"]
    assert [(d["step"], d["model"], d["choice"], d["shown"], d["audio_end"]) for d in gates] == [
        ("quick", HAIKU, "fact", True, 13.0), ("write", OPUS, "fact", True, 13.0),
        ("quick", HAIKU, "nothing", False, 18.0), ("write", OPUS, "remember", True, 18.0)]
    assert [d["gate"]["choice"] for d in gates] == ["unsure_fact"] * 2 + ["worth_keeping"] * 2
    assert [d["card_id"] for d in gates] == [cards[1]["id"], cards[2]["id"], None, cards[3]["id"]]
    assert gates[1]["replaces"] == cards[1]["id"] and all("replaces" not in d for d in (gates[0], *gates[2:]))
    ids = [d["listener_id"] for d in gates]             # the quick card and the writer's went out as two requests
    assert all(ids) and ids[0] != ids[1] and ids[2] == ids[3]
    # a pair look carries the id of the request it was paired with; the shadow's has none
    model_ids = {d["pair"]: d["listener_id"] for d in decisions if d["by"] == "model" and d["pair"]}
    pairs = [d for d in decisions if d["trigger"] == "pair"]
    assert pairs and all(d["role"] == "shadow" and d["listener_id"] == model_ids[d["pair"]] for d in pairs)
    # requests.jsonl: Jev's calls, both models at the gate, the shadow's own; the spend is the sum of the file
    requests = phone.rows("requests.jsonl")
    assert {"gate", "quick", "write", "decide"} <= {r["step"] for r in requests}
    shadows = [r for r in requests if r.get("shadow")]
    assert len(shadows) == len(room.shadow.requests) and all(r["listener_id"] is None for r in shadows)
    assert phone.of("status")[-1]["spend_usd"] == pytest.approx(sum(r["usd"] for r in requests), abs=1e-6)
    assert [e["by"] for e in phone.rows("events.jsonl") if e["kind"] == "decide"] == ["jev", "both", "model"]


# --- off the record ---------------------------------------------------------------------------------------------

OUT_TALK = [
    (0.0, 4.5, "So who wrote the original scheduling paper? I can't remember at all."),
    (20.0, 24.0, "You should talk to Imre Vasko, he will know who it was."),
    (40.0, 44.0, "So does anyone have a view on where the authors went next?"),
]


def test_off_the_record_while_the_gate_asks_or_an_open_waits_nothing_is_asked(tmp_path):
    room = Room("jev", haiku={"can't remember": QUICK_FACT},
                opus={"can't remember": FACT, "You should talk to": KEEP, "does anyone have a view": ASK})
    room.engine.rules = replace(FAST, card_gap=3.0)    # an open after a card waits long enough to go off meanwhile
    quick, wrote = room.hold(room.haiku), room.hold(room.opus)
    ticks: list[bool] = []                              # each tick off the record: whether the gate was due
    collect = room.listener.collect

    def counted() -> list:
        ticks.append(room.engine.gate_due(asyncio.get_running_loop().time()))
        return collect()

    room.listener.collect = counted
    offs: list[tuple[int, int]] = []

    async def off_the_record(phone: Phone) -> int:
        mark = await phone.send("ai_out")
        await phone.wait("event", mark, kind="ai_out")
        return mark

    async def back_on(phone: Phone, out: int) -> None:
        mark = await phone.send("ai_in")
        await phone.wait("event", mark, kind="ai_in")
        offs.append((out, mark))

    async def scenario(phone: Phone) -> None:
        # a gate request under way: both models asked, the shadow at its pause, Jev at the line and the shadow's words
        await phone.speak(4.5, 1)
        await phone.wait("listener", state="thinking", trigger="gate")
        await phone.until("every call of the pause", lambda: room.asked() == (1, 1, 1, 2))
        out = await off_the_record(phone)
        quick.set()                                     # the quick card lands while off, then the writer's
        await phone.until("the quick card's row", lambda: phone.decisions(trigger="gate", step="quick"))
        wrote.set()
        await phone.until("the writer's row", lambda: phone.decisions(trigger="gate", step="write"))
        # a row is on disk before its message is on the wire: both requests' ends are in before he goes back on
        await phone.until("both requests ended", lambda: len(
            [m for m in phone.got[out:] if m["type"] == "listener" and m["state"] == "done"]) == 2)
        assert room.asked() == (1, 1, 1, 2)
        await back_on(phone, out)
        await phone.until("the card spacing", lambda: not room.spaced())
        mark = len(phone.got)
        await phone.speak(24.0, 2)
        await phone.wait("card", mark, text=text(KEEP))
        # an open waiting for the spacing: it comes due while he is off, and nobody is asked until he is back
        await phone.speak(44.0, 3)
        await phone.until("the open, and the shadow's pause", lambda: room.engine.opened is not None
                          and room.asked() == (2, 2, 3, 6))
        assert room.spaced()
        out = await off_the_record(phone)
        ticks.clear()
        await phone.until("three ticks with the gate due", lambda: ticks.count(True) >= 3)
        assert room.asked() == (2, 2, 3, 6) and room.engine.opened is not None
        mark = len(phone.got)
        await back_on(phone, out)
        await phone.wait("card", mark, text=text(ASK))
        await phone.stop()

    phone = play(tmp_path, room, OUT_TALK, "jev", scenario)
    first, second = (phone.got[a:b] for a, b in offs)
    for off in (first, second):
        assert {m["type"] for m in off} <= {"event", "status", "listener", "ack"}
    assert [(m["outcome"], m["held"]) for m in first if m["type"] == "listener" and m["state"] == "done"] == [
        ("held", "off_record"), ("held", "off_record")]
    assert not [m for m in second if m["type"] == "listener"]
    quicks, writes = phone.decisions(trigger="gate", step="quick"), phone.decisions(trigger="gate", step="write")
    assert [(d["choice"], d["shown"], d["held"], d["card_id"]) for d in quicks] == [
        ("fact", False, "off_record", None), ("nothing", False, None, None), ("nothing", False, None, None)]
    assert [(d["choice"], d["shown"], d["held"]) for d in writes] == [
        ("fact", False, "off_record"), ("remember", True, None), ("question", True, None)]
    assert "replaces" not in writes[0]                  # nothing showed for it to take the place of
    # (F60) a card that ends a request takes its pending card's place exactly when that request's `thinking` carried
    # `jev`, talk mode (a session's first) included; never a card's
    pending = {m["id"] for m in phone.of("listener", state="thinking") if m.get("jev")}
    ended = {m["card_id"]: m["id"] for m in phone.of("listener", state="done") if m.get("card_id")}
    cards = phone.of("card")
    assert [c["text"] for c in cards] == [text(KEEP), text(ASK)]
    assert [c.get("replaces") for c in cards] == [ended[c["id"]] if ended[c["id"]] in pending else None for c in cards]
    assert cards[0].get("replaces") in pending          # the gate's own card
    assert writes[2]["waited_s"] >= 1.0                 # it waited through the spacing and the time off
    assert room.asked()[:2] == (3, 3)                   # each gate on the record asked both
    events = [e for e in phone.rows("events.jsonl") if e["kind"] in ("ai_out", "ai_in")]
    spans = list(zip(events[::2], events[1::2], strict=True))
    assert [(a["kind"], b["kind"]) for a, b in spans] == [("ai_out", "ai_in")] * 2
    for r in phone.rows("requests.jsonl"):
        assert not any(a["at"] < r["at"] < b["at"] for a, b in spans), r


# --- someone asks to keep it off the record ----------------------------------------------------------------------

ASK_TALK = [
    (0.0, 3.0, "Good morning, and thanks for making the time."),
    (3.5, 9.0, "Between us, and please don't repeat this, the Lisbon team is moving to Porto."),
    (9.5, 12.0, "Understood. I won't say a word."),
    (20.0, 24.0, "And off the record, next year's budget is already cut."),
]


def test_someone_asks_to_keep_it_off_the_record_and_atin_is_asked_once(tmp_path):
    room = Room("jev", opens={}, private=("Between us", "off the record"))

    async def scenario(phone: Phone) -> None:
        for n, (_, end, _) in enumerate(ASK_TALK, 1):
            await phone.speak(end, n)
            await phone.looked(end)
            if n == 2:
                await phone.wait("card", kind="notice")
        await phone.until("the listener at rest", lambda: not room.listener.working)
        await phone.stop()

    phone = play(tmp_path, room, ASK_TALK, "jev", scenario)
    cards = phone.of("card")
    assert [(c["kind"], c["text"]) for c in cards] == [("notice", gate.PRIVATE_ASK)]
    (row,) = phone.decisions(trigger="private")         # once, however often it is said
    assert (row["by"], row["role"], row["choice"], row["shown"], row["card_id"], row["audio_end"]) == (
        "jev", "decide", "notice", True, cards[0]["id"], 9.0)
    assert row["gate"]["private"] == 0.93 and row["held"] is None
    (thinking,) = phone.of("listener", state="thinking", trigger="private")
    (done,) = phone.of("listener", state="done", id=thinking["id"])
    assert row["listener_id"] == thinking["id"] and (done["outcome"], done["card_id"]) == ("card", cards[0]["id"])
    assert room.haiku.requests == [] and room.opus.requests == []    # no model writes it


# --- a gate request that fails ----------------------------------------------------------------------------------

LOST = [(0.0, 4.0, "Who first proposed that benchmark? I can't remember the name.")]


def test_a_gate_request_the_network_dropped_is_asked_again_and_one_card_stands(tmp_path):
    # nobody says or types anything more: with Jev deciding, only the open itself can ask again
    room = Room("jev", haiku={"can't remember": [FAILS["network"], QUICK_FACT]},
                opus={"can't remember": [FAILS["network"], FACT]})

    async def scenario(phone: Phone) -> None:
        await phone.speak(4.5, 1)
        await phone.wait("listener", state="done", outcome="error")
        await phone.until("the writer's card", lambda: any(c["text"] == text(FACT) for c in phone.of("card")))
        await phone.until("the listener at rest", lambda: not room.listener.working)
        await phone.stop()

    phone = play(tmp_path, room, LOST, "jev", scenario)
    cards = phone.of("card")
    replaced = {c.get("replaces") for c in cards}
    assert [c["text"] for c in cards if c["id"] not in replaced] == [text(FACT)]   # one card stands for the moment
    asked = phone.decisions(trigger="gate")
    assert [(r["step"], r["choice"] == "error", r["shown"]) for r in asked] == [
        ("quick", True, False), ("write", True, False), ("quick", False, True), ("write", False, True)]
    assert {r["audio_end"] for r in asked} == {4.0} and asked[3]["waited_s"] > asked[1]["waited_s"]
    assert len(phone.of("listener", state="thinking", trigger="gate")) >= 2
    assert len(room.haiku.requests) == 2 and len(room.opus.requests) == 2


# --- the writer's research (w6) ---------------------------------------------------------------------------------

@pytest.mark.parametrize("by", ["jev", "both"])
def test_asked_something_it_must_look_up_the_writer_reads_the_dossier_and_its_line_is_offered(tmp_path, by):
    room = Room(by, opens={"published lately": "asked_assistant"}, research=dossier_folder(tmp_path),
                opus={"published lately": [reads_dossier(), said(LINE)]})
    room.opus.whole = True                                # its second call's newest turn is the dossier's text

    async def scenario(phone: Phone) -> None:
        mark = await phone.send("mode", mode="casual")    # a line to say is offered only in conversation
        await phone.wait("event", mark, kind="mode")
        await phone.speak(ASKED[1] + 0.5, 1)
        await phone.wait("card")
        await phone.until("the listener at rest", lambda: not room.listener.working)
        await phone.stop()

    phone = play(tmp_path, room, [ASKED], by, scenario)
    (proposal,) = phone.of("card")                        # (Dec 5) a line to say is a card he reads, never a proposal
    assert proposal["text"] == "the composed line" and proposal["would_say"] is True and phone.of("proposal") == []
    asked = [r for r in phone.rows("requests.jsonl") if r["trigger"] == "gate"]
    assert [(r["step"], [t["tool"] for t in r["tools"]]) for r in asked] == [
        ("quick", []), ("write", ["read_dossier"]), ("write", [])]
    wrote = [r for r in asked if r["step"] == "write"]
    (row,) = phone.decisions(trigger="gate", step="write")
    assert (row["choice"], row["text"], row["shown"], row["card_id"]) == (
        "say", "the composed line", True, proposal["id"])
    assert row["usd"] == round(sum(r["usd"] for r in wrote), 6) > 0
    assert row["latency_s"] == round(sum(r["latency_s"] for r in wrote), 2) >= 2 * WRITER_S
    (thinking,) = phone.of("listener", state="thinking", trigger="gate")
    (done,) = phone.of("listener", state="done", id=thinking["id"])
    assert (done["outcome"], done["card_id"]) == ("card", proposal["id"])
    assert len(room.opus.requests) == 2 and all("tool_choice" not in r for r in room.opus.requests)
    assert all(r["tool_choice"] == {"type": "none"} for r in room.haiku.requests)


class CutStt:
    """A transcriber that hears nothing until the cut (off the record), then gives the words said just before it, as
    the real one does."""

    def __init__(self, rate: int):
        self.rate, self.samples, self.done = rate, 0, False

    async def feed(self, pcm: bytes, first: int) -> list:
        self.samples = first + len(pcm) // 2
        return []

    async def cut(self) -> list:
        if self.done:
            return []
        self.done = True
        return [{"text": "And this next part is off the record, please.", "audio_start": 0.5,
                 "audio_end": self.samples / self.rate, "final": True}]

    async def finish(self) -> list:
        return []


def test_he_goes_off_the_record_as_asked_and_is_not_asked_about_it_when_he_is_back(tmp_path):
    # the words reach the transcript at the cut, are held while he is off and read by Jev only once he is back
    room = Room("jev", opens={}, private=("off the record",))
    hub = server.Hub(lambda rate: CutStt(rate), lambda info: room.listener)

    async def run() -> Phone:
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = Phone(client, await client.ws_connect("/ws"))
            try:
                await phone.send("start", **START, decide_by="jev")
                phone.sid = (await phone.wait("started"))["session_id"]
                await phone.speak(4.0, 0)                 # the room speaks; nothing is transcribed yet
                out = await phone.send("ai_out")          # he obliges at once
                await phone.wait("event", out, kind="ai_out")
                await phone.wait("transcript", out)       # the cut gives the words said just before the pause
                back = await phone.send("ai_in")
                await phone.wait("event", back, kind="ai_in")
                await phone.looked(4.0)                   # Jev read them, and heard the request in them
                await phone.until("the listener at rest", lambda: not room.listener.working)
                await phone.stop()
            finally:
                room.free()
                await phone.ws.close()
                phone.reader.cancel()
            return phone

    phone = asyncio.run(run())
    (look,) = phone.decisions(trigger="line", audio_end=4.0)
    assert look["gate"]["private"] == 0.93
    assert phone.of("card") == [] and phone.decisions(trigger="private") == []


# --- a refused key ---------------------------------------------------------------------------------------------

def test_a_refused_key_turns_jev_off_and_the_deciding_model_decides(tmp_path):
    room = Room("jev", haiku={"demo went long": DEMO})
    room.jev.fail = "auth"

    async def scenario(phone: Phone) -> None:
        assert phone.of("started")[0]["decide_by"] == "jev"
        mark = len(phone.got)
        await phone.speak(8.0, 2)
        await phone.wait("status", mark, decide_by="model", jev=False)
        await phone.wait("card", mark, text=text(DEMO))
        # the phone comes back with the same start: it is told who decides now, not what it asked for
        again = Phone(phone.client, await phone.client.ws_connect("/ws"))
        again.sid = phone.sid
        try:
            await again.send("start", **START, decide_by="jev")
            assert (await again.wait("started"))["decide_by"] == "model"
            # the value last asked for changes nothing (PROTOCOL.md): `both`, then `jev`, each answered `model`
            await again.switch("both", answer="model", jev=False)
            await again.switch("jev", answer="model", jev=False)
            await again.stop()
        finally:
            await again.ws.close()
            again.reader.cancel()

    phone = play(tmp_path, room, ROOM[:2], "jev", scenario)
    assert len(room.jev.states) == 1                    # asked once, never again
    (card,) = phone.of("card")
    (shown,) = phone.decisions(shown=True)
    assert (shown["by"], shown["role"], shown["card_id"]) == ("model", "decide", card["id"])
    assert "fallback" not in shown                      # Jev was off, not down: nobody stood in
    assert [(d["trigger"], d["choice"], d["reason"]) for d in phone.decisions(by="jev")] == [("line", "error", "auth")]
    assert [r for r in phone.rows("requests.jsonl") if r["step"] == "gate"] == []
    assert [e["by"] for e in phone.rows("events.jsonl") if e["kind"] == "decide"] == ["model", "model"]


# --- Jev failing, then back ------------------------------------------------------------------------------------

DOWN_TALK = [
    (0.0, 4.0, "Who ran that evaluation last spring? I can't remember who it was."),
    (10.0, 14.0, "Anyway, the next talk is about governance and the new rules."),
    (15.0, 19.0, "So does anyone have a view on whether the probes generalise?"),
]


def test_when_jev_fails_the_deciding_model_stands_in_until_the_gate_is_back(tmp_path):
    room = Room("jev", haiku={"can't remember": FACT}, opus={"does anyone have a view": ASK})
    room.jev.fail = "late"

    async def scenario(phone: Phone) -> None:
        await phone.speak(4.0, 1)
        await phone.wait("card", text=text(FACT))
        room.jev.fail = None
        await phone.until("the card spacing", lambda: not room.spaced())
        await phone.speak(14.0, 2)
        await phone.looked(14.0)
        mark = len(phone.got)
        await phone.speak(19.0, 3)
        await phone.wait("listener", mark, state="thinking", trigger="gate")
        await phone.wait("card", mark, text=text(ASK))
        await phone.stop()

    phone = play(tmp_path, room, DOWN_TALK, "jev", scenario)
    first, second = phone.of("card")
    (stood_in,) = phone.decisions(by="model", role="decide")
    assert (stood_in["trigger"], stood_in["fallback"], stood_in["shown"], stood_in["card_id"]) == (
        "pause", True, True, first["id"])
    assert [(d["choice"], d["reason"], d["gate"]) for d in phone.decisions(trigger="line", audio_end=4.0)] == [
        ("error", "late", None)]
    (gated,) = phone.decisions(trigger="gate", shown=True)
    assert (gated["by"], gated["model"], gated["step"], gated["card_id"], gated["gate"]["choice"]) == (
        "jev", OPUS, "write", second["id"], "invites_question")
    assert second["text"] == text(ASK)


# --- F60: a gate request's pending card -------------------------------------------------------------------------

UNSURE = [(0.0, 4.0, "Who first proposed that benchmark? I can't remember the name.")]
# Each way a gate request ends: the mode, the deciding model's reply and seconds, the writer's, and the cards the phone
# gets as (card, whose place it takes: the pending card's or the quick card's, `quick`)
ENDS = {
    "the quick card, then the writer's": ("casual", QUICK_FACT, 0.0, FACT, WRITER_S,
                                          [(QUICK_FACT, "pending", True), (FACT, "quick", None)]),
    "the writer's card first": ("casual", QUICK_FACT, WRITER_S, FACT, 0.0, [(FACT, "pending", None)]),
    "the writer says nothing first: the quick card is the answer": ("casual", QUICK_FACT, WRITER_S, None, 0.0,
                                                                     [(QUICK_FACT, "pending", None)]),
    "neither writes": ("casual", None, 0.0, None, 0.0, []),
    "talk mode: the quick card, then the writer's": ("talk", QUICK_FACT, 0.0, FACT, WRITER_S,
                                                     [(QUICK_FACT, "pending", True), (FACT, "quick", None)]),
}


@pytest.mark.parametrize("end", list(ENDS))
def test_a_gate_request_shows_jevs_moment_until_its_card_takes_the_place_or_its_done_comes(tmp_path, end):
    mode, quick, quick_s, wrote, wrote_s, want = ENDS[end]
    room = Room("jev", haiku={"can't remember": quick} if quick else {},
                opus={"can't remember": wrote} if wrote else {})
    room.haiku.delay, room.opus.delay = quick_s, wrote_s

    async def scenario(phone: Phone) -> None:
        if mode != "talk":                                # a session starts in talk mode
            mark = await phone.send("mode", mode=mode)
            await phone.wait("event", mark, kind="mode")
        await phone.speak(4.5, 1)
        thinking = await phone.wait("listener", state="thinking", trigger="gate")
        await phone.wait("listener", state="done", id=thinking["id"])
        if want:
            await phone.wait("card", text=text(want[-1][0]))
        await phone.until("the listener at rest", lambda: not room.listener.working)
        await phone.stop()

    phone = play(tmp_path, room, UNSURE, "jev", scenario)
    thinking, *after = phone.of("listener", state="thinking", trigger="gate")
    assert thinking.get("jev") == PENDING                # in either mode (the phone's Spoken lines NEVER is talk)
    assert all("jev" not in m for m in after)            # the writer's after a quick card: begun and ended at once
    cards = phone.of("card")
    names = {thinking["id"]: "pending", **({cards[0]["id"]: "quick"} if cards else {})}
    assert [(c["text"], names.get(c.get("replaces")), c.get("quick")) for c in cards] == [
        (text(card), place, mark) for card, place, mark in want]
    assert [(c["id"], c.get("replaces"), c.get("quick")) for c in phone.rows("cards.jsonl")] == [
        (c["id"], c.get("replaces"), c.get("quick")) for c in cards]
    (done,) = phone.of("listener", state="done", id=thinking["id"])   # its `done`: the word when no card came
    assert (done["outcome"], done["card_id"]) == (("card", cards[0]["id"]) if cards else ("pass", None))
    assert not cards or phone.got.index(cards[0]) < phone.got.index(done)
    assert not [d for d in phone.rows("decisions.jsonl") if str(d.get("replaces") or "").startswith("r")]
