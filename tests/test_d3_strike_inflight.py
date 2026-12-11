"""(d3; Merge's verifier, train 91, items 6, 9, 12) A request under way when a span is struck writes none of it back:
every request notes the strikes when it begins, and a result from before a strike whose span had begun by then is
written nowhere (its numbers and spend stay). The talk card, a reply's web searches, a late Decision, and a digest
saved after its model call; (Astra on 9ea22921, item 7) a talk card a strike came to while it waited its turn sends
its writers nothing. Every line is made up."""
import asyncio
import datetime as dt
import json
from pathlib import Path

from test_w14_talks import an_ask

from familiar import conversations as fconv
from familiar import engines, server, store
from familiar import strike as fstrike
from familiar import talks as ftalks

SEARCH = {"name": "web_search", "query": "brass lamp border crossing"}


def rows(folder: Path, name: str) -> list[dict]:
    path = folder / name
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


def a_live(tmp_path: Path) -> server.Live:
    session = store.Session.create("personal", "gregorovich", "private", "file", home=tmp_path, mode="casual")
    return server.Live(server.Hub(None, None), session, consented=True)


def strike_now(live: server.Live, began_s_ago: float = 60.0) -> None:
    """What `Live.strike` notes of a strike: its span, and when the span's first audio came."""
    live.strikes.append((5.0, 65.0))
    live.strike_walls.append(dt.datetime.now().astimezone() - dt.timedelta(seconds=began_s_ago))


def run(live: server.Live, work) -> None:
    async def go() -> None:
        try:
            await work()
        finally:
            for t in live.tasks:
                t.cancel()
    asyncio.run(go())


def test_a_strike_counts_for_a_request_only_when_its_span_began_before_the_request(tmp_path):
    async def work() -> None:
        live = a_live(tmp_path)
        mark = live.strike_mark()
        assert live.struck_after(mark) is False and live.struck_after(None) is False
        live.strike_walls.append(dt.datetime.now().astimezone() + dt.timedelta(seconds=5))   # its audio came after
        assert live.struck_after(mark) is False
        live.strike_walls.append(mark[1] - dt.timedelta(seconds=30))                          # before: it may hold it
        assert live.struck_after(mark) is True
        assert live.struck_after(live.strike_mark()) is False                                 # begun after both
    asyncio.run(work())


class Talks:
    every = 300.0

    def __init__(self) -> None:
        self.settled: list = []

    def done(self, ask, card, failed, now) -> None:
        self.settled.append((card, failed))


class Writer:
    """A talk writer whose call is under way when the strike lands (`during`)."""

    def __init__(self, during) -> None:
        self.during = during

    async def write(self, ask, minutes) -> ftalks.Written:
        self.during()
        return ftalks.Written(question="What crossed the border with the lamp?",
                              lines={"gregorovich": "A brass lamp crossed a border in a coat."},
                              rows=[{"model": "claude-opus-5-5", "usd": 0.02, "ok": True, "agent": "gregorovich",
                                     "trigger": "talk", "tools": [dict(SEARCH)]}],
                              unshown=[{"step": "talk", "agent": "phosphor", "model": "claude-opus-5-5",
                                        "reason": "nothing", "text": "the lamp in the coat"}])


def talk_card(tmp_path: Path, during) -> tuple[server.Live, Talks]:
    live, talks = a_live(tmp_path), Talks()
    live.talks, live.talk_writer = talks, Writer(lambda: during(live))
    run(live, lambda: live.write_talk(an_ask()))
    return live, talks


def test_a_talk_card_written_across_a_strike_is_written_nowhere(tmp_path):
    live, talks = talk_card(tmp_path, strike_now)
    folder = live.session.path
    assert [r for r in rows(folder, "cards.jsonl")] == []
    assert talks.settled == [(None, False)]                              # settled once, never asked again at once
    [request] = rows(folder, "requests.jsonl")
    assert request["usd"] == 0.02 and request["tools"] == [{"name": "web_search"}]   # its numbers, not its search
    assert rows(folder, "unshown.jsonl") == []
    assert b"lamp" not in b"".join(p.read_bytes() for p in folder.iterdir() if p.suffix == ".jsonl")
    assert round(live.spend, 6) == 0.02


def test_a_talk_card_struck_while_it_waits_its_turn_is_written_nowhere(tmp_path):
    # (the stack verifier, N3a) its lines are read, then it waits on `listener_thinking` (the lock the strike holds):
    # a strike that lands then counts, though the writer's call came after it
    live, talks = a_live(tmp_path), Talks()
    live.talks, live.talk_writer = talks, Writer(lambda: None)
    thinking = live.listener_thinking

    async def waits(trigger, key):
        strike_now(live)
        return await thinking(trigger, key)
    live.listener_thinking = waits
    run(live, lambda: live.write_talk(an_ask()))
    assert rows(live.session.path, "cards.jsonl") == [] and talks.settled == [(None, False)]


class Given(Writer):
    """A talk writer that keeps every ask it is given (what would reach its models)."""

    def __init__(self) -> None:
        super().__init__(lambda: None)
        self.given: list[ftalks.Ask] = []

    async def write(self, ask, minutes) -> ftalks.Written:
        self.given.append(ask)
        return await super().write(ask, minutes)


def test_a_talk_card_struck_while_it_waits_its_turn_sends_its_writers_nothing(tmp_path):
    # (Astra on 9ea22921, item 7) its lines were read before the strike, which it waits out on the lock: none of them
    # reaches a model after it; settled as one struck while it was written
    live, talks, writer = a_live(tmp_path), Talks(), Given()
    live.talks, live.talk_writer = talks, writer
    thinking = live.listener_thinking

    async def waits(trigger, key):
        strike_now(live)
        return await thinking(trigger, key)
    live.listener_thinking = waits
    run(live, lambda: live.write_talk(an_ask()))
    assert writer.given == [] and talks.settled == [(None, False)]
    assert rows(live.session.path, "requests.jsonl") == [] and rows(live.session.path, "unshown.jsonl") == []
    done = live.listener_last
    assert (done["outcome"], done["held"], done["card_id"], done["calls"]) == ("held", "struck", None, [])


def test_a_talk_card_waiting_out_a_strike_whose_span_began_after_its_lines_is_written(tmp_path):
    live, talks, writer = a_live(tmp_path), Talks(), Given()
    live.talks, live.talk_writer = talks, writer
    thinking = live.listener_thinking

    async def waits(trigger, key):
        strike_now(live, began_s_ago=-5.0)                # its audio came after the lines were read
        return await thinking(trigger, key)
    live.listener_thinking = waits
    run(live, lambda: live.write_talk(an_ask()))
    assert len(writer.given) == 1 and len(rows(live.session.path, "cards.jsonl")) == 1


def test_the_newest_done_a_client_is_sent_on_attaching_keeps_no_web_search_after_a_strike(tmp_path):
    # (the stack verifier, N6) requests.jsonl loses the query; the `done` sent again to a client that attaches did not
    live, now = a_live(tmp_path), dt.datetime.now().astimezone()
    live.listener_last = {"type": "listener", "id": "r3", "state": "done", "at": now.isoformat(), "outcome": "card",
                          "calls": [{"model": "claude-haiku-5-5", "usd": 0.01, "tools": [dict(SEARCH)]}]}
    live.strike_memory(fstrike.Struck(5.0, 65.0), now - dt.timedelta(seconds=60))
    [last] = live.listener_now()
    assert last["calls"] == [{"model": "claude-haiku-5-5", "usd": 0.01, "tools": [{"name": "web_search"}]}]


def test_a_talk_card_whose_strike_began_after_it_is_shown(tmp_path):
    live, _ = talk_card(tmp_path, lambda live: strike_now(live, began_s_ago=-5.0))   # its audio came after the ask
    [card] = rows(live.session.path, "cards.jsonl")
    assert card["question"] == "What crossed the border with the lamp?"


def test_a_reply_under_way_at_a_strike_keeps_no_web_search(tmp_path):
    live = a_live(tmp_path)

    async def work() -> None:
        live.strikes.append((5.0, 65.0))
        live.struck_keys.add(7)                                          # under way when the span was struck
        request = {"model": "claude-haiku-5-5", "usd": 0.01, "ok": True, "trigger": "pause",
                   "at": dt.datetime.now().astimezone().isoformat(), "tools": [dict(SEARCH)]}
        await live.take_reply(engines.Reply(request, card={"kind": "fact", "text": "Brass lamps fetch a lot."}, key=7,
                                            decision={"audio_end": 64.0, "text": "lamp"}))
    run(live, work)
    folder = live.session.path
    assert rows(folder, "cards.jsonl") == []
    [request] = rows(folder, "requests.jsonl")
    assert request["tools"] == [{"name": "web_search"}] and request["usd"] == 0.01


def test_a_late_decision_from_before_a_strike_keeps_only_its_numbers(tmp_path):
    live = a_live(tmp_path)

    async def work() -> None:
        await live.listener_thinking("pause", 4)                         # begun before the strike
        strike_now(live)
        live.listening.pop(4, None)                                      # ended before its Decision came
        live.take_decision(engines.Decision({"audio_end": 80.0, "by": "jev", "text": "lamp"},
                                            ({"model": "claude-haiku-5-5", "usd": 0.01, "tools": [dict(SEARCH)]},),
                                            key=4, unshown=({"step": "look", "text": "the lamp"},)))
        await live.listener_thinking("pause", 5)                         # begun after it: its look stands
        live.take_decision(engines.Decision({"audio_end": 90.0, "by": "jev"}, ({"model": "m", "usd": 0.0},), key=5))
    run(live, work)
    folder = live.session.path
    assert [r.get("audio_end") for r in rows(folder, "decisions.jsonl")] == [90.0]
    first = rows(folder, "requests.jsonl")[0]
    assert first["tools"] == [{"name": "web_search"}] and first["usd"] == 0.01
    assert rows(folder, "unshown.jsonl") == []


def test_a_digest_a_strike_took_a_line_from_while_it_was_written_is_kept_nowhere(tmp_path, monkeypatch):
    monkeypatch.setattr(fconv, "write_markdown", lambda folder: None)
    monkeypatch.setenv("FAMILIAR_STRIKE", "on")
    t = dt.datetime(2026, 12, 6, 13, 0, 0).astimezone()
    at = [(t + dt.timedelta(seconds=s)).isoformat(timespec="milliseconds") for s in (5, 47)]
    (tmp_path / "transcript.jsonl").write_text(json.dumps({"id": "t1", "emitted_at": at[0]}) + "\n")   # t2 struck
    request = {"model": "claude-opus-5-5", "usd": 0.03, "card_id": "d1"}
    record = {"row": "digest", "n": 1, "read": at, "conversations": [{"title": "The brass lamp"}], "card_id": "d1"}
    fconv.keep(tmp_path, fconv.Written(record, dict(request)))
    assert rows(tmp_path, fconv.FILE) == [] and record["struck"] is True and record["card_id"] is None
    assert rows(tmp_path, "requests.jsonl") == [{**request, "card_id": None}]    # paid: its row stays
    record = {"row": "digest", "n": 1, "read": at[:1], "conversations": [], "card_id": None}
    fconv.keep(tmp_path, fconv.Written(record, None))                    # read again as it stands: kept
    assert [r["n"] for r in rows(tmp_path, fconv.FILE)] == [1]
    monkeypatch.delenv("FAMILIAR_STRIKE")                                 # off: no strike can run, nothing is checked
    record = {"row": "digest", "n": 2, "read": at, "conversations": [], "card_id": None}
    fconv.keep(tmp_path, fconv.Written(record, None))
    assert [r["n"] for r in rows(tmp_path, fconv.FILE)] == [1, 2] and "struck" not in record


def test_a_card_waiting_for_the_lock_a_strike_held_goes_to_no_one_after_it(tmp_path):
    # (the repair of Astra on 9ea22921, items 4 and 7) a card written to cards.jsonl, then waiting its turn to go out
    # while the strike held the lock: the strike took it from the file and named it in its event, which the phone had
    # first; sent after it, the phone would keep it
    from test_d3_strike_span import Link
    live, phone = a_live(tmp_path), Link("100.64.0.7")
    live.attached(phone)
    card = {"type": "card", "id": "c9", "kind": "fact", "text": "Brass lamps fetch a lot.",
            "emitted_at": dt.datetime.now().astimezone().isoformat()}

    async def work() -> None:
        async with live.lock:                                            # the strike holds it
            waiting = asyncio.ensure_future(live.publish(card))
            await asyncio.sleep(0)
            live.strike_memory(fstrike.Struck(5.0, 65.0, cards=["c9"]), dt.datetime.now().astimezone())
        assert await waiting is False
    run(live, work)
    assert "c9" not in [m.get("id") for m in phone.sent] and "c9" not in [m.get("id") for m in live.history]


def test_a_line_running_past_the_spans_end_leaves_the_rooms_window_with_its_transcript(tmp_path):
    """(d3; Astra on 1a756d96, item 4) The room's reads keep each line as (end, text): a line the strike took whole
    because it runs past the span's end leaves that window too, so no later read sends it; a line after it stays."""
    from familiar import room_talk as froom
    live = a_live(tmp_path)
    live.room = froom.Room()
    live.room.lines.extend([(40.0, "The ferry timetable changed."), (70.0, "My cousin smuggled a brass lamp across."),
                            (95.0, "The ferry leaves at noon.")])
    gone = [{"id": "t2", "audio_start": 55.0, "audio_end": 70.0, "text": "My cousin smuggled a brass lamp across."},
            {"id": "t1", "audio_start": 35.0, "audio_end": 40.0, "text": "The ferry timetable changed."}]
    s = fstrike.Struck(0.0, 60.0, lines=["t1", "t2"], gone=gone)
    live.strike_memory(s, dt.datetime.now().astimezone() - dt.timedelta(seconds=60))
    assert list(live.room.lines) == [(95.0, "The ferry leaves at noon.")]
