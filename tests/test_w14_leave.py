"""(w14) The leave-behind: the line's window, head and tidying, the request, the ceiling, and the three routes."""
import asyncio
import datetime as dt
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import canon as fcanon
from familiar import digest, engines, leave, ledger, protocol, server
from familiar.listener import Answer
from familiar.store import Session

PT = dt.timezone(dt.timedelta(hours=-8))
T0 = dt.datetime(2026, 12, 4, 18, 30, 0, tzinfo=PT)
CONTACT = {"contact": {"name": "Ada Quill", "phones": ["+1 555 0100"], "emails": "ada@example.com",
                       "urls": ["https://example.com/ada", 7]}, "event": "CheckCon"}


class FakeBackend:
    def __init__(self, model: str, text: str = "", ok: bool = True, reason: str | None = None):
        self.model, self.text, self.ok, self.reason = model, text, ok, reason
        self.requests: list[dict] = []

    def call(self, request: dict, within: float | None = None) -> Answer:
        self.requests.append(request)
        usage = {"input_tokens": 900, "output_tokens": 60}
        return Answer(self.ok, text=self.text, usage=usage, reason=self.reason)


def at(minutes: float) -> str:
    return (T0 + dt.timedelta(minutes=minutes)).isoformat(timespec="milliseconds")


def session_with(lines: list[tuple[float, str]], cards=(), says=()) -> Session:
    s = Session.create("personal", "gregorovich", "private", "file")
    for i, (m, text) in enumerate(lines):
        s.append("transcript.jsonl", {"type": "transcript", "id": f"t{i}", "text": text, "audio_start": 0,
                                      "audio_end": 1, "final": True, "emitted_at": at(m)})
    for i, (m, name, heard) in enumerate(cards):
        s.append("cards.jsonl", {"type": "card", "id": f"c{i}", "kind": "person", "text": name, "emitted_at": at(m),
                                 "heard": heard, "person": {"slug": name.lower().replace(" ", "-"), "name": name,
                                                            "one_line": "Studies tide pools."}})
    for i, (m, text, *extra) in enumerate(says):         # (w12) a say may carry `to`
        s.append("events.jsonl", {"type": "event", "id": f"e{i}", "kind": "say", "at": at(m), "text": text,
                                  **(extra[0] if extra else {})})
    return s


CONVERSATION = [(0, "Welcome everyone to the morning session on coastal memory."),
                (11, "Hi, I'm Mara Lin, I run the tide pool census up in Bodega."),
                (12, "Oh that's great, how do you count the anemones without disturbing them?"),
                (13, "We photograph each quadrat at low tide and let a model count them later."),
                (14, "I'll send you the paper on drone counts from Monterey."),
                (15, "Perfect, and I'll send you our quadrat protocol.")]


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    for name in ("FAMILIAR_LEAVE", "FAMILIAR_LEAVE_MODEL", "FAMILIAR_LEAVE_EFFORT", "FAMILIAR_LEAVE_PER_HOUR",
                 "FAMILIAR_EVENT"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def write_contact(home, data=CONTACT):
    (home / "personal").mkdir(parents=True, exist_ok=True)
    (home / "personal" / "leave.json").write_text(json.dumps(data))


def test_head_and_clock():
    assert leave.head(dt.datetime(2026, 12, 4, 18, 40, 59, tzinfo=PT), "HarborCon") == "HarborCon, Fri 6:40 PM"
    assert leave.head(dt.datetime(2026, 12, 5, 0, 5, tzinfo=PT), "") == "Sat 12:05 AM"
    assert leave.clock(dt.datetime(2026, 12, 6, 12, 0, tzinfo=PT)) == "Sun 12:00 PM"


def test_event_label_falls_back_to_the_event(monkeypatch):
    monkeypatch.setenv("FAMILIAR_EVENT", "the Harbor Conference")
    assert leave.event_label({}) == "Harbor Conference"
    assert leave.event_label({"event": " HarborCon "}) == "HarborCon"
    monkeypatch.delenv("FAMILIAR_EVENT")
    assert leave.event_label({}) == ""


def test_contact_is_normalised():
    card = leave.contact(CONTACT)
    assert card == {"name": "Ada Quill", "first": "Ada", "last": "Quill", "org": "", "title": "",
                    "phones": ["+1 555 0100"], "emails": ["ada@example.com"], "urls": ["https://example.com/ada"],
                    "signal": "", "signal_link": ""}
    assert leave.contact({"contact": {"name": " "}}) is None and leave.contact({}) is None
    assert leave.first_name({}) == "Atin"


@pytest.mark.parametrize("value, want", [
    (None, ("", "")),
    ("", ("", "")),
    ("@ada.42", ("ada.42", "")),
    ("https://signal.me/#eu/AbC-123", ("", "https://signal.me/#eu/AbC-123")),
    (["https://signal.me/#eu/AbC", " ada.42 "], ("ada.42", "https://signal.me/#eu/AbC")),
    (["ada.42", "sgnl://signal.me/#eu/AbC", "other"], ("ada.42", "sgnl://signal.me/#eu/AbC")),
    (7, ("", "")),
])
def test_signal_is_a_username_a_link_or_both(value, want):
    """(w13 My Card) `contact.signal`: optional; the phone's Signal row shows only when it is set."""
    assert leave.signal(value) == want
    card = leave.contact({"contact": {"name": "Ada Quill", "signal": value}})
    assert (card["signal"], card["signal_link"]) == want


def test_tidy_and_read_reply():
    h = "HarborCon, Fri 6:40 PM"
    assert leave.tidy('"HarborCon, Fri 6:40 PM: we talked about tides."', h) == "we talked about tides."
    long = "we talked about " + " ".join(["tides"] * 30) + ". Ada will send the paper. You'll send more words here."
    cut = leave.tidy(long, h)
    assert cut.endswith("Ada will send the paper.") and len(cut.split()) <= leave.BODY_WORDS
    assert leave.tidy(" ".join(["word"] * 60), h).endswith("…")
    assert leave.read_reply('Here: {"with": "Mara", "began": "18:41:00", "body": "we talked"} done') == {
        "with": "Mara", "began": "18:41:00", "body": "we talked"}
    assert leave.read_reply("NOTHING") is None


def test_window_keeps_the_last_minutes(home):
    s = session_with(CONVERSATION, cards=[(11, "Mara Lin", "introduced"), (-5, "Old Friend", "mentioned")],
                     says=[(12, "talking to Mara about tide pools")])
    win = leave.window(s, minutes=10)
    assert [t for _, t in win.lines] == [t for m, t in CONVERSATION if m >= 5]
    assert [p[1] for p in win.people] == ["Mara Lin"] and win.typed[0][1] == "talking to Mara about tide pools"
    assert leave.window(s, minutes=30).lines[0][1].startswith("Welcome")


def test_compose_asks_once_on_the_canon(home, synthetic_canon):
    write_contact(home)
    s = session_with(CONVERSATION, cards=[(11, "Mara Lin", "introduced")])
    reply = json.dumps({"with": "Mara Lin", "began": "18:41:00",
                        "body": "we talked about counting anemones by photographing quadrats at low tide. Ada will "
                                "send the Monterey drone paper. You'll send your quadrat protocol."})
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, reply))
    answer = desk.compose(s, with_hint="Mara Lin")
    assert answer["reason"] is None and answer["head"] == "CheckCon, Fri 6:41 PM"
    assert answer["line"] == "CheckCon, Fri 6:41 PM: " + answer["body"] and answer["with"] == "Mara Lin"
    assert answer["began_at"] == at(11) and answer["usd"] > 0
    (request,) = desk.backend.requests
    assert request["model"] == leave.MODEL
    system = request["system"] if isinstance(request["system"], str) else "".join(b["text"] for b in
                                                                                    request["system"])
    assert system == synthetic_canon.read_text()
    turn = json.dumps(request["messages"], ensure_ascii=False)
    assert "<familiar_leave>" in turn and "I run the tide pool census" in turn and "Welcome everyone" not in turn
    assert "Ada will send" in turn and "Mara Lin's card" in turn and "CheckCon, Fri 6:45 PM: " in turn
    rows = [json.loads(x) for x in (home / "personal" / "leave" / "requests.jsonl").read_text().splitlines()]
    assert [(r["trigger"], r["session_id"], r["ok"]) for r in rows] == [("leave", s.session_id, True)]
    assert rows[0]["system_sha256"] == fcanon.system_sha256(fcanon.load(synthetic_canon))
    assert (s.path / "requests.jsonl").read_text() == ""


def test_nothing_heard_and_off_record_call_no_model(home):
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, "{}"))
    quiet = session_with([(0, "Hello there.")])
    assert desk.compose(quiet)["reason"] == "nothing_heard"
    talk = session_with(CONVERSATION)
    answer = desk.compose(talk, off_record=True)
    assert (answer["reason"], answer["body"], answer["line"]) == ("off_record", "", answer["head"] + ": ")
    assert desk.backend.requests == []


def test_failures_and_empty_replies(home):
    s = session_with(CONVERSATION)
    model = leave.model_config().model
    assert leave.Desk(backend=FakeBackend(model, ok=False, reason="late")).compose(s)["reason"] == "late"
    assert leave.Desk(backend=FakeBackend(model, ok=False, reason="error: x")).compose(s)["reason"] == "error"
    empty = json.dumps({"with": "", "began": "", "body": ""})
    answer = leave.Desk(backend=FakeBackend(model, empty)).compose(s)
    assert answer["reason"] == "no_conversation" and answer["head"].endswith("6:45 PM")


def test_ceiling_and_one_at_a_time(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_LEAVE_PER_HOUR", "1")
    s = session_with(CONVERSATION)
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, '{"body": "we talked about tides."}'))
    assert desk.compose(s)["body"] == "we talked about tides."
    with pytest.raises(leave.Ceiling) as e:
        desk.compose(s)
    assert 3500 < e.value.retry_after <= 3600
    assert desk.compose(session_with([(0, "Hi.")]))["reason"] == "nothing_heard"   # no call, no ceiling
    desk.busy = True
    with pytest.raises(leave.Busy):
        desk.compose(s)


def test_fake_model(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    s = session_with(CONVERSATION[:-1] + [(15, "Perfect, and the quadrats; tides, mostly, all week long here.")])
    answer = leave.Desk().compose(s)
    assert answer["body"] == "we talked about Perfect, and the quadrats; tides, mostly, all week."
    assert answer["model"] == "fake" and answer["usd"] == 0.0


def test_routes(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    s = session_with(CONVERSATION)

    async def scenario() -> None:
        hub = server.Hub(engines.stt_factory("fake"), engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            r = await client.get("/leave")
            assert (r.status, (await r.json())["reason"]) == (404, "no_contact")
            write_contact(home)
            r = await client.get("/leave")
            assert r.status == 200 and (await r.json())["contact"]["name"] == "Ada Quill"
            r = await client.post("/leave", json={"session_id": s.session_id, "with": "Mara Lin"})
            body = await r.json()
            assert r.status == 200 and body["line"].startswith("CheckCon, Fri 6:45 PM: we talked about Perfect")
            for bad in ({"session_id": 7}, {"minutes": 0}, {"minutes": 31}, {"minutes": True}, [1]):
                assert (await client.post("/leave", json=bad)).status == 400
            typed = {"Content-Type": "application/json"}
            assert (await client.post("/leave", data=b"not json", headers=typed)).status == 400
            assert (await client.post("/leave", data=b"not json")).status == 415    # (cross-site) JSON alone
            r = await client.post("/leave", json={"session_id": "20261204-000000-ffffff"})
            assert (r.status, (await r.json())["reason"]) == (404, "unknown_session")
            r = await client.post("/leave", json={})                    # latest
            assert (await r.json())["session_id"] == s.session_id
            edited = body["line"] + " Ada will send the paper."
            r = await client.post("/leave/shown", json={"session_id": s.session_id, "line": edited,
                                                         "composed": body["line"], "with": "Mara Lin"})
            assert r.status == 200
            assert (await client.post("/leave/shown", json={"session_id": s.session_id, "line": " "})).status == 400
            monkeypatch.setenv("FAMILIAR_LEAVE", "off")
            for method, path in (("GET", "/leave"), ("POST", "/leave"), ("POST", "/leave/shown")):
                r = await client.request(method, path, json={})
                assert (r.status, (await r.json())["reason"]) == (404, "off")

    asyncio.run(scenario())
    (row,) = [json.loads(x) for x in (s.path / "leave.jsonl").read_text().splitlines()]
    assert row["edited"] is True and row["with"] == "Mara Lin" and row["line"].endswith("Ada will send the paper.")


def test_off_the_record_on_a_live_session(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    write_contact(home)

    async def scenario() -> dict:
        hub = server.Hub(engines.stt_factory("fake"), engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "input": "file", "sample_rate": 16000})
            while (await asyncio.wait_for(ws.receive_json(), 5)).get("type") != "started":
                pass
            await ws.send_json({"type": "ai_out"})
            while (msg := await asyncio.wait_for(ws.receive_json(), 5)).get("kind") != "ai_out":
                pass
            r = await client.post("/leave", json={"session_id": msg.get("session_id", "latest")})
            body = await r.json()
            await ws.send_json({"type": "stop"})
            await ws.close()
            return body

    assert asyncio.run(scenario())["reason"] == "off_record"


def test_digest_reads_what_was_left(home):
    s = session_with(CONVERSATION)
    leave.record_shown(s, "CheckCon, Fri 6:41 PM: we talked about quadrats. Ada will send the paper.",
                       composed="", with_="Mara Lin")
    rows = digest.session_rows(s.path)
    assert any("(Atin left his card with Mara Lin)" in r and "Ada will send the paper." in r for r in rows)


def test_review_fixes_in_the_line():
    h = "CheckCon, Fri 6:41 PM"
    assert leave.tidy("CheckCon, Fri 6:45 PM: we talked about tides.", "CheckCon, Fri 6:45 PM", h) == (
        "we talked about tides.")
    quoted = '"Moss Garden" is where memories go, and they "compost" weekly.'
    assert leave.tidy(quoted, h) == quoted
    long = "we talked about version 2.0 of the census. " + " ".join(["more"] * 36) + ". Ada will send it."
    assert leave.tidy(long, h) == "we talked about version 2.0 of the census."
    two = ('{"with": "", "began": "", "body": "<the body>"} then '
           '{"with": "Mara", "began": "[18:41:00]", "body": "we talked"}')
    assert leave.read_reply(two)["body"] == "we talked"


def test_review_fixes_in_compose(home):
    write_contact(home)
    s = session_with(CONVERSATION, cards=[(15.5, "Mara Lin", "introduced")], says=[(16, "that was Mara from Bodega")])
    reply = json.dumps({"with": "Marra Lund", "began": "[18:41:00]", "body": "we talked about quadrats."})
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, reply))
    answer = desk.compose(s, with_hint="Mara Lin", tz=leave.zone("America/New_York"))
    assert answer["with"] == "Mara Lin" and answer["head"] == "CheckCon, Fri 9:41 PM"
    turn = json.dumps(desk.backend.requests[-1]["messages"], ensure_ascii=False)
    assert "Mara Lin, introduced at" in turn and "that was Mara from Bodega" in turn
    assert leave.zone("Not/AZone") is None and leave.zone("../etc") is None and leave.zone(7) is None


def test_off_the_record_from_the_events(home):
    s = session_with(CONVERSATION, says=[(14.5, "typed while off")])
    s.append("events.jsonl", {"type": "event", "id": "o1", "kind": "ai_out", "at": at(14.2)})
    s.append("events.jsonl", {"type": "event", "id": "o2", "kind": "ai_in", "at": at(14.8)})
    assert not leave.off_now(s) and leave.window(s).typed == []
    s.append("events.jsonl", {"type": "event", "id": "o3", "kind": "ai_out", "at": at(15.5)})
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, "{}"))
    assert leave.off_now(s) and desk.compose(s)["reason"] == "off_record" and desk.backend.requests == []


def test_the_last_line_of_each_opening_stands(home):
    s = session_with(CONVERSATION)
    for line, ref, rev in (("first", "a", 1), ("second", "b", 1), ("first, edited", "a", 2), ("no ref", "", 0)):
        leave.record_shown(s, line, ref=ref, rev=rev)
    assert [r["line"] for r in leave.shown(s.path)] == ["first, edited", "second", "no ref"]


def test_shown_refused_off_the_record_and_latest_is_live(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    write_contact(home)

    async def scenario() -> tuple:
        hub = server.Hub(engines.stt_factory("fake"), engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "start", "realm": "personal", "input": "file", "sample_rate": 16000})
            while (msg := await asyncio.wait_for(ws.receive_json(), 5)).get("type") != "started":
                pass
            sid = msg["session_id"]
            later = session_with(CONVERSATION)                      # a newer folder on disk, not live
            r = await client.post("/leave", json={})
            latest = (await r.json())["session_id"]
            bad = await client.post("/leave", json={"tz": ["America/New_York"]})
            await ws.send_json({"type": "ai_out"})
            while (await asyncio.wait_for(ws.receive_json(), 5)).get("kind") != "ai_out":
                pass
            r = await client.post("/leave/shown", json={"session_id": sid, "line": "x", "ref": "r1", "rev": 1})
            refused = (r.status, (await r.json())["reason"])
            badref = await client.post("/leave/shown", json={"session_id": later.session_id, "line": "x",
                                                             "ref": "no spaces"})
            await ws.send_json({"type": "stop"})
            await ws.close()
            return sid, latest, bad.status, refused, badref.status

    sid, latest, bad, refused, badref = asyncio.run(scenario())
    assert latest == sid and bad == 400 and refused == (409, "off_record") and badref == 400


# --- the merge review's repairs (Merge Captain, Thu Dec 3: Astra and Fable on 32c3f22) ------------------------------

PRIYA = [(0, "Hi, I'm Priya, I keep a seed library in Oakland and we lend seeds every spring."),
         (1, "People return a share of what they grow, so it gets more local each year.")]


def test_a_conversation_from_before_the_pause_is_not_the_one_he_is_leaving(home):
    """(1, Fable) Priya on the record at 6:30; off the record 6:32 to 6:50 (Jun); back on, MY CARD from Jun's card."""
    s = session_with(PRIYA)
    s.append("events.jsonl", {"type": "event", "id": "o1", "kind": "ai_out", "at": at(2)})
    s.append("events.jsonl", {"type": "event", "id": "o2", "kind": "ai_in", "at": at(20)})
    reply = json.dumps({"with": "Priya", "began": "18:30:00", "body": "we talked about your seed library."})
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, reply))
    answer = desk.compose(s, with_hint="Jun Park", off_record=False)
    assert desk.backend.requests == [], "Priya's words went to the model as the conversation with Jun"
    assert (answer["reason"], answer["body"]) == ("nothing_heard", "")


def test_a_live_session_with_nothing_heard_lately_writes_nothing(home):
    """(1) Live, the window ends at the request: lines older than a few minutes are not the goodbye happening now,
    and the head is on the request's clock."""
    s = session_with(CONVERSATION)
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, "{}"))
    now = T0 + dt.timedelta(minutes=15 + leave.FRESH_S / 60 + 1)
    answer = desk.compose(s, now=now)
    assert desk.backend.requests == [] and answer["reason"] == "nothing_heard"
    assert answer["head"] == leave.head(now, "")
    fresh = desk.compose(s, now=T0 + dt.timedelta(minutes=15.5))
    assert len(desk.backend.requests) == 1 and fresh["reason"] == "no_conversation"


def test_heard_lines_said_off_the_record_are_never_in_the_window(home):
    s = session_with(CONVERSATION + [(15.5, "a line emitted while off the record")])
    s.append("events.jsonl", {"type": "event", "id": "o1", "kind": "ai_out", "at": at(15.2)})
    s.append("events.jsonl", {"type": "event", "id": "o2", "kind": "ai_in", "at": at(15.8)})
    assert leave.window(s).lines == []                    # a pause ends the conversation: nothing after it yet
    bye = "So good to meet you, Mara, here is my card with everything on it."
    s.append("transcript.jsonl", {"type": "transcript", "id": "t9", "text": bye, "final": True, "emitted_at": at(16)})
    assert [t for _, t in leave.window(s).lines] == [bye]


def test_a_time_said_in_the_conversation_is_not_taken_for_a_head():
    """(5, Fable)"""
    body = "we talked about meeting for coffee, Sat 10:00 AM at Blue Bottle. You'll send the invite."
    assert leave.tidy(body, "HarborCon, Fri 6:40 PM") == body


def test_a_title_does_not_end_the_line():
    """(5, Fable)"""
    body = "we talked about Dr. Okafor's tide model and " + " ".join(["word"] * 36) + ". Atin will send it."
    assert leave.tidy(body, "HarborCon, Fri 6:40 PM") != "we talked about Dr."
    short = "we talked about Dr. Okafor's tide model. " + " ".join(["word"] * 30) + ". Atin will send it."
    assert leave.tidy(short, "HarborCon, Fri 6:40 PM").startswith("we talked about Dr. Okafor's tide model.")


def test_the_head_the_model_was_given_is_stripped_whichever_head_the_line_takes():
    given, final = "CheckCon, Fri 6:45 PM", "CheckCon, Fri 6:41 PM"
    assert leave.tidy("CheckCon, Fri 6:45 PM: we talked about tides.", given, final) == "we talked about tides."
    assert leave.tidy("CheckCon, Fri 6:41 PM: we talked about tides.", given, final) == "we talked about tides."


class GatedBackend(FakeBackend):
    """A model call during which the session goes off the record (`flip`), like a pause while Opus writes."""

    def __init__(self, model: str, text: str, out, flip: bool):
        super().__init__(model, text)
        self.out_gate, self.flip = out, flip

    def call(self, request: dict, within: float | None = None) -> Answer:
        if self.flip:
            self.out_gate.set()
        return super().call(request, within)


def test_off_the_record_stops_leave_work_already_under_way(home):
    """(2, Astra) Paused before the send: no request. Paused during the call: no body returned."""
    import threading

    s = session_with(CONVERSATION)
    reply = json.dumps({"with": "Mara Lin", "began": "", "body": "we talked about quadrats."})
    out = threading.Event()
    out.set()
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, reply))
    assert desk.compose(s, out=out)["reason"] == "off_record" and desk.backend.requests == []
    out = threading.Event()
    desk = leave.Desk(backend=GatedBackend(leave.model_config().model, reply, out, flip=True))
    answer = desk.compose(s, out=out)
    assert (answer["reason"], answer["body"], answer["with"]) == ("off_record", "", "")


def test_a_live_backends_retry_is_abandoned_off_the_record(home, monkeypatch):
    """(2) The leave call's backoff waits on the session's own gate, as the listener's does."""
    import threading

    from familiar import listener

    out = threading.Event()
    backend = listener.LiveBackend(object(), leave.model_config().model)
    seen = []

    def call(request, within=None):
        seen.append(backend.out is out)
        out.set()
        return Answer(False, reason="ai_out")

    monkeypatch.setattr(backend, "call", call)
    desk = leave.Desk(backend=backend)
    answer = desk.compose(session_with(CONVERSATION), out=out)
    assert seen == [True] and answer["reason"] == "off_record" and backend.out is not out


def test_an_older_showing_never_replaces_a_newer_one(home):
    """(6, Astra) Show A, its reply lost; EDIT and show B; A's retry lands; B again: B is kept, once."""
    s = session_with(CONVERSATION)
    assert leave.record_shown(s, "A", ref="r1", rev=1)[0] == "kept"
    assert leave.record_shown(s, "B", ref="r1", rev=2)[0] == "kept"
    assert leave.record_shown(s, "A", ref="r1", rev=1)[0] == "stale"
    assert leave.record_shown(s, "B", ref="r1", rev=2)[0] == "duplicate"
    assert [r["line"] for r in leave.shown(s.path)] == ["B"]
    assert [r["line"] for r in leave._rows(s.path / leave.LEAVE_JSONL)] == ["A", "B"]


def test_no_contact_no_model_call(home, monkeypatch):
    """(Fable 7) Until the card is on the server, LEAVE spends nothing: 404 no_contact."""
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")

    async def scenario() -> tuple:
        hub = server.Hub(engines.stt_factory("fake"), engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            s = session_with(CONVERSATION)
            r = await client.post("/leave", json={"session_id": s.session_id})
            return r.status, (await r.json())["reason"]

    assert asyncio.run(scenario()) == (404, "no_contact")


def test_an_unknown_zone_falls_back_to_the_lines_own_clock(home, monkeypatch):
    """(Fable 6)"""
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    write_contact(home)

    async def scenario() -> tuple:
        hub = server.Hub(engines.stt_factory("fake"), engines.listener_factory("fake"))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            s = session_with(CONVERSATION)
            r = await client.post("/leave", json={"session_id": s.session_id, "tz": "GMT-8"})
            bad = await client.post("/leave", json={"session_id": s.session_id, "tz": 7})
            return r.status, (await r.json())["head"], bad.status

    assert asyncio.run(scenario()) == (200, "CheckCon, Fri 6:45 PM", 400)


PROMISE = "I'll send you the drone survey paper from Monterey tonight, and here is my card with everything on it."


class SayingNow:
    """Speech whose last words are still being transcribed as LEAVE is tapped: only a flush makes them a line."""

    def __init__(self, rate: int):
        self.flushed = 0

    async def feed(self, pcm: bytes, first_sample: int) -> list:
        return []

    async def finish(self) -> list:
        return []

    async def flush(self) -> list:
        self.flushed += 1
        return [{"text": PROMISE, "audio_start": 0.0, "audio_end": 3.0, "final": True}]


async def started(client) -> tuple:
    ws = await client.ws_connect("/ws")
    await ws.send_json({"type": "start", "realm": "personal", "input": "file", "sample_rate": 16000})
    while (msg := await asyncio.wait_for(ws.receive_json(), 5)).get("type") != "started":
        pass
    return ws, msg["session_id"]


def test_the_promise_said_as_he_taps_is_in_the_line(home):
    """(4, Fable) The words still being transcribed at the request are made final and read."""
    write_contact(home)
    reply = json.dumps({"with": "", "began": "", "body": "we talked about drones. Ada will send the Monterey paper."})
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, reply))

    async def scenario() -> dict:
        hub = server.Hub(SayingNow, None)
        async with TestClient(TestServer(server.build_app(hub, leave=desk))) as client:
            ws, sid = await started(client)
            r = await client.post("/leave", json={"session_id": sid})
            answer = await r.json()
            await ws.send_json({"type": "stop"})
            await ws.close()
            return answer

    answer = asyncio.run(scenario())
    assert answer["reason"] is None and answer["body"].endswith("Ada will send the Monterey paper.")
    assert PROMISE in json.dumps(desk.backend.requests[0]["messages"], ensure_ascii=False)


def test_showings_keep_the_newest_over_http(home, monkeypatch):
    """(6, Astra) A, B, A's late retry (refused), B again (kept once): the digest reads B."""
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    write_contact(home)

    async def scenario() -> tuple:
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws, sid = await started(client)
            got = []
            for line, rev in (("A", 1), ("B", 2), ("A", 1), ("B", 2)):
                r = await client.post("/leave/shown", json={"session_id": sid, "line": line, "ref": "sheet-1",
                                                            "rev": rev})
                got.append((r.status, (await r.json()).get("reason") or (await r.json()).get("duplicate")))
            bad = await client.post("/leave/shown", json={"session_id": sid, "line": "x", "rev": "2"})
            await ws.send_json({"type": "stop"})
            await ws.close()
            return sid, got, bad.status

    sid, got, bad = asyncio.run(scenario())
    assert got == [(200, False), (200, False), (409, "stale"), (200, True)] and bad == 400
    assert [r["line"] for r in leave.shown(Session.find(sid).path)] == ["B"]


# --- the repairs' own review (fresh Opus, Thu Dec 3) -----------------------------------------------------------------

def test_words_said_before_a_short_pause_but_transcribed_after_it_are_not_in_the_window(home):
    """Off and back on in seconds: the speech engine drains the words before the pause after `ai_in` is written.
    By their place in the stored audio they are before it."""
    s = session_with(CONVERSATION)
    s.append("events.jsonl", {"type": "event", "id": "o1", "kind": "ai_out", "at": at(15.2), "samples": 16000 * 40})
    s.append("events.jsonl", {"type": "event", "id": "o2", "kind": "ai_in", "at": at(15.25)})
    for i, (m, text, end) in enumerate([(15.3, "the last words before the pause, drained late", 39.5),
                                        (15.6, "so lovely to meet you, here is my card", 44.0)]):
        s.append("transcript.jsonl", {"type": "transcript", "id": f"late{i}", "text": text, "audio_start": end - 2,
                                      "audio_end": end, "final": True, "emitted_at": at(m)})
    assert [t for _, t in leave.window(s).lines] == ["so lovely to meet you, here is my card"]


def test_an_empty_answer_on_an_ended_session_reads_the_requests_clock(home):
    """Fable's Priya case through the CLI: nothing after the pause, and the head is not Priya's 6:31."""
    s = session_with(PRIYA)
    s.append("events.jsonl", {"type": "event", "id": "o1", "kind": "ai_out", "at": at(2)})
    s.append("events.jsonl", {"type": "event", "id": "o2", "kind": "ai_in", "at": at(20)})
    answer = leave.Desk(backend=FakeBackend(leave.model_config().model, "{}")).compose(s)
    assert answer["reason"] == "nothing_heard" and answer["head"] != leave.head(T0 + dt.timedelta(minutes=1), "")


def test_a_showing_with_a_ref_needs_its_number(home):
    s = session_with(CONVERSATION)
    with pytest.raises(ValueError):
        leave.record_shown(s, "A", ref="r1")


def test_the_script_engines_flush_finishes_every_turn_under_way(tmp_path):
    """Turns sorted by end: one not yet begun ends first; a later one has begun. The flush finishes the begun one at
    now, and it is never emitted again."""
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": [{"start": 9.0, "end": 10.0, "text": "not yet"},
                                         {"start": 2.0, "end": 12.0, "text": "under way"}]}))
    stt = engines.ScriptStt(ref)

    async def run() -> tuple:
        await stt.feed(b"\0\0" * 16000 * 5, 0)
        flushed = await stt.flush()
        later = await stt.feed(b"\0\0" * 16000 * 8, 16000 * 5)
        return flushed, later

    flushed, later = asyncio.run(run())
    assert [(x["text"], x["audio_end"]) for x in flushed] == [("under way", 5.0)]
    assert [x["text"] for x in later] == ["not yet"]


def test_one_card_left_is_one_promise(home):
    """(W14 People reads `leave.jsonl` for `familiar promises`) SHOW CODE, EDIT, SHOW CODE is one card left: one
    promise, its newest line, keyed by the opening."""
    from familiar import ledger

    s = session_with(CONVERSATION)
    leave.record_shown(s, "CheckCon, Fri 6:40 PM: A. Atin will send the paper.", with_="Mara Lin", ref="r1", rev=1)
    leave.record_shown(s, "CheckCon, Fri 6:40 PM: B. Atin will send the paper.", with_="Mara Lin", ref="r1", rev=2)
    rows = [r for r in ledger.promise_rows(home, "personal") if r["source"] == "leave"]
    assert [(r["what"], r["person"], r["key"]) for r in rows] == [
        ("CheckCon, Fri 6:40 PM: B. Atin will send the paper.", "Mara Lin", f"{s.session_id}/leave-r1")]


# --- his words to the app (W12 Help) never reach a Leave request (the Merge Captain, Dec 3, 2:14 AM) ------------------

ASK = "App question, how do I leave my card with someone?"
ITEM = "feedback item: the card for Mara showed the wrong photo"
MARA = json.dumps({"with": "Mara Lin", "began": "", "body": "we talked about quadrats."})


def sent_to(desk) -> str:
    return json.dumps(desk.backend.requests[0]["messages"], ensure_ascii=False)


def test_his_words_to_the_app_never_reach_a_leave_request(home):
    s = session_with(CONVERSATION + [(14.5, ASK)], says=[(14.6, ITEM, {"to": "app"})])
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, MARA))
    desk.compose(s)
    assert ASK not in sent_to(desk), "a heard app question went to Opus as part of the conversation"
    assert "wrong photo" not in sent_to(desk), "a typed feedback item (to: app) went to Opus as what Atin typed"


def test_a_typed_feedback_item_never_reaches_a_leave_request(home):
    s = session_with(CONVERSATION, says=[(14.6, ITEM, {"to": "app"}), (14.7, "feedback: the font is tiny", {})])
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, MARA))
    desk.compose(s)
    assert "wrong photo" not in sent_to(desk) and "font is tiny" not in sent_to(desk)


def test_lines_a_label_claims_later_are_left_out(home):
    """W12's forget: "How do I end a session?" then "App question.", and "The photo never loaded." then "That's a
    feedback item.": the line before the label was his to the app, though nothing in it says so."""
    s = Session.create("personal", "gregorovich", "private", "file")
    said = CONVERSATION[1:] + [(15.1, "How do I end a session?"), (15.15, "App question."),
                               (15.3, "The photo for Mara never loaded."), (15.35, "That's a feedback item."),
                               (15.5, "Lovely to meet you, here is my card.")]
    for i, (m, text) in enumerate(said):
        s.append("transcript.jsonl", {"type": "transcript", "id": f"t{i}", "text": text, "audio_start": m * 60,
                                      "audio_end": m * 60 + 2, "final": True, "emitted_at": at(m)})
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, MARA))
    desk.compose(s)
    for text in ("How do I end a session?", "App question.", "The photo for Mara never loaded.", "feedback item"):
        assert text not in sent_to(desk), text
    assert "Lovely to meet you" in sent_to(desk) and "quadrat at low tide" in sent_to(desk)


def test_an_app_request_and_the_line_it_claims_are_left_out(home):
    """Atin, Dec 3, 8:33 AM: a request, then "So that's an app request." (a feedback item by his own name)."""
    s = Session.create("personal", "gregorovich", "private", "file")
    said = CONVERSATION[1:] + [(15.1, "The cards are too small to read at arm's length."),
                               (15.15, "So that's an app request."), (15.3, "Bug report: the photo never loaded."),
                               (15.5, "Lovely to meet you, here is my card.")]
    for i, (m, text) in enumerate(said):
        s.append("transcript.jsonl", {"type": "transcript", "id": f"t{i}", "text": text, "audio_start": m * 60,
                                      "audio_end": m * 60 + 2, "final": True, "emitted_at": at(m)})
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, MARA))
    desk.compose(s)
    for text in ("too small to read", "app request", "photo never loaded", "Bug report"):
        assert text not in sent_to(desk), text
    assert "Lovely to meet you" in sent_to(desk) and "quadrat at low tide" in sent_to(desk)


def test_app_requests_said_twice_and_his_words_after_are_left_out(home):
    """(w12) Atin, Dec 3, 10:02 AM: Whisper wrote his "app request" as "App requests." twice, then his words."""
    s = Session.create("personal", "gregorovich", "private", "file")
    said = CONVERSATION[1:] + [(15.1, "App requests."), (15.12, "App requests."),
                               (15.2, "Make it so that if I tap on these words at the top of the screen that they "
                                      "slide down and reveal a full transcript."),
                               (15.5, "Lovely to meet you, here is my card.")]
    for i, (m, text) in enumerate(said):
        s.append("transcript.jsonl", {"type": "transcript", "id": f"t{i}", "text": text, "audio_start": m * 60,
                                      "audio_end": m * 60 + 2, "final": True, "emitted_at": at(m)})
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, MARA))
    desk.compose(s)
    for text in ("App requests", "slide down"):
        assert text not in sent_to(desk), text
    assert "Lovely to meet you" in sent_to(desk) and "quadrat at low tide" in sent_to(desk)


def test_a_typed_line_a_typed_label_claims_is_left_out_on_a_live_session(home):
    """Typed "How do I end a session?" then typed "app question": its event has no `to`, the live desk knows."""
    write_contact(home)
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, MARA))

    async def scenario() -> None:
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub, leave=desk))) as client:
            ws, sid = await started(client)
            live = hub.live[sid]
            now = dt.datetime.now().astimezone()
            for i, (_, text) in enumerate(CONVERSATION[1:]):
                live.session.append("transcript.jsonl", {
                    "type": "transcript", "id": f"m{i}", "text": text, "audio_start": 0, "audio_end": 1,
                    "final": True, "emitted_at": (now - dt.timedelta(seconds=40 - i)).isoformat()})
            for text in ("How do I end a session?", "app question"):
                await ws.send_json({"type": "say", "text": text})
                while (m := await asyncio.wait_for(ws.receive_json(), 5)).get("kind") != "say" or m["text"] != text:
                    pass
            r = await client.post("/leave", json={"session_id": sid})
            assert (await r.json())["reason"] is None
            await ws.send_json({"type": "stop"})
            await ws.close()

    asyncio.run(scenario())
    assert "How do I end a session?" not in sent_to(desk) and "app question" not in sent_to(desk)
    assert "quadrat at low tide" in sent_to(desk)


def test_a_line_my_day_gave_back_is_the_rooms_again(home):
    """(W14 Day) A line a lone "My day." took and gave back is the room's: a Leave request may read it."""
    async def scenario() -> tuple:
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws, sid = await started(client)
            live = hub.live[sid]
            live.desk.history.extend([{"id": "t1", "mine": True}, {"id": "t2", "mine": True}, {"id": "t3"}])
            live.given_back.add("t2")
            ids = live.app_ids()
            await ws.send_json({"type": "stop"})
            await ws.close()
            return ids

    assert asyncio.run(scenario()) == frozenset({"t1"})


# --- round 2 (the Merge Captain on 7ceb07b, Dec 3, 3:05 AM) -----------------------------------------------------------

def test_a_typed_line_a_typed_label_claims_is_left_out_after_the_end(home):
    """Ended: typed "How do I end a session?" (its event has no `to`), then typed "app question": the first is his."""
    s = session_with(CONVERSATION, says=[(14.5, "How do I end a session?"), (14.55, "app question", {"to": "app"}),
                                         (14.8, "lovely to meet Mara")])
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, MARA))
    desk.compose(s)
    assert "How do I end a session?" not in sent_to(desk) and "app question" not in sent_to(desk)
    assert "lovely to meet Mara" in sent_to(desk)


def test_a_line_my_day_gave_back_is_read_on_a_live_session(home):
    """A lone "My day." took the next line, and the read gave it back: the room's, so the Leave request reads it,
    though a replay of the desk alone would take it as his."""
    write_contact(home)
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, MARA))

    async def scenario() -> None:
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub, leave=desk))) as client:
            ws, sid = await started(client)
            live = hub.live[sid]
            now = dt.datetime.now().astimezone()
            said = [text for _, text in CONVERSATION[1:]] + ["My day.", "Lunch with Mara at the dunes tomorrow."]
            for i, text in enumerate(said):
                live.session.append("transcript.jsonl", {
                    "type": "transcript", "id": f"m{i}", "text": text, "audio_start": 10.0 * i,
                    "audio_end": 10.0 * i + 2, "final": True,
                    "emitted_at": (now - dt.timedelta(seconds=40 - i)).isoformat()})
            live.given_back.add(f"m{len(said) - 1}")
            r = await client.post("/leave", json={"session_id": sid})
            assert (await r.json())["reason"] is None
            await ws.send_json({"type": "stop"})
            await ws.close()

    asyncio.run(scenario())
    assert "Lunch with Mara at the dunes" in sent_to(desk) and "My day." not in sent_to(desk)


def test_a_labels_claims_kept_in_session_json_are_left_out(home):
    """(W14 Talks) The claims a live session kept in session.json (`afterglow_left_out`) stay out after the end too."""
    s = session_with(CONVERSATION + [(14.5, "Remind me where the bathrooms are")])
    s.meta["afterglow_left_out"] = ["t6"]
    s.write_meta()
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, MARA))
    desk.compose(Session.find(s.session_id))
    assert "bathrooms" not in sent_to(desk) and "quadrat at low tide" in sent_to(desk)


def test_app_ids_reach_past_the_desks_history(home):
    """Every line not the room's (`not_room`), not only the desk's last 60, less a line given back."""
    async def scenario() -> frozenset:
        hub = server.Hub(engines.stt_factory("fake"), None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws, sid = await started(client)
            live = hub.live[sid]
            live.not_room.update({"old1", "old2"})
            live.given_back.add("old2")
            ids = live.app_ids()
            await ws.send_json({"type": "stop"})
            await ws.close()
            return ids

    assert asyncio.run(scenario()) == frozenset({"old1"})


# --- (w13 My Card) a card left, sent on the session's own link --------------------------------------------------

SECOND = b"\x10\x00" * 16000                         # one second of audio at 16 kHz


class Quiet(SayingNow):
    """Speech that hears nothing: the lines a test needs are written into the transcript itself."""

    async def flush(self) -> list:
        self.flushed += 1
        return []


async def until(ws, test, timeout: float = 8.0) -> dict:
    async def read() -> dict:
        while True:
            msg = await ws.receive_json()
            if test(msg):
                return msg
    return await asyncio.wait_for(read(), timeout)


async def heard(ws, seconds: int, first: int = 0) -> None:
    """`seconds` of audio sent from second `first`, acked."""
    for i in range(first, first + seconds):
        await ws.send_bytes(protocol.pack_frame(i * 16000, SECOND))
    end = (first + seconds) * 16000
    await until(ws, lambda m: m.get("type") == "ack" and m.get("samples", 0) >= end)


def card_left(ref: str, when: str | None = None, **extra) -> dict:
    when = when or dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
    return {"type": "leave", "ref": ref, "at": when, **extra}


async def answer_to(ws, ref: str, timeout: float = 8.0) -> dict:
    return await until(ws, lambda m: m.get("type") in ("leave", "error") and m.get("ref") == ref, timeout)


def line_of(said: tuple[float, float], text: str, when: str) -> dict:
    return {"type": "transcript", "id": f"t{said[0]:g}", "text": text, "audio_start": said[0],
            "audio_end": said[1], "final": True, "emitted_at": when}


def test_the_promise_said_as_he_taps_is_in_the_line_of_my_card(home):
    """(review of 9e134f3, M2; Fable test_1) The card left goes behind the audio before it: the words still being
    transcribed then are made final and read, and kept in the row."""
    write_contact(home)
    reply = json.dumps({"with": "", "began": "", "body": "we talked about drones. Ada will send the Monterey paper."})
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, reply))

    async def scenario() -> tuple[dict, str]:
        hub = server.Hub(SayingNow, None)
        async with TestClient(TestServer(server.build_app(hub, leave=desk))) as client:
            ws, sid = await started(client)
            await heard(ws, 4)                            # the promise ends at 3 s: said before the tap
            await ws.send_json(card_left("tap-1"))
            answer = await answer_to(ws, "tap-1")
            await ws.send_json({"type": "stop"})
            await ws.close()
            return answer, sid

    answer, sid = asyncio.run(scenario())
    assert answer == {"type": "leave", "ref": "tap-1", "kept": True}
    (row,) = Session.find(sid).rows("leave.jsonl")
    assert row["composed"].endswith("Ada will send the Monterey paper.") and row["ref"] == "tap-1"
    assert PROMISE in json.dumps(desk.backend.requests[0]["messages"], ensure_ascii=False)


def test_a_card_left_offline_reads_the_words_said_before_it_and_is_dated_when_left(home, monkeypatch):
    """(M2, M7) Sent late, after a burst of audio transcribed at once: its lines are those said before it (by their
    place in the audio, not when they were transcribed), never what was said after, and the row is dated when he
    left it, so the follow-ups file it under that day."""
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    write_contact(home)
    left = "2026-12-04T18:44:30.000-08:00"
    burst = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")   # everything transcribed just now

    async def scenario() -> tuple[dict, str]:
        hub = server.Hub(Quiet, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws, sid = await started(client)
            await heard(ws, 40)
            s = Session.find(sid)
            for said, text in (((2, 9), "Hi, I'm Mara Lin, I run the tide pool census up in Bodega every spring."),
                               ((10, 18), "We photograph each quadrat at low tide and let a model count them."),
                               ((20, 31), "I'll send you the paper on drone counts from Monterey, here's my card."),
                               ((41, 50), "Hi, I'm Jun, a different person entirely, after he left the card.")):
                s.append("transcript.jsonl", line_of(said, text, burst))
            await ws.send_json(card_left("late-1", left, tz="America/Los_Angeles"))
            answer = await answer_to(ws, "late-1")
            await ws.close()
            return answer, sid

    answer, sid = asyncio.run(scenario())
    assert answer["kept"] is True
    (row,) = Session.find(sid).rows("leave.jsonl")
    assert row["at"] == left and row["line"].startswith("CheckCon, Fri 6:44 PM: ")
    assert row["line"].endswith("we talked about I'll send you the paper on drone counts.")
    owed = [r for r in ledger.promise_rows(home, "personal", day="2026-12-04") if r["source"] == "leave"]
    assert [r["what"] for r in owed] == [row["line"]]


class HeldBackend(FakeBackend):
    """A model call that waits for the test (`go`), so the session can change under it."""

    def __init__(self, model: str, text: str):
        super().__init__(model, text)
        import threading

        self.inside, self.go = threading.Event(), threading.Event()

    def call(self, request: dict, within: float | None = None) -> Answer:
        self.inside.set()
        self.go.wait(10)
        return super().call(request, within)


def test_off_the_record_after_the_card_keeps_nothing_even_back_on(home):
    """(M1, Astra 1) Off the record and back while the line is written, while the card waits for the desk, and with
    the session ended before it is done: nothing is kept, and the phone is told so."""
    write_contact(home)
    reply = json.dumps({"with": "Mara Lin", "began": "", "body": "we talked about quadrats."})

    async def pause_and_return(ws) -> None:
        await ws.send_json({"type": "ai_out"})
        await until(ws, lambda m: m.get("type") == "event" and m.get("kind") == "ai_out")
        await ws.send_json({"type": "ai_in"})
        await until(ws, lambda m: m.get("type") == "event" and m.get("kind") == "ai_in")

    async def scenario(how: str) -> tuple[dict | None, str, HeldBackend]:
        backend = HeldBackend(leave.model_config().model, reply)
        desk = leave.Desk(backend=backend)
        hub = server.Hub(SayingNow, None)
        async with TestClient(TestServer(server.build_app(hub, leave=desk))) as client:
            ws, sid = await started(client)
            await heard(ws, 4)
            if how == "queued":
                desk._take()                              # another line is being written: this one waits its turn
            await ws.send_json(card_left(f"{how}-1"))
            if how == "queued":
                await asyncio.sleep(0.3)
                await pause_and_return(ws)
                desk._release()
                answer = await answer_to(ws, f"{how}-1")
            else:
                await asyncio.to_thread(backend.inside.wait, 5)
                await pause_and_return(ws)
                if how == "ended":
                    await ws.send_json({"type": "stop"})
                    await until(ws, lambda m: m.get("type") == "stopped")
                backend.go.set()
                answer = None if how == "ended" else await answer_to(ws, f"{how}-1")
                await asyncio.sleep(0.5)                  # an ended session's write would run on without its phone
            await ws.close()
            return answer, sid, backend

    for how in ("writing", "queued", "ended"):
        answer, sid, backend = asyncio.run(scenario(how))
        if answer is not None:
            assert answer == {"type": "leave", "ref": f"{how}-1", "kept": False, "reason": "off_record"}, how
        assert not (Session.find(sid).path / "leave.jsonl").exists(), how


def test_a_card_left_is_written_once_however_often_it_is_sent(home, monkeypatch):
    """(M8) Two sends at once start one line; a resend once settled, on the same link or a new one, is told the same
    answer with no call; a bad one is refused by its ref; off the record or with cards off, nothing is written."""
    write_contact(home)
    reply = json.dumps({"with": "", "began": "", "body": "we talked about drones."})
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, reply))

    async def scenario() -> tuple[list, str]:
        hub = server.Hub(SayingNow, None)
        async with TestClient(TestServer(server.build_app(hub, leave=desk))) as client:
            ws, sid = await started(client)
            await heard(ws, 4)
            twice = card_left("once-1", **{"with": "x"})
            await ws.send_json(twice)
            await ws.send_json(twice)
            seen = [await answer_to(ws, "once-1")]
            await ws.send_json(twice)
            seen.append(await answer_to(ws, "once-1"))
            for bad in ({**twice, "ref": "a b"}, {**twice, "at": "2026-12-04T18:44:00"}, {**twice, "with": 7}):
                await ws.send_json(bad)
                msg = await until(ws, lambda m: m.get("type") == "error")
                seen.append(msg["code"])
            await ws.send_json({"type": "ai_out"})
            await until(ws, lambda m: m.get("type") == "event" and m.get("kind") == "ai_out")
            await ws.send_json(card_left("out-1"))
            seen.append(await answer_to(ws, "out-1"))
            await ws.send_json({"type": "ai_in"})
            monkeypatch.setenv("FAMILIAR_LEAVE", "off")
            await ws.send_json(card_left("off-1"))
            seen.append(await answer_to(ws, "off-1"))
            await ws.close()
            return seen, sid

    seen, sid = asyncio.run(scenario())
    kept = {"type": "leave", "ref": "once-1", "kept": True}
    assert seen[:2] == [kept, kept] and seen[2:5] == ["bad_message"] * 3
    assert seen[5] == {"type": "leave", "ref": "out-1", "kept": False, "reason": "off_record"}
    assert seen[6] == {"type": "leave", "ref": "off-1", "kept": False, "reason": "off"}
    assert len(desk.backend.requests) == 1
    assert [r["ref"] for r in Session.find(sid).rows("leave.jsonl")] == ["once-1"]


def test_a_card_left_lands_in_its_own_session(home, monkeypatch):
    """(M3) The record goes on its own session's link: a newer session never takes it."""
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    write_contact(home)

    async def scenario() -> tuple[str, str]:
        hub = server.Hub(SayingNow, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            first, his = await started(client)
            await heard(first, 4)
            second, newer = await started(client)
            await first.send_json(card_left("mine-1"))
            assert (await answer_to(first, "mine-1"))["kept"] is True
            await first.close()
            await second.close()
            return his, newer

    his, newer = asyncio.run(scenario())
    assert his != newer and [r["ref"] for r in Session.find(his).rows("leave.jsonl")] == ["mine-1"]
    assert not (Session.find(newer).path / "leave.jsonl").exists()


def test_a_card_left_with_nothing_heard_is_kept_but_promises_nothing(home):
    """(M4, Fable test_2) A card left in a quiet moment keeps a row whose line is the head alone: the digest shows the
    card left, and `familiar promises` lists nothing Atin owes for it."""
    s = session_with(CONVERSATION)
    leave.record_shown(s, "CheckCon, Fri 6:31 PM", "", "", "quiet-1", 1)
    leave.record_shown(s, "CheckCon, Fri 6:44 PM: I'll send Mara the drone paper", "", "Mara Lin", "said-1", 1)
    owed = [r["what"] for r in ledger.promise_rows(home, "personal") if r["source"] == "leave"]
    assert owed == ["CheckCon, Fri 6:44 PM: I'll send Mara the drone paper"]
    assert any("CheckCon, Fri 6:31 PM" in r for r in digest.session_rows(s.path))
    assert [leave.body(x) for x in ("CheckCon, Fri 6:31 PM", "CheckCon, Fri 6:31 PM: ", "Fri 6:31 PM: hi",
                                    "we talked", "")] == ["", "", "hi", "we talked", ""]


class Backlog(Quiet):
    """Speech that takes its time (`PER_S` of work for each second of audio, in order), so a burst of audio the link
    just brought is transcribed well behind its arrival. Second `PROMISE_AT` holds the promise."""
    PER_S = 0.05
    PROMISE_AT = 37

    async def feed(self, pcm: bytes, first_sample: int) -> list:
        await asyncio.sleep(self.PER_S * (len(pcm) // 2) / 16000)
        s = first_sample // 16000
        text = PROMISE if s == self.PROMISE_AT else f"second {s}, and we kept talking about the tide pool census"
        return [{"text": text, "audio_start": float(s), "audio_end": s + 0.9, "final": True}]


def test_a_card_left_after_a_backlog_waits_for_the_words_before_it(home, monkeypatch):
    """(The verifier's MC1, 11:25 AM) Back online, 40 s of audio arrive at once and then the card left behind them:
    the line waits until all of it is transcribed (2 s here, past the 0.5 s a live flush is given), so the promise
    said 3 s before the tap reaches the model."""
    monkeypatch.setattr(leave, "HEAR_S", 0.5)
    write_contact(home)
    reply = json.dumps({"with": "", "began": "", "body": "we talked about drones."})
    desk = leave.Desk(backend=FakeBackend(leave.model_config().model, reply))

    async def scenario() -> dict:
        hub = server.Hub(Backlog, None)
        async with TestClient(TestServer(server.build_app(hub, leave=desk))) as client:
            ws, _ = await started(client)
            await heard(ws, 40)
            await ws.send_json(card_left("late-1", sample=40 * 16000))
            answer = await answer_to(ws, "late-1", 20)
            await ws.close()
            return answer

    assert asyncio.run(scenario())["kept"] is True
    (request,) = desk.backend.requests
    assert PROMISE in json.dumps(request["messages"], ensure_ascii=False)


def test_a_resend_reads_the_moment_the_card_was_left(home, monkeypatch):
    """(The verifier's MC2) The first write fails; the phone keeps the card and sends it again minutes of audio
    later: the line is still from its own moment (the place first read). A card this server never read (a restart, a
    relaunch's queue) reads the place the phone sends, not where the audio stands when it comes."""
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    write_contact(home)
    real, calls = leave.record_shown, []

    def flaky(*a, **k):
        calls.append(a)
        if len(calls) == 1:
            raise OSError("disk full")
        return real(*a, **k)

    monkeypatch.setattr(leave, "record_shown", flaky)
    when = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")

    async def scenario() -> tuple[list, str]:
        hub = server.Hub(Quiet, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws, sid = await started(client)
            await heard(ws, 12)
            s = Session.find(sid)
            s.append("transcript.jsonl", line_of((2, 10), "Mara Lin here, I run the tide pool census up in Bodega "
                                                 "every spring, and I will send you the quadrat protocol tonight "
                                                 "with the photographs from the last low tide", when))
            await ws.send_json(card_left("again-1"))
            await asyncio.sleep(1.0)                      # the write failed: no answer, the phone keeps it
            await heard(ws, 300, first=12)
            s.append("transcript.jsonl", line_of((280, 290), "Jun Park, someone else entirely, long after the "
                                                 "card was left", when))
            await ws.send_json(card_left("again-1"))
            seen = [await answer_to(ws, "again-1")]
            await ws.send_json(card_left("sent-1", sample=12 * 16000))
            seen.append(await answer_to(ws, "sent-1"))
            await ws.close()
            return seen, sid

    seen, sid = asyncio.run(scenario())
    assert [a["kept"] for a in seen] == [True, True]
    rows = {r["ref"]: r["line"] for r in Session.find(sid).rows("leave.jsonl")}
    assert set(rows) == {"again-1", "sent-1"}
    assert all("Mara Lin" in line and "Jun" not in line for line in rows.values()), rows


def test_people_met_after_the_card_are_not_offered_for_it(home):
    """(The verifier's MC3) Read by its place, a card's people are those whose cards followed its own lines, and its
    typed lines end soon after them: not the next person met, however soon their line was transcribed."""
    s = Session.create("personal", "gregorovich", "private", "file")
    s.append("transcript.jsonl", line_of((2, 9), "Hi, I'm Mara Lin, I run the tide pool census up in Bodega", at(1)))
    s.append("cards.jsonl", {"type": "card", "id": "c1", "kind": "person", "text": "Mara Lin", "emitted_at": at(1),
                             "heard": "introduced", "person": {"slug": "mara-lin", "name": "Mara Lin"}})
    s.append("transcript.jsonl", line_of((300, 309), "Hi, I'm Jun Park, met after the card was left", at(1.01)))
    s.append("cards.jsonl", {"type": "card", "id": "c2", "kind": "person", "text": "Jun Park", "emitted_at": at(1.01),
                             "heard": "introduced", "person": {"slug": "jun-park", "name": "Jun Park"}})
    s.append("events.jsonl", {"type": "event", "id": "e1", "kind": "say", "at": at(1.005), "text": "the quadrat one"})
    s.append("events.jsonl", {"type": "event", "id": "e2", "kind": "say", "at": at(6), "text": "for Jun, later"})
    win = leave.window(s, through=10.0)
    assert [text for _, text in win.lines] == ["Hi, I'm Mara Lin, I run the tide pool census up in Bodega"]
    assert [p[1] for p in win.people] == ["Mara Lin"]
    assert [text for _, text in win.typed] == ["the quadrat one"]


def test_a_place_that_is_not_a_whole_number_of_samples_is_refused(home):
    """`sample` is optional; anything but a whole number of samples from 0 is `bad_message`, refused by its ref."""
    write_contact(home)

    async def scenario() -> list:
        hub = server.Hub(Quiet, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws, _ = await started(client)
            seen = []
            for bad in (-1, 1.5, "160000", True):
                await ws.send_json(card_left("bad-1", sample=bad))
                seen.append((await answer_to(ws, "bad-1"))["code"])
            await ws.close()
            return seen

    assert asyncio.run(scenario()) == ["bad_message"] * 4


MARA_SAID = ("Hi, I'm Mara Lin, I run the tide pool census up in Bodega every spring, and I will send you the quadrat "
        "protocol tonight with the photographs from the last low tide.")


async def until_rows(session: Session, name: str, n: int, timeout: float = 10.0) -> list[dict]:
    end = asyncio.get_running_loop().time() + timeout
    while len(rows := session.rows(name)) < n and asyncio.get_running_loop().time() < end:
        await asyncio.sleep(0.05)
    return rows


def test_a_card_left_at_end_is_written_after_a_restart(home):
    """(Captain, 1:59 PM: data loss first) He leaves his card and taps End; the server stops (a deploy, a restart)
    while the line is still being written, after the session ended, so the phone has let it go. The next server finds
    it noted and writes it, once, from its own moment, dated when he left it; a third start writes nothing."""
    write_contact(home)
    reply = json.dumps({"with": "Mara Lin", "began": "", "body": "we talked about quadrats."})
    held = HeldBackend(leave.model_config().model, reply)
    left = "2026-12-04T18:44:30.000-08:00"

    async def scenario() -> tuple[str, list[int]]:
        hub = server.Hub(Quiet, None)
        async with TestClient(TestServer(server.build_app(hub, leave=leave.Desk(backend=held)))) as client:
            ws, sid = await started(client)
            await heard(ws, 12)
            now = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
            Session.find(sid).append("transcript.jsonl", line_of((2, 10), MARA_SAID, now))
            await ws.send_json(card_left("end-1", left, sample=12 * 16000, tz="America/Los_Angeles"))
            await ws.send_json({"type": "stop"})
            await until(ws, lambda m: m.get("type") == "stopped")
            await asyncio.to_thread(held.inside.wait, 5)  # the line is being written: the server stops now
            for task in list(hub._tasks):
                task.cancel()
            await ws.close()
        held.go.set()
        s = Session.find(sid)
        assert s.meta.get("stopped_at") and not s.rows("leave.jsonl") and list(leave.pending(s)) == ["end-1"]
        calls = []
        for _ in range(2):                                # the next start writes it; the one after, nothing
            desk = leave.Desk(backend=FakeBackend(leave.model_config().model, reply))
            async with TestClient(TestServer(server.build_app(server.Hub(Quiet, None), leave=desk))):
                await until_rows(s, "leave.jsonl", 1)
                await asyncio.sleep(0.3)
            calls.append(len(desk.backend.requests))
        return sid, calls

    sid, calls = asyncio.run(scenario())
    s = Session.find(sid)
    (row,) = s.rows("leave.jsonl")
    assert row["ref"] == "end-1" and row["at"] == left and row["with"] == "Mara Lin"
    assert row["line"] == "CheckCon, Fri 6:44 PM: we talked about quadrats." and calls == [1, 0]
    assert leave.pending(s) == {}


def test_a_card_left_before_a_pause_keeps_nothing_however_late_it_comes(home, monkeypatch):
    """(Captain, 1:59 PM) Left offline, then the panel paused the session before the phone came back: the card
    reaches the server after the pause and keeps nothing. One left after the return is kept as ever."""
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    write_contact(home)

    async def scenario() -> tuple[list, str]:
        hub = server.Hub(Quiet, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws, sid = await started(client)
            await heard(ws, 12)
            now = dt.datetime.now().astimezone()
            said = now.isoformat(timespec="milliseconds")
            Session.find(sid).append("transcript.jsonl", line_of((2, 10), MARA_SAID, said))
            before = (now - dt.timedelta(seconds=1)).isoformat(timespec="milliseconds")
            viewer = await client.ws_connect("/ws")
            await viewer.send_json({"type": "watch", "session_id": sid})
            await viewer.send_json({"type": "ai_out"})
            await until(ws, lambda m: m.get("type") == "event" and m.get("kind") == "ai_out")
            await viewer.send_json({"type": "ai_in"})
            await until(ws, lambda m: m.get("type") == "event" and m.get("kind") == "ai_in")
            await ws.send_json(card_left("before-1", before, sample=12 * 16000))
            seen = [await answer_to(ws, "before-1")]
            after = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
            await ws.send_json(card_left("after-1", after))
            seen.append(await answer_to(ws, "after-1"))
            await viewer.close()
            await ws.close()
            return seen, sid

    seen, sid = asyncio.run(scenario())
    assert seen[0] == {"type": "leave", "ref": "before-1", "kept": False, "reason": "off_record"}
    assert seen[1]["kept"] is True
    assert [r["ref"] for r in Session.find(sid).rows("leave.jsonl")] == ["after-1"]


def test_only_ended_sessions_cards_left_are_written_at_start(home):
    """A restart writes the cards of ended sessions alone (an open one's phone sends its own again), skips one
    settled or kept, and settles one left before a pause without writing it."""
    def session(stopped: bool) -> Session:
        s = Session.create("personal", "gregorovich", "private", "file")
        if stopped:
            s.stop()
        return s

    at = dt.datetime(2026, 12, 4, 18, 44, tzinfo=PT)
    open_, ended, quiet = session(False), session(True), session(True)
    for s in (open_, ended, quiet):
        leave.note_pending(s, "c-1", at, "", None, 16000)
    leave.note_pending(ended, "c-2", at, "", None, 16000)
    leave.settle_pending(ended, "c-2", "off_record")
    leave.note_pending(ended, "c-3", at, "", None, 16000)
    leave.record_shown(ended, "CheckCon, Fri 6:44 PM", "", "", "c-3", 1)
    quiet.meta[leave.VIEWER_PAUSES] = [[at.timestamp() + 30, None]]     # a viewer's pause after it, still open
    quiet.write_meta()
    found = {s.session_id: list(cards) for s, cards in leave.unwritten(home)}
    assert found == {ended.session_id: ["c-1"], quiet.session_id: ["c-1"]}
    assert leave.paused_after(quiet, at) and not leave.paused_after(ended, at)
    assert leave.place_noted(ended, "c-1") == 16000 and leave.place_noted(ended, "nope") is None


def test_a_card_left_inside_a_pause_that_ended_before_it_came_keeps_nothing(home, monkeypatch):
    """(The verifier of d645f6ad, 7) The panel paused while the phone was offline, he left his card inside the pause,
    and the pause ended before the phone came back: the card keeps nothing, live or at a restart's catch-up."""
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    write_contact(home)

    async def scenario() -> tuple[dict, str]:
        async with TestClient(TestServer(server.build_app(server.Hub(Quiet, None)))) as client:
            ws, sid = await started(client)
            await heard(ws, 12)
            said = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
            Session.find(sid).append("transcript.jsonl", line_of((2, 10), MARA_SAID, said))
            viewer = await client.ws_connect("/ws")
            await viewer.send_json({"type": "watch", "session_id": sid})
            await viewer.send_json({"type": "ai_out"})
            await until(ws, lambda m: m.get("type") == "event" and m.get("kind") == "ai_out")
            await asyncio.sleep(0.02)
            inside = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
            await asyncio.sleep(0.02)
            await viewer.send_json({"type": "ai_in"})
            await until(ws, lambda m: m.get("type") == "event" and m.get("kind") == "ai_in")
            await ws.send_json(card_left("inside-1", inside, sample=12 * 16000))
            seen = await answer_to(ws, "inside-1")
            await viewer.close()
            await ws.close()
            return seen, sid

    seen, sid = asyncio.run(scenario())
    assert seen == {"type": "leave", "ref": "inside-1", "kept": False, "reason": "off_record"}
    s = Session.find(sid)
    assert not s.rows("leave.jsonl")
    at = dt.datetime(2026, 12, 4, 18, 44, 30, tzinfo=PT)
    assert leave.VIEWER_PAUSES == server.VIEWER_PAUSES
    w = at.timestamp()
    for span, dropped in (([w - 30, w + 30], True), ([w - 300, w - 240], False), ([w - 30, None], True),
                          ([w + 30, w + 60], True), ([w - 60, w + 0.002], True), ([w - 60, w + 0.0005], False),
                          (["x", "y"], False), (7, False)):
        t = Session.create("personal", "gregorovich", "private", "file")
        t.meta[leave.VIEWER_PAUSES] = [span]
        t.append("events.jsonl", {"type": "event", "kind": "ai_out", "at": "2026-12-04T18:50:00.000-08:00"})
        assert leave.paused_after(t, at) is dropped, span   # his own pause (an event alone) is not read


def test_one_unreadable_session_never_skips_the_others_catch_up(home):
    """(The verifier of d645f6ad, 6) A session.json that parses but is no object, or a broken pending file, is passed
    over alone: every other ended session's cards are still found."""
    at = dt.datetime(2026, 12, 4, 18, 44, tzinfo=PT)
    good, worse, bad = (Session.create("personal", "gregorovich", "private", "file") for _ in range(3))
    for s in (good, worse):
        leave.note_pending(s, "c-1", at, "", None, 16000)
    good.stop()
    (worse.path / "session.json").write_text("[]")
    (bad.path / leave.PENDING).write_text('{"ref": "x-1", "at": "nope"\n[1,2]\n"x"\n{"ref": 3}\n')
    bad.stop()
    found = {s.session_id: list(cards) for s, cards in leave.unwritten(home)}
    assert found == {good.session_id: ["c-1"]}


def test_a_card_left_offline_after_his_own_pause_and_return_is_kept(home, monkeypatch):
    """Offline, he paused, came back and then left his card: the phone sends the pause, the return and the card when
    it reconnects, and the server dates the pause by its arrival, after the card's own `at`. His own pauses are the
    phone's to judge (it drops a card left before one): the card is kept."""
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    write_contact(home)

    async def scenario() -> dict:
        async with TestClient(TestServer(server.build_app(server.Hub(Quiet, None)))) as client:
            ws, sid = await started(client)
            await heard(ws, 12)
            left = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")   # tapped offline, earlier
            said = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
            Session.find(sid).append("transcript.jsonl", line_of((2, 10), MARA_SAID, said))
            await asyncio.sleep(0.02)
            await ws.send_json({"type": "ai_out"})
            await until(ws, lambda m: m.get("type") == "event" and m.get("kind") == "ai_out")
            await ws.send_json({"type": "ai_in"})
            await until(ws, lambda m: m.get("type") == "event" and m.get("kind") == "ai_in")
            await ws.send_json(card_left("mine-1", left, sample=12 * 16000))
            seen = await answer_to(ws, "mine-1")
            await ws.close()
            return seen

    assert asyncio.run(scenario())["kept"] is True


def test_a_pause_the_server_took_after_it_noted_a_card_keeps_it_from_a_restart(home, monkeypatch):
    """(The verifier of 27b9af89, d4) The card came and was noted; he went off the record while its line was written
    (his phone dropped it); the server stopped before settling it. The next start writes nothing: the server took his
    pause after it took the card, both on its own clock. A pause it took before the card (his own, sent offline ahead
    of it) does not count."""
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    write_contact(home)
    at = dt.datetime(2026, 12, 4, 18, 44, 30, tzinfo=PT)

    def ended(ref: str, pause_after_s: float) -> Session:
        s = Session.create("personal", "gregorovich", "private", "file")
        s.append("transcript.jsonl", line_of((2, 10), MARA_SAID, "2026-12-04T18:44:20.000-08:00"))
        if pause_after_s < 0:
            took = dt.datetime.now().astimezone() + dt.timedelta(seconds=pause_after_s)
            s.append("events.jsonl", {"type": "event", "kind": "ai_out", "at": took.isoformat(timespec="milliseconds")})
        leave.note_pending(s, ref, at, "", None, 12 * 16000)
        if pause_after_s >= 0:
            took = dt.datetime.now().astimezone() + dt.timedelta(seconds=pause_after_s)
            s.append("events.jsonl", {"type": "event", "kind": "ai_out", "at": took.isoformat(timespec="milliseconds")})
        s.stop()
        return s

    after, same, before = ended("after-1", 2.0), ended("same-1", 0.0), ended("before-1", -2.0)
    assert leave.paused_since_noted(after, "after-1") and not leave.paused_since_noted(before, "before-1")

    async def scenario() -> None:
        async with TestClient(TestServer(server.build_app(server.Hub(Quiet, None)))):
            await until_rows(before, "leave.jsonl", 1)
            await asyncio.sleep(0.3)

    asyncio.run(scenario())
    assert not after.rows("leave.jsonl") and not same.rows("leave.jsonl")
    assert leave.pending(after) == {} and leave.pending(same) == {}
    assert [r["ref"] for r in before.rows("leave.jsonl")] == ["before-1"]


def test_a_live_sessions_resends_read_its_events_once_and_a_pause_since_still_counts(home, monkeypatch):
    """(The verifier of 1957be52, note 2) Each resend of a card noted and not yet settled asked whether the server took
    a pause since it noted it, reading all of events.jsonl on the event loop, once for each card at each relink. Now a
    live session reads it once and again only after a pause or a return; the rule is unchanged: he went off the record
    after the card came, so a resend after his return keeps nothing."""
    monkeypatch.setenv("FAMILIAR_LEAVE_MODEL", "fake")
    write_contact(home)
    monkeypatch.setattr(leave, "record_shown", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    real, reads = leave.last_paused, []
    monkeypatch.setattr(leave, "last_paused", lambda s: reads.append(s.session_id) or real(s))

    async def scenario() -> dict:
        hub = server.Hub(Quiet, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws, sid = await started(client)
            await heard(ws, 12)
            Session.find(sid).append("transcript.jsonl", line_of(
                (2, 10), MARA_SAID, dt.datetime.now().astimezone().isoformat(timespec="milliseconds")))
            for _ in range(4):                            # the first write and three resends all fail: no answer
                await ws.send_json(card_left("again-1"))
                await asyncio.sleep(0.4)
            once = len(reads)
            for kind in ("ai_out", "ai_in"):
                await ws.send_json({"type": kind})
                await until(ws, lambda m, k=kind: m.get("type") == "event" and m.get("kind") == k)
            await ws.send_json(card_left("again-1"))
            seen = await answer_to(ws, "again-1")
            await ws.close()
            return {"once": once, "after": len(reads), "seen": seen}

    out = asyncio.run(scenario())
    assert out["once"] == 1, "three resends read events.jsonl once"
    assert out["after"] == 2, "read again after the pause"
    assert (out["seen"]["kept"], out["seen"].get("reason")) == (False, "off_record")
