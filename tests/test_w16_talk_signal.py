"""(w16) Talk signals: which talks get a card and when, the card's words and `signal`, and *(w18)* talk mode that only
his END (or his START of another talk) ends, with one "Still in" card at the old moment."""
from __future__ import annotations

import datetime as dt

from familiar import programme as fp
from familiar import talk_signal as ts

ZONE = fp.ZONE


def at(hour: int, minute: int = 0) -> dt.datetime:
    return dt.datetime(2026, 12, 3, hour, minute, tzinfo=ZONE)


def session(id: str, start: dt.datetime, minutes: int | None = 30, kind: str = "talk",
            speakers: tuple[str, ...] = ("Saskia Taviani",), title: str = "Mycelial Networks") -> fp.Session:
    end = start + dt.timedelta(minutes=minutes) if minutes is not None else None
    return fp.Session(id=id, starts_at=start, ends_at=end, title=title, stage="Stage 1", kind=kind,
                      speakers=tuple(fp.Speaker(name=n, slug=n.lower().replace(" ", "-")) for n in speakers))


def test_a_talk_is_due_from_its_start_until_its_end_and_once() -> None:
    talk = session("7", at(18, 30))
    assert ts.due([talk], at(18, 29), set()) == []                     # not before it starts
    assert ts.due([talk], at(18, 30), set()) == [talk]                 # at its start
    assert ts.due([talk], at(18, 55), set()) == [talk]                 # late (a reconnect): still while it is on
    assert ts.due([talk], at(19, 0), set()) == []                      # over
    assert ts.due([talk], at(18, 30), {"7"}) == []                     # one card a talk


def test_check_ins_breaks_socials_and_empty_slots_never_get_a_card_and_a_meal_only_with_a_speaker() -> None:
    dinner = session("d", at(18, 30), kind="meal", speakers=())
    coffee = session("b", at(18, 30), kind="break", speakers=())
    desk = session("c", at(18, 30), kind="checkin", speakers=())
    held = session("h", at(18, 30), kind="tba", speakers=())
    toast = session("t", at(18, 30), kind="meal", speakers=("Bram Oyelaran",))
    social = session("s", at(18, 30), kind="social", speakers=())
    hosted = session("x", at(18, 30), kind="social", speakers=("Wren Ito",))
    mixer = session("m", at(18, 30), kind="break", speakers=("Wren Ito",))
    plenary = session("o", at(18, 30), kind="plenary", speakers=())
    panel = session("p", at(18, 30), kind="panel", speakers=())
    desk_talk = session("k", at(18, 30), kind="checkin", speakers=("Wren Ito",))
    every = [dinner, coffee, desk, held, toast, social, hosted, mixer, desk_talk, plenary, panel]
    # a named speaker does not make a check-in, a break or a social a talk (a Social got a card, Dec 4); a meal
    # with one named is a talk (a dinner talk), a meal with nobody named is not
    assert [s.id for s in ts.due(every, at(18, 31), set())] == ["t", "o", "p"]


def test_the_cards_words_and_signal() -> None:
    talk = session("7", at(18, 30), speakers=("Saskia Taviani", "Bram Oyelaran"))
    assert ts.text(talk) == "Scheduled now · 6:30 PM · Stage 1 · Mycelial Networks · Saskia Taviani, Bram Oyelaran"
    assert ts.text(session("8", at(9, 5), speakers=())) == "Scheduled now · 9:05 AM · Stage 1 · Mycelial Networks"
    # a session with no title is named by its speakers, once
    assert ts.text(session("9", at(9, 5), title="")) == "Scheduled now · 9:05 AM · Stage 1 · Saskia Taviani"
    assert ts.is_card(ts.text(talk)) and not ts.is_card("Talk mode is on.")
    # a card an earlier session kept under the old words is still a talk's card
    assert ts.is_card("Talk starting · 6:30 PM · Stage 1 · Mycelial Networks · Saskia Taviani")
    assert ts.signal(talk) == {"talk": "7", "title": "Mycelial Networks", "ends_at": at(19, 0).isoformat()}
    # A talk with no end runs the programme's usual length.
    assert ts.signal(session("9", at(18, 30), minutes=None))["ends_at"] == (at(18, 30) + fp.DEFAULT_LEN).isoformat()


def test_a_revived_session_knows_the_talks_it_carded() -> None:
    talk = session("7", at(18, 30))
    cards = [{"id": "c1", "kind": "notice", "signal": ts.signal(talk)}, {"id": "c2", "kind": "fact"},
             {"id": "c3", "kind": "notice", "signal": "7"}, {"id": "c4", "signal": {"talk": 7}},
             {"id": "c5", "signal": {"talk": "8", "ends_at": "soon"}}]
    assert ts.carded(cards) == {"7": at(19, 0), "8": None}
    assert ts.due([talk], at(18, 40), ts.carded(cards)) == []


def test_a_carded_talks_end_is_the_programmes() -> None:
    moved = session("7", at(18, 30), minutes=40)
    assert ts.ends([moved, session("8", at(19, 0))], {"7": at(19, 0)}) == {"7": at(19, 10)}   # moved since its card


def test_a_talk_is_over_five_minutes_after_its_end() -> None:
    assert not ts.over(at(19, 0), at(19, 4))
    assert ts.over(at(19, 0), at(19, 5))


def test_the_still_in_cards_words_and_what_a_revived_session_reads_of_them() -> None:
    """(w18) The card at the old moment names the talk as a card would (its title, else its speakers, else its
    label); it is a talk's card, never the agent's; and a session's cards say which talks it already asked about."""
    talk = session("7", at(18, 30))
    assert ts.still_text(ts.name(talk)) == "Still in Mycelial Networks? Tap END when it's over."
    assert ts.name(session("8", at(18, 30), title="")) == "Saskia Taviani"
    assert ts.still_text("") == "Still in this talk? Tap END when it's over."
    assert ts.is_card(ts.still_text("Slow Rivers")) and ts.is_still(ts.still_text("Slow Rivers"))
    assert not ts.is_still(ts.text(talk)) and not ts.is_card("Still in the room, are we?")
    cards = [{"id": "c1", "kind": "notice", "text": ts.text(talk), "signal": ts.signal(talk)},
             {"id": "c2", "kind": "notice", "text": ts.still_text("Mycelial Networks"), "signal": ts.signal(talk)},
             {"id": "c3", "kind": "notice", "text": ts.still_text("Gone"), "signal": "8"}]
    assert ts.stilled(cards) == {"7"}
    assert ts.carded(cards) == {"7": at(19, 0)}             # a "Still in" card is no second card of its talk


def test_a_live_session_cards_a_talk_once_and_the_clock_never_ends_a_talk_he_started(tmp_path, monkeypatch) -> None:
    """(w18) The server's own path, on a real session: the card at the talk's start (not before, once), his START
    (talk mode while the carded talk is on) kept with its end, and the clock never ending it (Atin, Dec 3: a talk ran
    18 minutes over its slot and the clock switched talk mode off mid-talk). 5 minutes after its end one card asks
    "Still in" with the talk's `signal` (the phone draws END under it), once; his END is what ends it. A START that
    names no talk (the Menu's NEVER, or a talk not in the programme) is taken and held the same way."""
    import dataclasses

    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    talk = session("7", at(18, 30), speakers=("Saskia Taviani",))
    programme = dataclasses.replace(fp.Programme(), sessions=(talk,))
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: programme)
    clock = {"now": at(18, 35)}
    monkeypatch.setattr(server.fclock, "now", lambda: clock["now"])
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)             # the test looks itself
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        await live.talk_signal_look(at(18, 29))             # before it starts: nothing
        assert not live.talk_carded
        await live.talk_signal_look(at(18, 31))
        got["card"] = await next_of(phone, "card", None, kind="notice")
        await live.talk_signal_look(at(18, 32))             # once a talk
        await live.set_mode("talk", "7")                    # his START on its card (the phone's `mode` with `talk`)
        got["until"] = live.talk_until
        await live.talk_signal_look(at(19, 4))
        got["at 7:04"] = live.mode
        await live.talk_signal_look(at(19, 5))              # 5 minutes past its end: talk mode holds, one card asks
        got["at 7:05"] = (live.mode, live.talk_said, live.talk_until)
        got["still"] = await next_of(phone, "card", None, kind="notice")
        for when in (at(19, 6), at(19, 18), at(22, 0)):     # the talk runs 18 minutes over, and on: nothing more
            await live.talk_signal_look(when)
        got["ran over"] = (live.mode, live.talk_said)
        await live.set_mode("casual", "7")                  # his END, on either card: casual
        got["end"] = (live.mode, live.talk_said)
        # A START that names no talk (the Menu's Spoken lines NEVER, or a talk not in the programme, as the talk after
        # the scheduled one was): taken, and held whatever the clock reads, until his END (Merge's verifier on
        # 31639640: NEVER holds as on main, whatever is on on any stage).
        await live.set_mode("talk")                         # the clock still reads 6:35, in the talk
        got["by hand"] = (live.mode, live.talk_until, live.talk_said)
        for when in (at(19, 5), at(19, 35), at(22, 0)):
            await live.talk_signal_look(when)
        got["never"] = live.mode
        await live.set_mode("casual")
        got["never ended"] = live.mode
        got["carded"] = [c["id"] for c in live.session.rows(server.CARDS) if c.get("signal")]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    card = got["card"]
    assert card["text"] == "Scheduled now · 6:30 PM · Stage 1 · Mycelial Networks · Saskia Taviani"
    assert card["signal"] == {"talk": "7", "title": "Mycelial Networks", "ends_at": at(19, 0).isoformat()}
    assert got["until"] == at(19, 0)
    assert got["at 7:04"] == "talk"
    assert got["at 7:05"] == ("talk", "7", at(19, 0))       # the clock never ends it
    assert got["still"]["text"] == "Still in Mycelial Networks? Tap END when it's over."
    assert got["still"]["signal"] == card["signal"]          # the phone draws END under it
    assert got["ran over"] == ("talk", "7")
    assert got["end"] == ("casual", None)
    assert got["by hand"] == ("talk", None, None)
    assert got["never"] == "talk" and got["never ended"] == "casual"
    assert got["carded"] == [card["id"], got["still"]["id"]]   # one card for the talk and one "Still in", on file


def test_a_leave_that_lands_while_the_card_waits_its_turn_keeps_it_for_his_return(tmp_path, monkeypatch) -> None:
    """Astra on a1c1574b, item 1. The look finds him on the record and then waits its turn to publish (another
    message is going out). His LEAVE lands in that wait: nothing of the talk's card is written or sent off the record,
    the talk is not counted as carded, and the card comes at the first look after he is back."""
    import asyncio
    import dataclasses

    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    talk = session("7", at(18, 30), speakers=("Saskia Taviani",))
    programme = dataclasses.replace(fp.Programme(), sessions=(talk,))
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: programme)
    monkeypatch.setattr(server.fclock, "now", lambda: at(18, 31))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        sent: list[dict] = []
        send = live.fan_out

        async def fan_out(msg: dict) -> bool:
            sent.append(msg)
            return await send(msg)

        monkeypatch.setattr(live, "fan_out", fan_out)
        await live.lock.acquire()                           # another message is on its way out
        look = asyncio.create_task(live.talk_signal_look(at(18, 31)))
        for _ in range(300):                                # until the look has read the programme and waits its turn
            if getattr(live.lock, "_waiters", None):
                break
            await asyncio.sleep(0.01)
        out = asyncio.create_task(live.go_out())            # his LEAVE, taken while the card waits
        await asyncio.sleep(0)
        got["out at once"] = live.ai_out
        live.lock.release()
        await asyncio.gather(look, out)
        got["while out"] = ([m for m in sent if m.get("signal")],
                            [c for c in live.session.rows(server.CARDS) if c.get("signal")], dict(live.talk_cards()))
        await live.talk_signal_look(at(18, 32))             # still out: it waits
        got["still out"] = [c for c in live.session.rows(server.CARDS) if c.get("signal")]
        await live.come_in()
        await live.talk_signal_look(at(18, 33))
        got["card"] = await next_of(phone, "card", None, kind="notice")
        got["carded"] = [c["id"] for c in live.session.rows(server.CARDS) if c.get("signal")]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["out at once"] is True
    assert got["while out"] == ([], [], {})                 # not sent, not written, not counted as carded
    assert got["still out"] == []
    assert got["card"]["signal"]["talk"] == "7" and got["carded"] == [got["card"]["id"]]


def test_an_end_that_lands_while_the_still_in_card_waits_its_turn_stops_it(tmp_path, monkeypatch) -> None:
    """(w18) The Merge Captain on 63f9cf40, item 3. The look finds his START in force 5 minutes past its talk's end and
    waits its turn to publish the "Still in" card (another message is going out). His END lands in that wait: the
    card is neither written nor sent after it, as a LEAVE in the same wait stops a talk's card."""
    import asyncio
    import dataclasses

    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    talk = session("7", at(18, 30), speakers=("Saskia Taviani",))
    programme = dataclasses.replace(fp.Programme(), sessions=(talk,))
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: programme)
    monkeypatch.setattr(server.fclock, "now", lambda: at(18, 35))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        await live.talk_signal_look(at(18, 31))
        await next_of(phone, "card", None, kind="notice")   # the talk's card
        await live.set_mode("talk", "7")                    # his START
        sent: list[dict] = []
        send = live.fan_out

        async def fan_out(msg: dict) -> bool:
            sent.append(msg)
            return await send(msg)

        monkeypatch.setattr(live, "fan_out", fan_out)
        await live.lock.acquire()                           # another message is on its way out
        look = asyncio.create_task(live.talk_signal_look(at(19, 5)))
        for _ in range(300):                                # until the look waits its turn with its "Still in" card
            if getattr(live.lock, "_waiters", None):
                break
            await asyncio.sleep(0.01)
        end = asyncio.create_task(live.set_mode("casual", "7"))   # his END, taken while the card waits
        for _ in range(300):
            if live.mode == "casual":
                break
            await asyncio.sleep(0.01)
        got["ended at once"] = (live.mode, live.talk_said)
        live.lock.release()
        await asyncio.gather(look, end)
        got["after"] = ([m for m in sent if ts.is_still(str(m.get("text") or ""))],
                        [c for c in live.session.rows(server.CARDS) if ts.is_still(str(c.get("text") or ""))])
        await live.talk_signal_look(at(19, 6))              # and none later: his START is over
        got["later"] = [c for c in live.session.rows(server.CARDS) if ts.is_still(str(c.get("text") or ""))]
        got["mode"] = (live.mode, live.talk_said)
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["ended at once"] == ("casual", None)
    assert got["after"] == ([], [])                         # not sent, not written
    assert got["later"] == []
    assert got["mode"] == ("casual", None)


def stills_of(live) -> list[dict]:
    """The "Still in" cards a session has on file."""
    from familiar import server

    return [c for c in live.session.rows(server.CARDS) if ts.is_still(str(c.get("text") or ""))]


def test_the_still_in_card_waits_through_a_leave_and_comes_once_when_he_is_back(tmp_path, monkeypatch) -> None:
    """(w18) The verifier of 63f9cf40, probe 1. His START is in force when he LEAVEs on a no-AIs request; the talk
    ends while he is out and runs on. No "Still in" card is written or sent off the record, however many looks pass,
    and his START holds. Back on the record, the card comes once, and only once."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines

    shown = two_stages(monkeypatch, tmp_path)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        sent: list[dict] = []
        send = live.fan_out

        async def fan_out(msg: dict) -> bool:
            sent.append(msg)
            return await send(msg)

        monkeypatch.setattr(live, "fan_out", fan_out)

        def stills_sent() -> list[dict]:
            return [m for m in sent if ts.is_still(str(m.get("text") or ""))]

        await live.talk_signal_look(at(18, 31))
        shown["now"] = at(18, 35)
        await live.set_mode("talk", "7")                    # his START
        shown["now"] = at(18, 50)
        await live.go_out(reason="no_ais", by="phone", heard="no AIs please")   # his LEAVE
        got["reason"] = live.out_reason
        for when in (at(19, 5), at(19, 10), at(19, 30)):    # past its end and on, while he is out
            shown["now"] = when
            await live.talk_signal_look(when)
        got["while out"] = (live.mode, live.talk_said, stills_of(live), stills_sent())
        await live.come_in()
        shown["now"] = at(19, 31)
        await live.talk_signal_look(at(19, 31))
        await live.talk_signal_look(at(19, 32))
        got["back"] = (live.mode, live.talk_said, len(stills_of(live)), len(stills_sent()))
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["reason"] == "no_ais"
    assert got["while out"] == ("talk", "7", [], [])        # nothing written or sent off the record; the START holds
    assert got["back"] == ("talk", "7", 1, 1)               # once he is back, once


def test_a_late_start_during_a_leave_writes_and_cards_nothing_until_he_is_back(tmp_path, monkeypatch) -> None:
    """(w18) The verifier of 63f9cf40, probe 2. Off the record on a no-AIs request, a START tapped at 6:40 reaches
    the server at 7:10, its talk over (the phone was away). It is taken (talk mode, its talk in force), and while he is
    out no "Still in" card is written or sent and nothing reaches his attended record. Back on the record, the card
    comes once, and his record still holds nothing of the tap made off the record."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines

    shown = two_stages(monkeypatch, tmp_path)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        await live.talk_signal_look(at(18, 31))
        shown["now"] = at(18, 32)
        await live.go_out(reason="no_ais", by="phone", heard="no AIs please")   # his LEAVE
        shown["now"] = at(19, 10)
        tap = stamp(30)                                     # tapped at 6:40, the phone away until 7:10
        await phone.send_json({"type": "mode", "mode": "talk", "talk": "7", "at": tap})
        status = await next_of(phone, "status", None, mode_at=tap)
        got["late out"] = (status["mode"], status["talk"], visits_of("7"))
        await live.talk_signal_look(at(19, 10))
        await live.talk_tick(at(19, 10))
        got["stills out"] = (stills_of(live), visits_of("7"))
        await phone.send_json({"type": "ai_in"})
        await next_of(phone, "status", None, ai_out=False)
        shown["now"] = at(19, 11)
        await live.talk_signal_look(at(19, 11))
        await live.talk_tick(at(19, 11))
        got["back"] = (live.mode, live.talk_said, len(stills_of(live)), visits_of("7"))
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["late out"] == ("talk", "7", [])
    assert got["stills out"] == ([], [])
    assert got["back"] == ("talk", "7", 1, [])              # nothing of a tap off the record in his records


def items() -> list[dict]:
    """Two talks at once on two stages, as my day lists the programme's items."""
    def one(id: str, stage: str, slug: str, name: str, title: str) -> dict:
        return {"id": id, "starts_at": at(18, 30), "ends_at": at(19, 0), "stage": stage, "slugs": [slug],
                "names": [name], "kind": "talk", "title": title}
    return [one("7", "Stage 1", "saskia-taviani", "Saskia Taviani", "Mycelial Networks"),
            one("8", "Stage 2", "bram-oyelaran", "Bram Oyelaran", "Slow Rivers")]


class PickedSeven:
    """My day's seam for the talks: the programme's items on at a time, and his pick, the talk on Stage 1."""

    def current(self, when: dt.datetime) -> dict | None:
        return next((i for i in items() if i["id"] == "7" and i["starts_at"] <= when < i["ends_at"]), None)

    def on_at(self, when: dt.datetime) -> list[dict]:
        return [i for i in items() if i["starts_at"] <= when < i["ends_at"]]


class Programmed:
    """My day's seam over items the test may change (a talk cut short): those on at a time, and no pick."""

    def __init__(self, items: list[dict]) -> None:
        self.items = items

    def current(self, when: dt.datetime) -> dict | None:
        return None

    def on_at(self, when: dt.datetime) -> list[dict]:
        return [i for i in self.items if i["starts_at"] <= when < i["ends_at"]]


def attending(started: dt.datetime, myday=None, **given):
    """One session's talks and attended records over `PickedSeven` (or `myday`), its lines those the talks heard."""
    from familiar import attended as fa
    from familiar import talks as ft

    talks = ft.SessionTalks(None, ft.Day(None, myday=myday or PickedSeven()), None)

    def lines(a: float, b: float) -> list[dict]:
        return [{"start": fa._iso(t - s), "end": fa._iso(t), "who": "unknown", "text": text, "session": "s1",
                 "id": f"t{t:.3f}"} for t, s, text in talks.heard_lines if fa.in_visit(t, a, b)]
    return talks, fa.Attendance("s1", talks, lines, started_at=started.timestamp(), **given)


def test_his_start_is_his_arrival_in_that_talk_and_his_end_closes_it(tmp_path, monkeypatch) -> None:
    """His START wins over his pick and over what is heard: the visit in the talk he was found in ends at his tap,
    one in the talk he named begins there with no line heard, quiet does not end it, his END does (and that talk is
    not found again), a second START is a second visit that ends with the talk, and a revived session takes a START
    still in force up again."""
    from familiar import attended as fa

    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    for name in ("FAMILIAR_ATTENDED", "FAMILIAR_TALK_EVERY", "FAMILIAR_CLOCK"):
        monkeypatch.delenv(name, raising=False)
    talks, att = attending(at(18, 20))

    def iso(when: dt.datetime) -> str:
        return fa._iso(when.timestamp())

    def tick(when: dt.datetime) -> list:
        return att.tick(when, talks.find(when), False)

    def named(id: str, when: dt.datetime):
        return next(t for t in talks.day.on(when) if t.ref == id)

    talks.heard(at(18, 31), 0.0, 5.0, "good evening everyone", [])
    assert tick(at(18, 31)) == [] and att.current is not None and att.current[0].ref == "7"   # by his pick
    # START on the other talk's card: the visit in his pick ends at the tap, one in the talk named begins there
    talks.signal(named("8", at(18, 32)), at(18, 32).timestamp())
    closed = tick(at(18, 32))
    assert [(r["talk"]["schedule_id"], v["left"], v["left_at"]) for r, v in closed] == [
        ("7", "switched", iso(at(18, 32)))]
    assert talks.find(at(18, 32)) == (named("8", at(18, 32)), "signal")
    visit = att.current[1]
    assert (att.current[0].ref, visit["source"], visit["arrived_at"], visit["signalled_at"], visit["left_at"]) == (
        "8", "signal", iso(at(18, 32)), iso(at(18, 32)), None)
    # 13 minutes with nothing heard, then his pick's speaker named three times: he said where he is
    assert tick(at(18, 45)) == []
    for second in (1, 2, 3):
        talks.heard(at(18, 45) + dt.timedelta(seconds=second), 0.0, 1.0, "thank you Saskia Taviani", ["saskia-taviani"])
    assert tick(at(18, 46)) == [] and att.current[0].ref == "8"
    # END: the visit ends at his tap, and that talk is not found again though it runs until 7
    talks.signal(None, at(18, 50).timestamp())
    att.leave(at(18, 50).timestamp())
    closed = tick(at(18, 50))
    assert [(r["talk"]["schedule_id"], v["left"], v["left_at"]) for r, v in closed if v["left"] == "signal"] == [
        ("8", "signal", iso(at(18, 50)))]
    assert fa.card_text(*closed[0]).startswith("Left Bram Oyelaran's talk at 6:50 PM · there from 6:32 PM")
    talks.heard(at(18, 51), 0.0, 5.0, "Bram Oyelaran, a question", ["bram-oyelaran"])
    found = talks.find(at(18, 51))
    assert found is None or found[0].ref != "8"
    # START on it again: a second visit, which ends with the talk
    talks.signal(named("8", at(18, 53)), at(18, 53).timestamp())
    tick(at(18, 53))
    assert att.current is not None and att.current[0].ref == "8"
    # a revived session takes his START up again from the record
    talks2, att2 = attending(at(18, 20))
    assert talks2.signalled is not None and talks2.signalled[0].ref == "8" and att2.current[0].ref == "8"
    assert talks2.find(at(18, 54))[1] == "signal"
    att2.tick(at(19, 0), talks2.find(at(19, 0)), False)
    record = next(r for r in fa.records() if r["talk"]["schedule_id"] == "8")
    assert [(v["source"], v["left"], v["arrived_at"][11:16], v["left_at"][11:16]) for v in record["visits"]] == [
        ("signal", "signal", "18:32", "18:50"), ("signal", "ended", "18:53", "19:00")]
    assert talks2.signalled is None and record["finished"] is True


def test_a_start_off_the_record_moves_nothing_in_his_records_until_he_is_back(tmp_path, monkeypatch) -> None:
    """Astra on 5733b04e, item 1, in the records themselves: found in one talk, he goes off the record and taps START
    on another talk's card. Nothing is written while he is out (the visit he is in is not ended, none is opened);
    when he is back the first visit ends and the other begins at his last moment off the record, and no time in
    either is a moment he was out."""
    from familiar import attended as fa

    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    for name in ("FAMILIAR_ATTENDED", "FAMILIAR_TALK_EVERY", "FAMILIAR_CLOCK"):
        monkeypatch.delenv(name, raising=False)
    talks, att = attending(at(18, 20))

    def iso(when: dt.datetime) -> str:
        return fa._iso(when.timestamp())

    talks.heard(at(18, 31), 0.0, 5.0, "good evening everyone", [])
    att.tick(at(18, 31), talks.find(at(18, 31)), False)
    assert att.current is not None and att.current[0].ref == "7"                # by his pick
    att.tick(at(18, 33), talks.find(at(18, 33)), True)                           # off the record
    eight = next(t for t in talks.day.on(at(18, 34)) if t.ref == "8")
    talks.signal(eight, at(18, 34).timestamp())                                  # START on the other card, while out
    before = [(r["id"], r["visits"]) for r in fa.records()]
    for minute in (34, 35, 36):
        assert att.tick(at(18, minute), talks.find(at(18, minute)), True) == []
    assert att.current[0].ref == "7" and [(r["id"], r["visits"]) for r in fa.records()] == before
    closed = att.tick(at(18, 37), talks.find(at(18, 37)), False)                 # back on the record
    assert [(r["talk"]["schedule_id"], v["left"], v["left_at"]) for r, v in closed] == [
        ("7", "switched", iso(at(18, 36)))]
    visit = att.current[1]
    assert (att.current[0].ref, visit["source"], visit["arrived_at"], visit["signalled_at"]) == (
        "8", "signal", iso(at(18, 36)), iso(at(18, 36)))


def records_alone(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    for name in ("FAMILIAR_ATTENDED", "FAMILIAR_TALK_EVERY", "FAMILIAR_CLOCK"):
        monkeypatch.delenv(name, raising=False)


def test_what_is_heard_of_the_talk_he_left_never_moves_his_start(tmp_path, monkeypatch) -> None:
    """Astra on a1c1574b, item 6. Found in one talk, he taps START on another's card at 6:35; the tap reaches the
    server at 6:40, and the first talk's speaker was named at 6:39. His word is when he left: the first visit ends at
    his tap and the other begins there, not at that naming, and the line heard since is not the first talk's."""
    from familiar import attended as fa

    records_alone(monkeypatch, tmp_path)
    talks, att = attending(at(18, 20))
    talks.heard(at(18, 31), 0.0, 5.0, "good evening everyone", [])
    att.tick(at(18, 31), talks.find(at(18, 31)), False)
    assert att.current is not None and att.current[0].ref == "7"                # by his pick
    talks.heard(at(18, 39), 0.0, 5.0, "thank you Saskia Taviani", ["saskia-taviani"])
    att.tick(at(18, 39), talks.find(at(18, 39)), False)
    eight = next(t for t in talks.day.on(at(18, 40)) if t.ref == "8")
    talks.signal(eight, at(18, 35).timestamp())                                  # tapped 6:35, taken 6:40
    closed = att.tick(at(18, 40), talks.find(at(18, 40)), False)
    tap = fa._iso(at(18, 35).timestamp())
    assert [(r["talk"]["schedule_id"], v["left"], v["left_at"]) for r, v in closed] == [("7", "switched", tap)]
    assert [x["text"] for x in closed[0][0]["lines"]] == ["good evening everyone"]
    visit = att.current[1]
    assert (att.current[0].ref, visit["arrived_at"], visit["signalled_at"]) == ("8", tap, tap)


def test_a_talk_the_programme_cuts_short_ends_his_start_at_its_new_end(tmp_path, monkeypatch) -> None:
    """Astra on a1c1574b, item 7. He started a talk that runs to 7; the programme then cuts it to 6:45, read at 6:50
    when that end has passed. His START is over with it: the visit ends at the new end, which his record says."""
    from familiar import attended as fa

    records_alone(monkeypatch, tmp_path)
    day = Programmed(items())
    talks, att = attending(at(18, 20), day)
    eight = next(t for t in talks.day.on(at(18, 32)) if t.ref == "8")
    talks.signal(eight, at(18, 32).timestamp())
    att.tick(at(18, 32), talks.find(at(18, 32)), False)
    assert att.current is not None and att.current[0].ref == "8"
    day.items = [dict(i, ends_at=at(18, 45)) if i["id"] == "8" else i for i in day.items]
    closed = att.tick(at(18, 50), talks.find(at(18, 50)), False)
    assert [(r["talk"]["schedule_id"], v["left"], v["left_at"]) for r, v in closed] == [
        ("8", "ended", fa._iso(at(18, 45).timestamp()))]
    assert talks.signalled is None and (att.current is None or att.current[0].ref != "8")
    record = next(r for r in fa.records() if r["talk"]["schedule_id"] == "8")
    assert record["talk"]["ends_at"] == at(18, 45).isoformat()
    # one gone from the programme altogether stays his until the end it had
    talks, att = attending(at(18, 20), day)
    seven = next(t for t in talks.day.on(at(18, 51)) if t.ref == "7")
    talks.signal(seven, at(18, 51).timestamp())
    att.tick(at(18, 51), talks.find(at(18, 51)), False)
    day.items = [i for i in day.items if i["id"] != "7"]
    assert att.tick(at(18, 55), talks.find(at(18, 55)), False) == [] and att.current[0].ref == "7"


def test_a_session_revived_off_the_record_opens_nothing_before_the_revival(tmp_path, monkeypatch) -> None:
    """Astra on a1c1574b, item 2. He tapped START at 6:34 while off the record (since 6:30); the server restarts and
    the session is revived at 6:40, still off; he is back before any tick has seen him out. The visit begins at the
    revival, the last moment he is known to have been out, never at his tap inside the pause."""
    from familiar import attended as fa

    records_alone(monkeypatch, tmp_path)
    monkeypatch.setattr(fa.clock, "now", lambda: at(18, 40))                     # the revival
    talks, att = attending(at(18, 20), out_since=at(18, 30).timestamp())
    eight = next(t for t in talks.day.on(at(18, 40)) if t.ref == "8")
    talks.signal(eight, at(18, 34).timestamp())                                  # taken up again from its event
    att.tick(at(18, 42), talks.find(at(18, 42)), False)                          # back on the record
    back = fa._iso(at(18, 40).timestamp())
    visit = att.current[1]
    assert (att.current[0].ref, visit["arrived_at"], visit["signalled_at"]) == ("8", back, back)


def test_a_late_start_is_written_beside_a_later_visit_it_does_not_overlap(tmp_path, monkeypatch) -> None:
    """Astra on a1c1574b, item 5. He tapped START at 6:40 in a talk that ran to 7 with the phone away; by the time
    the tap is taken he is in the 7 o'clock talk. His 6:40 visit is written all the same, from his tap to that talk's
    end, and the visit he is in is untouched. One that would overlap the visit he is in is not written."""
    records_alone(monkeypatch, tmp_path)
    seven, eight = items()
    nine = dict(eight, id="9", stage="Stage 1", starts_at=at(19, 0), ends_at=at(19, 30))
    long = dict(seven, id="10", stage="Stage 2", ends_at=at(19, 10))             # beside it, and runs past 7
    talks, att = attending(at(18, 20), Programmed([seven, long, nine]))
    for second in (1, 2, 3):
        talks.heard(at(19, 2) + dt.timedelta(seconds=second), 0.0, 1.0, "welcome Bram Oyelaran", ["bram-oyelaran"])
    talks.heard(at(19, 3), 0.0, 5.0, "thank you all for coming", [])
    for minute in (3, 4):
        att.tick(at(19, minute), talks.find(at(19, minute)), False)
    assert att.current is not None and att.current[0].ref == "9"
    before = dict(att.current[1])
    earlier = {t.ref: t for t in talks.day.on(at(18, 40))}
    att.late(earlier["7"], at(18, 40).timestamp(), False)
    assert visits_of("7") == [("signal", "ended", "18:40", "19:00")]
    assert att.current is not None and att.current[0].ref == "9" and att.current[1] == before
    assert att.out_since is None and att.left_at == at(19, 0).timestamp()
    # the talk on Stage 2 ran to 7:10, into the visit he is in: his records hold that time already
    assert att.late(earlier["10"], at(18, 50).timestamp(), False) == [] and visits_of("10") == []


def test_a_start_that_names_a_talk_reaches_its_record_through_the_mode_message(tmp_path, monkeypatch) -> None:
    """The server's own path: two talks carded at once; `mode` talk with `talk` is his START for that one (the event
    says which and until when, his attended record of it opens at once); the same tap sent again changes nothing;
    `mode` casual with `talk` is his END."""
    import dataclasses

    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import attended as fa
    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv("FAMILIAR_ATTENDED", "quiet")
    monkeypatch.delenv("FAMILIAR_TALK_EVERY", raising=False)
    seven, eight = session("7", at(18, 30)), session("8", at(18, 30), speakers=("Bram Oyelaran",), title="Slow Rivers")
    eight = dataclasses.replace(eight, stage="Stage 2")
    programme = dataclasses.replace(fp.Programme(), sessions=(seven, eight))
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: programme)
    clock = {"now": at(18, 31)}
    monkeypatch.setattr(server.fclock, "now", lambda: clock["now"])
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)             # the test looks itself
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        await live.talk_signal_look(at(18, 31))
        got["carded"] = sorted(live.talk_cards())
        clock["now"] = at(18, 32)
        await phone.send_json({"type": "mode", "mode": "talk", "talk": "8"})
        got["status"] = [(await next_of(phone, "status", None, mode="talk"))["talk"]]
        got["start"] = (live.talk_said, live.talk_until, [r["talk"]["schedule_id"] for r in fa.records()])
        await phone.send_json({"type": "mode", "mode": "talk", "talk": "8"})     # the tap sent again: nothing
        # the Menu's NEVER chosen during the talk he started: talk mode stays, the clock no longer ends it
        await phone.send_json({"type": "mode", "mode": "talk"})
        got["status"].append((await next_of(phone, "status", None, mode="talk"))["talk"])
        got["never"] = (live.mode, live.talk_said, live.talk_until)
        clock["now"] = at(18, 40)
        # an END that names it now ends his visit, and nothing else: its START is no longer in force, NEVER is
        tap = stamp()
        await phone.send_json({"type": "mode", "mode": "casual", "talk": "8", "at": tap})
        got["end"] = ((await next_of(phone, "status", None, mode_at=tap))["mode"], live.talk_said, live.talk_until)
        await phone.send_json({"type": "mode", "mode": "casual"})                # the Menu
        got["status"].append((await next_of(phone, "status", None, mode="casual"))["talk"])
        got["events"] = [{k: e.get(k) for k in ("mode", "talk", "until")} for e in live.session.rows(server.EVENTS)
                         if e.get("kind") == "mode"]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["carded"] == ["7", "8"]
    assert got["start"] == ("8", at(19, 0), ["8"])
    assert got["status"] == ["8", None, None]               # `status` says which talk's START is in force
    assert got["never"] == ("talk", None, None)
    assert got["end"] == ("talk", None, None)
    assert got["events"] == [{"mode": "talk", "talk": "8", "until": at(19, 0).isoformat()},
                             {"mode": "talk", "talk": None, "until": None},
                             {"mode": "casual", "talk": None, "until": None}]
    visits = next(r for r in fa.records() if r["talk"]["schedule_id"] == "8")["visits"]
    assert [(v["source"], v["left"], v["arrived_at"][11:16], v["left_at"][11:16]) for v in visits] == [
        ("signal", "signal", "18:32", "18:40")]


def stamp(minutes: float = 0.0) -> str:
    """A tap's own time as the phone sends it (`at`): the wall's now, less `minutes` for a tap kept offline. Two
    seconds on, so the server's clock reads the same minute (a time ahead of now is taken as now)."""
    when = dt.datetime.now().astimezone() - dt.timedelta(minutes=minutes, seconds=-2)
    return when.isoformat(timespec="milliseconds")


def two_stages(monkeypatch, tmp_path, attended: str = "quiet") -> dict:
    """Two talks at once on two stages from 6:30 to 7, the server's clock at 6:31 and its looks the test's own."""
    import dataclasses

    from familiar import server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv("FAMILIAR_ATTENDED", attended)
    monkeypatch.delenv("FAMILIAR_TALK_EVERY", raising=False)
    eight = dataclasses.replace(session("8", at(18, 30), speakers=("Bram Oyelaran",), title="Slow Rivers"),
                                stage="Stage 2")
    shown = {"sessions": (session("7", at(18, 30)), eight), "now": at(18, 31)}
    monkeypatch.setattr(server.fprogramme, "current",
                        lambda *a, **k: dataclasses.replace(fp.Programme(), sessions=shown["sessions"]))
    monkeypatch.setattr(server.fclock, "now", lambda: shown["now"])
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    return shown


def visits_of(talk: str) -> list[tuple]:
    from familiar import attended as fa

    record = next((r for r in fa.records() if r["talk"]["schedule_id"] == talk), None)
    return [(v["source"], v["left"], v["arrived_at"][11:16], (v["left_at"] or "")[11:16])
            for v in (record or {}).get("visits") or []]


def test_his_taps_carry_their_own_time_and_nothing_is_written_off_the_record(tmp_path, monkeypatch) -> None:
    """Astra on 5733b04e, items 1 to 3. A START that lands off the record changes the mode and opens no visit: it
    begins when he is back, never in a moment off the record. Each `mode` tap carries its own time (`at`): `status`
    says the newest one taken (`mode_at`), so the phone knows its tap from a report made before it; an END sent late
    ends his visit when he tapped; a START that lands after its talk is over writes the visit from his tap to the
    talk's end, and its late END moves that end back to his tap. *(w18)* That late START is taken as any START (talk
    mode, its talk in force): the clock would not have ended it, so only his END does."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines

    shown = two_stages(monkeypatch, tmp_path)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        await live.talk_signal_look(at(18, 31))
        shown["now"] = at(18, 32)
        await phone.send_json({"type": "ai_out"})           # off the record
        await next_of(phone, "status", None, ai_out=True)
        tap = stamp()
        await phone.send_json({"type": "mode", "mode": "talk", "talk": "8", "at": tap})
        status = await next_of(phone, "status", None, mode_at=tap)
        got["out"] = (status["mode"], status["talk"], visits_of("8"))
        shown["now"] = at(18, 36)
        await live.talk_tick(at(18, 36))
        got["still out"] = visits_of("8")
        await phone.send_json({"type": "ai_in"})
        await next_of(phone, "status", None, ai_out=False)
        shown["now"] = at(18, 37)
        await live.talk_tick(at(18, 37))
        got["back"] = visits_of("8")
        shown["now"] = at(18, 50)                           # END, tapped at 6:48 and sent two minutes late
        tap = stamp(2)
        await phone.send_json({"type": "mode", "mode": "casual", "talk": "8", "at": tap})
        got["end"] = (await next_of(phone, "status", None, mode_at=tap))["mode"]
        await phone.send_json({"type": "mode", "mode": "casual", "talk": "8", "at": tap})   # that tap again: nothing
        got["again"] = (await next_of(phone, "status", None, mode_at=tap))["mode"]
        # START on the other card at 6:52 and END at 6:57, the phone away until 7:10: the talk is over by then
        shown["now"] = at(19, 10)
        tap = stamp(18)
        await phone.send_json({"type": "mode", "mode": "talk", "talk": "7", "at": tap})
        status = await next_of(phone, "status", None, mode_at=tap)
        got["late"] = (status["mode"], status["talk"], visits_of("7"))
        tap = stamp(13)
        await phone.send_json({"type": "mode", "mode": "casual", "talk": "7", "at": tap})
        got["late end"] = (await next_of(phone, "status", None, mode_at=tap))["mode"]
        got["ahead"] = server_time_ahead = stamp(-5)        # a tap dated 5 minutes ahead of now is taken as now
        await phone.send_json({"type": "mode", "mode": "talk", "at": server_time_ahead})
        got["ahead mode"] = (await next_of(phone, "status", None, mode_at=server_time_ahead))["mode"]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["out"] == ("talk", "8", [])                  # the mode and the clock, nothing in his records
    assert got["still out"] == []
    assert got["back"] == [("signal", None, "18:36", "")]   # from his last moment off the record, not his tap
    assert got["end"] == "casual" and got["again"] == "casual"
    assert visits_of("8") == [("signal", "signal", "18:36", "18:48")]
    assert got["late"] == ("talk", "7", [("signal", "ended", "18:52", "19:00")])
    assert got["late end"] == "casual"
    assert visits_of("7") == [("signal", "signal", "18:52", "18:57")]
    assert got["ahead mode"] == "talk"


def test_a_tap_taken_once_is_never_taken_again_whichever_it_is(tmp_path, monkeypatch) -> None:
    """Astra on a1c1574b, item 3. His START and his END both reached the server and their `status` reports were lost,
    so the phone sends them again, the START perhaps alone. Neither is taken twice: a START sent again after its END
    does not start the talk again, no visit is added, and `status` still says the newest tap taken."""
    from test_w5_server import barrier, next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    shown = two_stages(monkeypatch, tmp_path)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        await live.talk_signal_look(at(18, 31))
        shown["now"] = at(18, 32)
        start = stamp()
        await phone.send_json({"type": "mode", "mode": "talk", "talk": "7", "at": start})
        await next_of(phone, "status", None, mode_at=start)
        shown["now"] = at(18, 40)
        end = stamp()
        await phone.send_json({"type": "mode", "mode": "casual", "talk": "7", "at": end})
        await next_of(phone, "status", None, mode_at=end)

        def modes() -> int:
            return len([e for e in live.session.rows(server.EVENTS) if e.get("kind") == "mode"])

        got["taken"] = (start != end, modes(), visits_of("7"))
        shown["now"] = at(18, 41)
        seen: list = []
        await phone.send_json({"type": "mode", "mode": "talk", "talk": "7", "at": start})    # the START again
        await barrier(phone, seen)
        got["start again"] = (live.mode, live.talk_said, [m.get("mode_at") for m in seen if m["type"] == "status"])
        await phone.send_json({"type": "mode", "mode": "casual", "talk": "7", "at": end})    # and the END
        await barrier(phone, seen)
        await live.talk_tick(at(18, 41))
        got["end again"] = (live.mode, modes(), visits_of("7"))
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    once = [("signal", "signal", "18:32", "18:40")]
    assert got["taken"] == (True, 2, once)
    assert got["start again"][:2] == ("casual", None) and got["start again"][2][-1:] == [got["start again"][2][-1]]
    assert got["start again"][2] and all(tap == got["start again"][2][0] for tap in got["start again"][2])
    assert got["end again"] == ("casual", 2, once)


def test_never_survives_a_start_a_restart_and_a_talk_that_runs_on(tmp_path, monkeypatch) -> None:
    """The verifier of 5733b04e, item 10, and Astra's 4 to 6. In a session whose Spoken lines is NEVER (talk mode, no
    talk), his END returns him to NEVER, not to casual. A talk the programme runs on keeps his visit
    open to its new end. After a restart mid-talk the START in force is there before any message (a NEVER sent first
    clears it, and the clock no longer ends it) and his visit, closed by the stop, is taken up again by his word."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    shown = two_stages(monkeypatch, tmp_path)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="talk")     # his Spoken lines is NEVER
        live = hub.live[sid]
        await live.talk_signal_look(at(18, 31))
        shown["now"] = at(18, 32)
        tap = stamp()
        await phone.send_json({"type": "mode", "mode": "talk", "talk": "7", "at": tap})
        status = await next_of(phone, "status", None, mode_at=tap)
        got["start"] = (status["mode"], status["talk"], live.talk_never)
        shown["now"] = at(18, 40)
        tap = stamp()
        await phone.send_json({"type": "mode", "mode": "casual", "talk": "7", "at": tap})    # END
        status = await next_of(phone, "status", None, mode_at=tap)
        got["end"] = (status["mode"], status["talk"], live.talk_never)
        shown["now"] = at(18, 45)                           # START on the other card, never ended
        tap = stamp()
        await phone.send_json({"type": "mode", "mode": "talk", "talk": "8", "at": tap})
        await next_of(phone, "status", None, mode_at=tap)
        # the programme runs that talk on to 7:30: at 7:06 it is still his, in his record too
        import dataclasses
        seven, eight = shown["sessions"]
        shown["sessions"] = (seven, dataclasses.replace(eight, ends_at=at(19, 30)))
        shown["now"] = at(19, 6)
        await live.talk_signal_look(at(19, 6))
        await live.talk_tick(at(19, 6))
        got["runs on"] = (live.mode, live.talk_said, live.talk_until, visits_of("8"))
        # a deploy at 7:10: the session stops, and is revived when its phone returns
        shown["now"] = at(19, 10)
        path = live.session.path
        await live.finalize(server.SERVER_STOP)
        got["stopped"] = visits_of("8")
        stopped = server.Session.open(path)
        stopped.meta["stopped_at"] = None
        stopped.write_meta()
        shown["now"] = at(19, 12)
        back = hub.revive(stopped)
        try:
            got["revived"] = (back.mode, back.talk_said, back.talk_until, back.talk_never)
            await back.talk_tick(at(19, 12))
            got["taken up"] = visits_of("8")
            await back.set_mode("talk")                     # NEVER, the first message after the restart
            got["never"] = (back.mode, back.talk_said)
            shown["now"] = at(19, 36)
            await back.talk_signal_look(at(19, 36))         # 5 minutes past its end: NEVER holds
            got["held"] = back.mode
            got["events"] = [(e.get("mode"), e.get("talk"), e.get("ended"), e.get("never"))
                             for e in back.session.rows(server.EVENTS) if e.get("kind") == "mode"]
        finally:
            for task in back.tasks:
                task.cancel()

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["start"] == ("talk", "7", True)
    assert got["end"] == ("talk", None, False)              # NEVER again, not casual
    assert visits_of("7") == [("signal", "signal", "18:32", "18:40")]
    assert got["runs on"] == ("talk", "8", at(19, 30), [("signal", None, "18:45", "")])
    assert got["stopped"] == [("signal", "stopped", "18:45", "19:10")]
    assert got["revived"] == ("talk", "8", at(19, 0), True)  # the end as its `mode` event has it; a look reads 7:30
    # taken up again by his word, with no line heard (its arrival is bounded by the session's start, which this
    # test's jumped clock reads as just before the revival; on a real clock it is where the stopped visit ended)
    again = got["taken up"]
    assert again[0] == ("signal", "stopped", "18:45", "19:10") and len(again) == 2
    assert again[1][:2] == ("signal", None) and "19:10" <= again[1][2] <= "19:12" and again[1][3] == ""
    assert got["never"] == ("talk", None) and got["held"] == "talk"
    assert got["events"] == [("talk", "7", None, True), ("talk", None, "7", None), ("talk", "8", None, True),
                             ("talk", None, None, None)]


def test_a_start_made_from_never_holds_past_the_clock_until_his_end(tmp_path, monkeypatch) -> None:
    """The verifier of 5733b04e, items 10 and 12, and *(w18)* the clock that never ends a START: a START in a NEVER
    session, never ended, is still that talk's 5 minutes after its end (one "Still in" card asks), and his END then
    returns him to NEVER (not casual); and a START in the 5 minutes after a talk's end, while its card still offers it,
    is taken (one grace on both sides), where one after that changes nothing."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    shown = two_stages(monkeypatch, tmp_path)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="talk")
        live = hub.live[sid]
        await live.talk_signal_look(at(18, 31))
        shown["now"] = at(18, 32)
        await live.set_mode("talk", "7")
        shown["now"] = at(19, 5)
        await live.talk_signal_look(at(19, 5))
        got["clock"] = (live.mode, live.talk_said, live.talk_never)
        got["asked"] = [c["signal"]["talk"] for c in live.session.rows(server.CARDS) if ts.is_still(c["text"])]
        await live.set_mode("casual", "7")                  # his END: back to NEVER
        got["end"] = (live.mode, live.talk_said, live.talk_never)
        await live.set_mode("casual")                       # the Menu: casual by his own hand
        shown["now"] = at(19, 3)
        await live.set_mode("talk", "8")                    # 3 minutes over, its card still reads START
        got["grace"] = (live.mode, live.talk_said, live.talk_until)
        await live.set_mode("casual", "8")
        shown["now"] = at(19, 6)
        await live.set_mode("talk", "8")                    # 6 minutes over: no card offers it; nothing
        got["over"] = (live.mode, live.talk_said)
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["clock"] == ("talk", "7", True)
    assert got["asked"] == ["7"]
    assert got["end"] == ("talk", None, False)
    assert got["grace"] == ("talk", "8", at(19, 0))
    assert got["over"] == ("casual", None)


def test_the_clock_follows_the_programme_and_never_moves_or_ends_his_start(tmp_path, monkeypatch) -> None:
    """Merge's verifier on 31639640, items 2 to 4, 8 and 9, and *(w18)*: a talk whose end moved after its card is asked
    about by its new end; the next talk on the same stage starting never moves his START or ends it (only his START on
    that talk's card does), and the "Still in" card comes once a talk, after a revival too; a card never goes out when
    a leave landed while the programme was read; a revived session takes the START up from its events; a rating of a
    talk's card, or of a "Still in" card, is not the listener's."""
    import dataclasses

    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    seven, nine = session("7", at(18, 30)), session("9", at(19, 0), title="Slow Rivers")
    shown = {"sessions": (seven, nine), "leave": None}

    def current(*a, **k):
        if shown["leave"] is not None:                      # a LEAVE lands while the programme is read
            shown["leave"].ai_out = True
        return dataclasses.replace(fp.Programme(), sessions=shown["sessions"])
    monkeypatch.setattr(server.fprogramme, "current", current)
    clock = {"now": at(18, 32)}
    monkeypatch.setattr(server.fclock, "now", lambda: clock["now"])
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)             # the test looks itself
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        await live.talk_signal_look(at(18, 32))
        card = await next_of(phone, "card", None, kind="notice")
        await live.set_mode("talk", "7")
        shown["sessions"] = (session("7", at(18, 30), minutes=40), nine)        # its end moves to 7:10
        await live.talk_signal_look(at(19, 6))              # past 7:05, the end as carded: still his talk, not asked
        got["moved"] = (live.mode, live.talk_said, live.talk_until, stills(live))
        await live.talk_signal_look(at(19, 15))             # 5 minutes past 7:10, the next talk on Stage 1 on: asked
        got["asked"] = (live.mode, live.talk_said, live.talk_until, stills(live))
        # revived (a deploy mid-talk): the START in force is read back from the session's events, and the talks
        # already asked about from its cards
        live.talk_carded, live.talk_said, live.talk_until, live.talk_stilled = None, None, None, None
        got["revived"] = (sorted(live.talk_cards()), live.talk_said, live.talk_until)
        await live.talk_signal_look(at(19, 25))             # still his, never asked twice
        got["sat on"] = (live.mode, live.talk_said, live.talk_until, stills(live))
        clock["now"] = at(19, 26)
        await live.set_mode("talk", "9")                    # his START on the next talk's card moves it
        got["status"] = (await next_of(phone, "status", None, talk="9"))["mode"]
        await live.talk_signal_look(at(19, 35))             # 5 minutes past that one: still his, asked once
        got["over"] = (live.mode, live.talk_said, live.talk_until, stills(live))
        await live.set_mode("casual", "9")                  # his END
        got["end"] = (live.mode, live.talk_said)
        # a talk due while a leave lands during the read: no card
        shown["sessions"] = (*shown["sessions"], session("11", at(20, 0), title="Night Gardens"))
        shown["leave"] = live
        await live.talk_signal_look(at(20, 1))
        shown["leave"], live.ai_out = None, False
        got["cards"] = [(c["signal"]["talk"], ts.is_still(c["text"])) for c in live.session.rows(server.CARDS)
                        if c.get("signal")]
        got["rating"] = [server.app_card({"kind": c["kind"], "text": c["text"]})
                         for c in (card, *(c for c in live.session.rows(server.CARDS) if ts.is_still(c["text"])))]
        got["events"] = [(e.get("mode"), e.get("talk"), e.get("until")) for e in live.session.rows(server.EVENTS)
                         if e.get("kind") == "mode"]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    def stills(live) -> list[str]:
        return [c["signal"]["talk"] for c in live.session.rows(server.CARDS) if ts.is_still(c["text"])]

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["moved"] == ("talk", "7", at(19, 10), [])
    assert got["asked"] == ("talk", "7", at(19, 10), ["7"])  # the next talk on its stage moved nothing
    assert got["revived"] == (["7", "9"], "7", at(19, 0))    # as its last `mode` event has it; the look moves it on
    assert got["sat on"] == ("talk", "7", at(19, 10), ["7"])
    assert got["status"] == "talk"
    assert got["over"] == ("talk", "9", at(19, 30), ["7", "9"])
    assert got["end"] == ("casual", None)
    assert got["cards"] == [("7", False), ("9", False), ("7", True), ("9", True)]   # 11 waits for his return
    assert got["rating"] == [True, True, True]
    assert got["events"] == [("talk", "7", at(19, 0).isoformat()), ("talk", "9", at(19, 30).isoformat()),
                             ("casual", "9", None)]


def test_the_switch_is_off_unless_on(monkeypatch) -> None:
    monkeypatch.delenv(ts.SWITCH, raising=False)
    assert not ts.on()
    for value, want in (("on", True), ("ON", True), ("off", False), ("yes", False), ("", False)):
        monkeypatch.setenv(ts.SWITCH, value)
        assert ts.on() is want
