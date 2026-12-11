"""W22 H1: HIGHLIGHT, the server (Atin's day-one notes, Dec 4: one press keeps "what caught my eye"). The span rule,
the message, the marks.jsonl row, the deeper look asked about the stretch whatever the dial says, and the server's
press from the phone to its two cards. Every conversation here is synthetic, and no test calls a model."""
import asyncio
import datetime as dt
import time

from test_w5_listener import Script
from test_w5_server import START, barrier, next_of, rows
from test_w16_wake import serve, spoken
from test_w18_deep import QUESTION, deep_engine, looked

from familiar import deep as fdeep
from familiar import help as fhelp
from familiar import highlight as fhighlight
from familiar import listener as fl
from familiar import server
from familiar.protocol import HIGHLIGHT, HIGHLIGHT_S

AT = dt.datetime(2026, 12, 4, 14, 14, 3, tzinfo=dt.timezone(dt.timedelta(hours=-8)))   # a past tap: never "ahead"
CLOCK = f"{AT.astimezone():%I:%M %p}".lstrip("0")                                  # as the server's clock tells it
POINT = '{"facet": "point", "text": "The archive plan never says who may take a line back out once it is trained on."}'


def line(start: float, end: float, text: str, lid: str = "") -> dict:
    return {"type": "transcript", "id": lid or f"t{int(start)}", "text": text, "audio_start": start,
            "audio_end": end, "final": True, "emitted_at": "2026-12-05T14:14:00.000-08:00"}


SESSION = [line(0.0, 10.0, "Wren Ito: We started with the orchard data."),
           line(25.0, 35.0, "Dana Reyes: The plots were never mapped twice."),     # under way 60 s before the tap
           line(40.0, 50.0, "Wren Ito: So the yields cannot be compared."),
           line(85.0, 92.0, "Dana Reyes: Unless the river moved the boundary."),  # under way at the tap
           line(95.0, 100.0, "Wren Ito: It did, in 1911.")]                         # after the tap


def same(a: float) -> float:
    return a


# --- the span --------------------------------------------------------------------------------------------------------

def test_a_press_keeps_the_minute_back_widened_to_the_line_under_way_then_and_the_line_under_way_at_the_tap():
    """The acceptance: a press 90 s in keeps the lines from 30 s to 90 s, the one begun at 25 s whole, and the one
    under way at the tap, never one begun after it."""
    s = fhighlight.span(SESSION, 90.0, same)
    assert [x["text"] for x in s.lines] == [SESSION[1]["text"], SESSION[2]["text"], SESSION[3]["text"]]
    assert (s.start, s.end, s.back, s.ahead) == (25.0, 92.0, 65.0, 2.0)
    s = fhighlight.span(SESSION[2:], 90.0, same)                            # nothing straddles the minute back
    assert (s.start, s.back) == (40.0, HIGHLIGHT_S)


def test_the_minute_back_is_the_sessions_clock_so_time_off_the_record_counts():
    """50 s off the record after 60 s of audio: the stored audio before the pause is 50 s further back."""
    lines = [line(20.0, 28.0, "a"), line(40.0, 48.0, "b"), line(62.0, 70.0, "c")]
    s = fhighlight.span(lines, 80.0, lambda a: a + (50.0 if a >= 60.0 else 0.0))
    assert [x["text"] for x in s.lines] == ["c"] and s.back == HIGHLIGHT_S


def test_a_quiet_minute_keeps_no_lines_and_its_stretch_is_the_minute():
    s = fhighlight.span(SESSION[:1], 90.0, same)
    assert s.lines == () and (s.start, s.end, s.back, s.ahead) == (90.0, 90.0, HIGHLIGHT_S, 0.0)


# --- the message, the row, the cards ---------------------------------------------------------------------------------

def test_the_message_reads_its_id_time_sample_and_via():
    press = fhighlight.read({"id": "h-1", "at": AT.isoformat(), "sample": 1_440_000, "via": "shortcut"})
    assert press == fhighlight.Press("h-1", AT, 1_440_000, "shortcut")
    assert fhighlight.read({"id": "h2"}) == fhighlight.Press("h2", None, None, "phone")
    ahead = (dt.datetime.now().astimezone() + dt.timedelta(minutes=5)).isoformat()
    assert fhighlight.read({"id": "h3", "at": ahead}).at is None              # a clock far ahead: the server's
    assert fhighlight.read({"id": "h4", "at": "soon"}).at is None
    assert fhighlight.read({"id": "h5", "sample": 1_440_000.0}).sample == 1_440_000    # a JSON number
    for bad in ({}, {"id": ""}, {"id": "h 5"}, {"id": "h6", "sample": -1}, {"id": "h7", "sample": True},
                {"id": "h8", "sample": "12"}, {"id": "h8", "sample": float("inf")},
                {"id": "h8", "sample": float("nan")},
                {"id": "h9", "via": "g2"}, {"id": "h10", "at": 12}):
        assert fhighlight.read(bad) is None, bad


def test_its_row_says_tap_with_the_stretch_and_its_times_from_the_tap():
    s = fhighlight.span(SESSION, 90.0, same)
    row = fhighlight.row(fhighlight.Press("h1", AT, 1_440_000, "phone"), AT, 90.0, 90.0, s)
    assert (row["source"], row["via"], row["highlight"], row["text"], row["line"]) == ("tap", "phone", "h1", "", None)
    when = {k: dt.datetime.fromisoformat(v) for k, v in row["span"].items()}
    assert when == {"from": AT - dt.timedelta(seconds=65), "to": AT + dt.timedelta(seconds=2)}
    assert [x["id"] for x in row["lines"]] == ["t25", "t40", "t85"] and dt.datetime.fromisoformat(row["at"]) == AT
    nominal = {k: dt.datetime.fromisoformat(v) for k, v in fhighlight.nominal(AT).items()}
    assert nominal == {"from": AT - dt.timedelta(seconds=HIGHLIGHT_S), "to": AT}
    assert fhighlight.kept_text(AT) == f"Highlighted {CLOCK} · the last minute"
    assert fhighlight.refused_text(AT) == f"Highlight at {CLOCK} not kept: you were off the record."


def test_familiar_marks_shows_a_press_beside_a_spoken_mark(tmp_path):
    s = fhighlight.span(SESSION, 90.0, same)
    press = {**fhighlight.row(fhighlight.Press("h1", AT, None, "shortcut"), AT, 90.0, 90.0, s),
             "realm": "personal", "session_id": "s1", "after": []}
    said = {"at": AT.isoformat(), "source": "spoken", "text": "the river", "realm": "personal", "session_id": "s1",
            "line": {"at": AT.isoformat(), "text": "Mark that: the river"}, "before": []}
    shown = fhelp.show_marks([press, said], tmp_path)
    assert "· tap · personal s1" in shown and "HIGHLIGHT (shortcut)" in shown
    assert "heard [" in shown and "Unless the river moved the boundary." in shown
    assert "said [" in shown and "Mark that: the river" in shown


# --- the deeper look -------------------------------------------------------------------------------------------------

def test_the_looks_turn_carries_the_stretch_as_atin_highlighted_and_its_own_ask():
    st = fdeep.State(fdeep.Settings())
    for x in SESSION:
        st.heard(x["audio_start"], x["audio_end"], x["text"])
    st.speech, st.read_to = 33.0, 40.0
    earlier, inside = st.begin_highlight(500.0, 25.0, 92.0)
    assert [t for t, _ in earlier] == [0.0] and [t for t, _ in inside] == [25.0, 40.0, 85.0]
    assert (st.speech, st.read_to, st.last_start) == (33.0, 40.0, 500.0)    # the cadence's own, untouched
    turn = st.highlight_turn(earlier, inside, 25.0, 92.0, mode="talk", clock_note="It is 2:14 PM.",
                             now_wall=time.time())
    assert "<atin_highlighted from=00:25 to=01:32>\n[00:25] Dana Reyes: The plots" in turn
    assert "[00:00] Wren Ito: We started" in turn.split("<atin_highlighted")[0]
    assert turn.endswith(fdeep.HIGHLIGHT_ASK) and fdeep.MODE_LINE["talk"] in turn
    assert all(d not in turn for d in fdeep.DIAL_LINE.values())


def test_the_look_takes_the_phones_lines_cut_a_little_apart_from_atlas():
    """(Merge's verifier) With the phone's words on, the look holds the phone's lines, cut a little apart from the
    Atlas lines the stretch was measured on: a line is the stretch's when its middle is, so one begun 0.4 s before the
    stretch is in, and neither the line before it (which runs 0.3 s into it) nor one begun just before its end is."""
    st = fdeep.State(fdeep.Settings())
    st.heard(80.0, 85.3, "Wren Ito: So the yields cannot be compared.")
    st.heard(84.6, 91.8, "Dana Reyes: Unless the river moved the boundary.")
    st.heard(91.5, 99.0, "Wren Ito: It did, in 1911.")
    earlier, inside = st.begin_highlight(500.0, 85.0, 92.0)
    assert [t for t, _ in inside] == [84.6] and [t for t, _ in earlier] == [80.0]


def hear_session(e: fl.Engine) -> None:
    for x in SESSION:
        e.heard(x["audio_start"], x["audio_end"], x["text"], x["audio_end"])


def test_a_press_is_looked_at_at_once_with_the_dial_off_and_inside_the_gap():
    e, look = deep_engine(gap=3600.0, every=3600.0, look=Script("claude-opus-5-5", [POINT]))
    hear_session(e)
    e.set_deep("off")
    e.deep.last_start = 99.0                                              # a look a second ago: the gap holds
    assert e.highlight(fhighlight.Look("h1", 25.0, 92.0)) is True
    started, reply = looked(e, 100.0)
    assert started.trigger == HIGHLIGHT and reply.key == started.key
    assert reply.card == {"kind": "comment", "text": POINT.split('"text": "')[1][:-2], "deep": True,
                          "facet": "point", "highlight": "h1"}
    assert reply.request["trigger"] == HIGHLIGHT and reply.request["highlight"] == "h1"
    turn = look.requests[0]["messages"][0]["content"][1]["text"]
    assert "<atin_highlighted from=00:25 to=01:32>" in turn and "It did, in 1911." not in turn.split("</atin_")[0]
    assert looked(e, 101.0) == []                                         # one look a press; the dial is off


def test_a_press_waits_for_a_look_under_way_and_the_dial_off_never_closes_its_own():
    gate = asyncio.Event()

    class Held(Script):
        def call(self, request):
            while not gate.is_set():
                time.sleep(0.01)
            return super().call(request)

    async def go():
        e, look = deep_engine(look=Held("claude-opus-5-5", [QUESTION, POINT]))
        hear_session(e)
        e._poll_deep(100.0)                                               # a look on the clock begins
        clocked = e.deep_task
        e.highlight(fhighlight.Look("h1", 25.0, 92.0))
        e._poll_deep(101.0)
        assert e.deep_task is clocked and e.highlights                   # it waits its turn
        gate.set()
        await clocked
        e.take()                                                          # its card reached the server
        e._poll_deep(102.0)
        assert e.deep_span is not None and e.highlights == []
        gate.clear()
        e.set_deep("off")
        assert e.deep_closed is None                                      # he asked for this one
        gate.set()
        await e.deep_task
        out = e.take()
        assert [r.card["highlight"] for r in out if getattr(r, "card", None) and "highlight" in r.card] == ["h1"]
        assert e.deep_span is None
    asyncio.run(go())


def test_no_deeper_look_here_keeps_the_press_alone_and_a_runaway_stops_at_twice_the_ceiling():
    e = deep_engine()[0]
    e.deep = None
    assert e.highlight(fhighlight.Look("h1", 0.0, 10.0)) is False
    e, look = deep_engine(look=Script("claude-opus-5-5", [POINT]))
    hear_session(e)
    e.deep.spent = [(time.monotonic(), fhighlight.CEILING_TIMES * e.deep.s.max_usd_hour)]
    e.set_deep("off")
    e.highlight(fhighlight.Look("h1", 25.0, 92.0))
    assert looked(e, 100.0) == [] and look.requests == [] and e.highlights == []


def test_a_stretch_with_no_lines_asks_nothing():
    e, look = deep_engine()
    hear_session(e)
    looks, last = e.deep.looks, e.deep.last_start
    e.highlight(fhighlight.Look("h1", 200.0, 260.0))
    started, reply = looked(e, 300.0)
    assert started.trigger == HIGHLIGHT and reply.card is None and look.requests == []
    assert (e.deep.looks, e.deep.last_start) == (looks, last)            # nothing asked: the dial's gap is not owed


# --- the server ------------------------------------------------------------------------------------------------------

def test_a_press_is_confirmed_at_once_kept_and_looked_at_even_with_the_deeper_cards_off(tmp_path, monkeypatch):
    """The `mark` card at once, with `highlight` and `span`; the row in marks.jsonl; the look's card threaded under it
    by `highlight`, with his `deep` off. A press sent again (the phone sends it on every link until a card carries
    its id) is answered with the same `mark` card and kept no second time; a bad one is refused by its id as `ref`."""
    monkeypatch.setattr(fhighlight, "WAIT_S", 0.3)                       # no audio here: the wait runs out
    made: list = []

    def factory(info):
        e, _ = deep_engine(gap=3600.0, every=3600.0, look=Script("claude-opus-5-5", [POINT]))
        made.append(e)
        return fl.SessionListener(e)

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        seen: list = []
        await ws.send_json({"type": "prefs", "deep": "off"})
        for x in SESSION:
            await spoken(hub, sid, x["text"], x["audio_start"])
        hub.live[sid].next_sample = 120 * 16000
        await ws.send_json({"type": HIGHLIGHT, "id": "h1", "at": AT.isoformat(), "sample": 90 * 16000})
        mark = await next_of(ws, "card", seen, kind="mark")
        assert (mark["text"], mark["highlight"]) == (f"Highlighted {CLOCK} · the last minute", "h1")
        assert mark["span"] == fhighlight.nominal(AT)
        deep = await next_of(ws, "card", seen, deep=True)
        assert (deep["highlight"], deep["facet"]) == ("h1", "point")
        await ws.send_json({"type": HIGHLIGHT, "id": "h1", "at": AT.isoformat(), "sample": 90 * 16000})
        assert await next_of(ws, "card", seen) == mark                    # sent again: its card, again
        await ws.send_json({"type": HIGHLIGHT, "id": "h 2"})
        refused = await next_of(ws, "error", seen)
        assert refused["code"] == "bad_message" and "ref" not in refused
        await ws.send_json({"type": HIGHLIGHT, "id": "h3", "via": "g2"})
        assert (await next_of(ws, "error", seen))["ref"] == "h3"
        await barrier(ws, seen)
        assert [m["id"] for m in seen if m["type"] == "card"] == [mark["id"], deep["id"], mark["id"]]
        assert made[0].deep_pref == "off"
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    (row,) = rows(tmp_path, "marks.jsonl")
    assert (row["source"], row["highlight"], row["via"]) == ("tap", "h1", "phone")
    assert [x["text"] for x in row["lines"]] == [x["text"] for x in SESSION[2:4]]   # spoken lines are 3 s long
    (req,) = [r for r in rows(tmp_path, "requests.jsonl") if r["trigger"] == HIGHLIGHT]
    assert req["card_id"] == [c for c in rows(tmp_path, "cards.jsonl") if c.get("deep")][0]["id"]


def test_the_stretch_waits_for_the_line_under_way_at_the_tap_to_arrive_final(tmp_path, monkeypatch):
    """(the Captain, Sat Dec 5) A line under way at the tap that runs on long after it is final only when it ends:
    the stretch is read once it has arrived (a final line ends past the tap), however long it ran, within WAIT_S."""
    monkeypatch.setattr(fhighlight, "WAIT_S", 5.0)

    def factory(info):
        return fl.SessionListener(deep_engine(gap=3600.0, every=3600.0)[0])

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        live = hub.live[sid]
        await spoken(hub, sid, SESSION[2]["text"], 40.0)
        live.next_sample = 90 * 16000                                     # the audio here ends at the tap
        await ws.send_json({"type": HIGHLIGHT, "id": "h1", "at": AT.isoformat(), "sample": 90 * 16000})
        await next_of(ws, "card", None, kind="mark")
        await asyncio.sleep(0.5)
        assert rows_of(tmp_path, "marks.jsonl") == []                     # still under way: not read yet
        await live.emit_line({"text": SESSION[3]["text"], "audio_start": 86.0, "audio_end": 104.0, "final": True})
        for _ in range(40):
            if rows_of(tmp_path, "marks.jsonl"):
                break
            await asyncio.sleep(0.05)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    (row,) = rows(tmp_path, "marks.jsonl")
    assert [x["text"] for x in row["lines"]] == [SESSION[2]["text"], SESSION[3]["text"]]
    assert dt.datetime.fromisoformat(row["span"]["to"]) == AT + dt.timedelta(seconds=14)


def test_a_press_sent_with_a_backlog_waits_for_the_transcriber_to_reach_it(tmp_path, monkeypatch):
    """(Merge's verifier) A phone back from a time offline sends its audio and then the press before Atlas has
    transcribed up to it: WAIT_S counts from when the transcriber reaches the tap, so the stretch has its lines."""
    monkeypatch.setattr(fhighlight, "WAIT_S", 0.3)
    reached = {"s": 50.0}                                                 # where the transcriber stands

    def factory(info):
        return fl.SessionListener(deep_engine(gap=3600.0, every=3600.0)[0])

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        live = hub.live[sid]
        live.next_sample = 100 * 16000                                    # the backlog is stored
        live.heard_to = lambda: reached["s"]
        await ws.send_json({"type": HIGHLIGHT, "id": "h1", "at": AT.isoformat(), "sample": 90 * 16000})
        await next_of(ws, "card", None, kind="mark")
        await asyncio.sleep(0.8)                                          # past WAIT_S, still behind the tap
        assert rows_of(tmp_path, "marks.jsonl") == []
        await spoken(hub, sid, SESSION[2]["text"], 40.0)
        reached["s"] = 91.0                                               # it reaches the tap
        await live.emit_line({"text": SESSION[3]["text"], "audio_start": 85.0, "audio_end": 89.0, "final": True})
        for _ in range(40):
            if rows_of(tmp_path, "marks.jsonl"):
                break
            await asyncio.sleep(0.05)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    (row,) = rows(tmp_path, "marks.jsonl")
    assert [x["text"] for x in row["lines"]] == [SESSION[2]["text"], SESSION[3]["text"]]


def test_end_while_a_press_waits_keeps_its_stretch(tmp_path, monkeypatch):
    """A press still waiting for its lines when he ends the session keeps its row, with the lines heard by then,
    before the session's files close (the stop waits for it once the transcriber has finished)."""
    def factory(info):
        return fl.SessionListener(deep_engine()[0])

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        live = hub.live[sid]
        await spoken(hub, sid, SESSION[2]["text"], 40.0)
        live.next_sample = 100 * 16000
        live.heard_to = lambda: 50.0                                      # the transcriber behind the tap
        await ws.send_json({"type": HIGHLIGHT, "id": "h1", "at": AT.isoformat(), "sample": 90 * 16000})
        await next_of(ws, "card", None, kind="mark")
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    (row,) = rows(tmp_path, "marks.jsonl")
    assert [x["text"] for x in row["lines"]] == [SESSION[2]["text"]]


def rows_of(home, name: str) -> list:
    found = list((home / "personal" / "sessions").glob(f"*/*/{name}"))
    return rows(home, name) if found else []


def test_a_press_made_off_the_record_keeps_nothing_and_its_card_says_so_once_back(tmp_path, monkeypatch):
    monkeypatch.setattr(fhighlight, "WAIT_S", 0.3)
    made: list = []

    def factory(info):
        e, look = deep_engine(look=Script("claude-opus-5-5", [POINT]))
        made.append(look)
        return fl.SessionListener(e)

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        await next_of(ws, "started")
        seen: list = []
        await ws.send_json({"type": "ai_out"})
        await ws.send_json({"type": HIGHLIGHT, "id": "h1", "at": AT.isoformat()})
        await ws.send_json({"type": HIGHLIGHT, "id": "h1", "at": AT.isoformat()})   # sent again: its card waits
        await barrier(ws, seen)
        assert [m for m in seen if m["type"] == "card"] == []
        await ws.send_json({"type": "ai_in"})
        card = await next_of(ws, "card", seen, kind="mark")
        assert (card["text"], card["highlight"]) == (fhighlight.refused_text(AT), "h1")
        assert "span" not in card
        await ws.send_json({"type": HIGHLIGHT, "id": "h1", "at": AT.isoformat()})
        assert await next_of(ws, "card", seen) == card                    # and once shown, that card again
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    serve(tmp_path, monkeypatch, factory, scenario)
    marks = next((tmp_path / "personal" / "sessions").glob("*/*")) / "marks.jsonl"
    assert not marks.exists() or marks.read_text().strip() == ""
    assert made[0].requests == []


def test_a_revived_session_still_owes_the_card_of_a_press_made_off_the_record(tmp_path, monkeypatch):
    """(the verifier of 162abeca) A press made off the record is kept in session.json: after a restart, its resend is
    no new press (nothing kept), and its card still comes once he is back on the record, once."""
    def factory(info):
        return fl.SessionListener(deep_engine()[0])

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        await spoken(hub, sid, SESSION[2]["text"], 40.0)
        await ws.send_json({"type": "ai_out"})
        await next_of(ws, "event", None, kind="ai_out")
        await ws.send_json({"type": HIGHLIGHT, "id": "h2", "at": AT.isoformat()})
        await asyncio.sleep(0.2)
        await ws.close()
        for _ in range(200):
            await asyncio.sleep(0.05)
            if sid not in hub.live:
                break
        assert sid not in hub.live                                         # closed: the resume revives it from disk
        ws = await client.ws_connect("/ws")
        await ws.send_json({"type": "resume", "session_id": sid})
        await next_of(ws, "resumed")
        assert "h2" in hub.live[sid].highlights_seen and hub.live[sid].ai_out
        seen: list = []
        await ws.send_json({"type": HIGHLIGHT, "id": "h2", "at": AT.isoformat()})   # sent again, still off
        await barrier(ws, seen)
        assert not [m for m in seen if m["type"] == "card"]
        await ws.send_json({"type": "ai_in"})
        card = await next_of(ws, "card", seen, kind="mark")
        await ws.send_json({"type": HIGHLIGHT, "id": "h2", "at": AT.isoformat()})   # and once more, back on
        await barrier(ws, seen)
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")
        got.append((card, seen))

    got: list = []
    monkeypatch.setattr(server, "GRACE", 0.3)
    serve(tmp_path, monkeypatch, factory, scenario)
    ((card, seen),) = got
    assert card["highlight"] == "h2" and card["text"].endswith(" not kept: you were off the record.")
    assert {m["id"] for m in seen if m["type"] == "card" and m.get("highlight") == "h2"} == {card["id"]}
    assert rows_of(tmp_path, "marks.jsonl") == []


def test_a_revived_session_counts_the_press_looks_of_the_last_hour_toward_the_ceiling():
    """(the verifier of 162abeca) A restart forgets no press look: its requests.jsonl rows (trigger `highlight`) of
    the last hour count toward the ceiling, as a look's do."""
    st = fdeep.State(fdeep.Settings())
    at = dt.datetime.now().astimezone() - dt.timedelta(minutes=10)
    st.seed([{"trigger": HIGHLIGHT, "usd": 0.5, "at": at.isoformat()},
             {"trigger": "deep", "usd": 0.25, "at": at.isoformat()}], time.time(), time.monotonic())
    assert round(st.spent_hour(time.monotonic()), 6) == 0.75


def test_a_revived_session_knows_the_presses_it_kept(tmp_path, monkeypatch):
    """A press sent again after a restart is not kept twice: the revived session reads the ids from marks.jsonl and
    its cards, and answers the press with its `mark` card."""
    monkeypatch.setattr(fhighlight, "WAIT_S", 0.2)

    def factory(info):
        return fl.SessionListener(deep_engine()[0])

    async def scenario(hub, client):
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        sid = (await next_of(ws, "started"))["session_id"]
        await ws.send_json({"type": HIGHLIGHT, "id": "h1"})
        first = await next_of(ws, "card", None, kind="mark")
        await ws.send_json({"type": "rendered", "id": first["id"]})      # drawn: no resume sends it again by itself
        for _ in range(50):
            if any(True for _ in (tmp_path / "personal" / "sessions").glob("*/*/marks.jsonl")):
                break
            await asyncio.sleep(0.05)
        await ws.close()
        for _ in range(200):
            await asyncio.sleep(0.05)
            if sid not in hub.live:
                break
        ws = await client.ws_connect("/ws")
        await ws.send_json({"type": "resume", "session_id": sid})
        await next_of(ws, "resumed")
        assert hub.live[sid].highlights_seen == {"h1"}
        seen: list = []
        await ws.send_json({"type": HIGHLIGHT, "id": "h1"})
        await barrier(ws, seen)
        assert {m["id"] for m in seen if m["type"] == "card" and m.get("highlight") == "h1"} == {first["id"]}
        await ws.send_json({"type": "stop"})
        await next_of(ws, "stopped")

    monkeypatch.setattr(server, "GRACE", 0.3)
    serve(tmp_path, monkeypatch, factory, scenario)
    assert len(rows(tmp_path, "marks.jsonl")) == 1
