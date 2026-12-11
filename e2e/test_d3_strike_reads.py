"""(d3; Merge's verifier at 9ea22921, N3d and N3g) A read under way when he taps STRIKE, and an answer the phone
keeps: a promise the ledger read from the struck minute is written nowhere and shown to no one; a MORE answer written
during the minute, on a card from before it, leaves more.jsonl and the strike event names it so the phone drops its
copy; one still being written when he taps is kept nowhere. (Astra on 1a756d96, item 2) A line he typed in the minute
while a request was out is never asked after his tap, and one typed after the minute is. Every line and name here is
made up."""
import asyncio
import json

import pytest
from harness import RATE, Room, reply, turns

STRIKE = {"FAMILIAR_STRIKE": "on"}
LEDGER = "[familiar: people met and promises]"
MORE_ASK = "Tell him more about that card"           # first in `replies`: a MORE's turn holds the card's lines too
ORCHARD = turns((0.5, 2.0, "Hi, Juno. How was the walk through the old orchard this morning?"),
                (2.5, 5.0, "Long and muddy, but I finally found the grafted pear everyone talks about."),
                (5.5, 7.0, "I'll send you the paper on Signal."))
PROMISE = json.dumps({"met": [], "promises": [{"person": "Juno", "owner": "atin",
                                               "what": "send Juno the paper on Signal",
                                               "quote": "I'll send you the paper on Signal"}]})
EARLY = "Every autumn the whole street came to press cider."
STORY = "My cousin smuggled a brass lighthouse lamp across the border."
GARDEN = turns((0.5, 6.5, "My grandmother planted the orchard on the hill."),   # enough speech, then a pause: a card
               (7.0, 12.5, "She kept bees between the old rows."), (13.0, 19.0, EARLY), (80.5, 86.0, STORY))
COMMENT = {"planted the orchard": reply("comment", "Ask what the bees pollinated.")}
RETOLD = "The bees kept the orchard, the year a cousin carried a lighthouse lamp across."   # it retells the minute


def holding(room: Room, words: tuple[str, ...]) -> list[str]:
    return sorted(str(p.relative_to(room.home)) for p in room.home.rglob("*") if p.is_file()
                  and any(w.encode() in p.read_bytes() for w in words))


async def typed_strike(phone) -> tuple[dict, dict]:
    """"delete that", typed where his recording stands, and his tap on its offer: the offer and the strike event."""
    await phone.send(type="say", text="delete that", ref="q-strike", sample=phone.samples)
    offer = await phone.wait("card", 40.0, kind="notice", ref="q-strike")
    mark = phone.mark()
    await phone.send(type="strike", id=offer["strike"]["id"])
    struck = await phone.wait("event", since=mark, kind="strike")
    await phone.wait("card", since=mark, kind="notice")
    return offer, struck


@pytest.mark.room(stt=ORCHARD, replies={LEDGER: PROMISE},
                  env={**STRIKE, "FAMILIAR_MET": "on", "FAMILIAR_PROMISES": "on", "FAMILIAR_AFTERGLOW_QUIET": "30",
                       "FAMILIAR_AFTERGLOW_SETTLE": "1"})
@pytest.mark.limit(120)
async def test_a_promise_the_ledger_was_reading_from_the_struck_minute_is_written_nowhere(room: Room):
    room.model.delays[LEDGER] = 8.0                       # the read is out when he taps
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(45.0)                            # the conversation breaks up on quiet: its read goes out
        for _ in range(300):
            if room.model.asked(LEDGER):
                break
            await asyncio.sleep(0.1)
        assert room.model.asked(LEDGER), "the ledger read was not out at his tap"
        offer, struck = await typed_strike(phone)
        mark = phone.mark()
        await asyncio.sleep(10.0)                         # the read comes back after the tap
        remember = [m for m in phone.seen[mark:] if m.get("type") == "card" and m.get("kind") == "remember"]
        await phone.stop()
    assert struck["lines"], "the strike took the conversation's lines"
    assert remember == [], "a promise of the struck minute was shown after his tap"
    assert room.rows("promises") == [] and room.rows("met") == []
    assert holding(room, ("Juno", "Signal", "orchard")) == [], "no file keeps the struck conversation"


@pytest.mark.room(stt=GARDEN, replies={MORE_ASK: RETOLD, **COMMENT}, env=STRIKE)
async def test_a_more_answer_written_in_the_struck_minute_leaves_every_copy_and_the_phone_is_told(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(24.0)
        await phone.heard(EARLY)
        card = await phone.wait("card", kind="comment")   # a card from before the minute (it is 28 s to 88 s)
        await phone.hear(64.0)
        await phone.heard(STORY)
        await phone.send(type="more", id=card["id"])      # MORE on it, inside the minute: it reads the minute's lines
        more = await phone.wait("more", id=card["id"])
        assert more.get("text") == RETOLD
        _, struck = await typed_strike(phone)
        asked = len(room.model.asked(MORE_ASK))
        mark = phone.mark()
        await phone.send(type="more", id=card["id"])      # a repeat asks again, from the record as it stands
        again = await phone.wait("more", since=mark, id=card["id"])
        await phone.stop()
    assert card["id"] not in struck["cards"] and struck["mores"] == [card["id"]], "the event names the struck answer"
    assert card["id"] in {c["id"] for c in room.rows("cards")}, "its card stays"
    assert [r.get("text") for r in room.rows("more")] == [RETOLD], "only the repeat's answer is in more.jsonl"
    assert len(room.model.asked(MORE_ASK)) == asked + 1 and again.get("text") == RETOLD
    assert "lighthouse" not in json.dumps(room.model.asked(MORE_ASK)[-1]), "the repeat read no struck line"


@pytest.mark.room(stt=GARDEN, replies={MORE_ASK: RETOLD, **COMMENT}, env=STRIKE)
async def test_a_more_answer_still_being_written_at_his_tap_is_kept_nowhere(room: Room):
    room.model.delays[MORE_ASK] = 6.0                     # out when he taps
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(24.0)
        await phone.heard(EARLY)
        card = await phone.wait("card", kind="comment")   # a card from before the minute (it is 28 s to 88 s)
        await phone.hear(64.0)
        await phone.heard(STORY)
        mark = phone.mark()
        await phone.send(type="more", id=card["id"])
        for _ in range(100):
            if room.model.asked(MORE_ASK):
                break
            await asyncio.sleep(0.05)
        assert room.model.asked(MORE_ASK), "the MORE was not out at his tap"
        _, struck = await typed_strike(phone)
        more = await phone.wait("more", 20.0, since=mark, id=card["id"])
        await phone.stop()
    assert card["id"] not in struck["cards"]
    assert more.get("text") is None and more.get("error"), "no answer read from the struck minute is shown"
    assert room.rows("more") == [] and holding(room, ("lighthouse", "cousin")) == []


@pytest.mark.room(stt=GARDEN, replies=COMMENT, env=STRIKE)
async def test_a_phone_back_at_its_ended_session_is_sent_its_strikes_before_stopped(room: Room):
    """(d3; Astra on 1a756d96, item 5) STRIKE and End reached the server, and the link dropped before the phone had the
    strike: back at the session, which stays stopped, it is sent the status that turns strikes on and the strike, then
    `stopped`, so it strikes its own copy."""
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(64.0)
        await phone.heard(EARLY)
        _, struck = await typed_strike(phone)
        sid = phone.session_id
        await phone.stop()
    async with room.phone() as back:                      # the same phone, its link new: it never saw the event
        mark = back.mark()
        await back.resume(sid)
        await back.wait("stopped", since=mark)
        got = [(m["type"], m.get("kind"), m.get("strike")) for m in back.seen[mark:]
               if m.get("type") in ("resumed", "status", "event", "stopped")]
    assert got == [("resumed", None, None), ("status", None, True), ("event", "strike", None), ("stopped", None, None)]
    again = next(m for m in back.seen[mark:] if m.get("type") == "event")
    assert (again["from"], again["to"], again["lines"]) == (struck["from"], struck["to"], struck["lines"])


FIRST_TYPED = "Which ferry did we say we would take?"
SECRET_TYPED = "Could my cousin have hidden the brass lamp under the floorboards?"
LATER_TYPED = "When does the last ferry leave tonight?"


@pytest.mark.room(stt=turns((0.5, 6.0, EARLY)), env=STRIKE,
                  replies={FIRST_TYPED: reply("answer", "The early one, by the old customs house."),
                           LATER_TYPED: reply("answer", "At eleven, from the north pier.")})
@pytest.mark.limit(90)
async def test_a_line_typed_in_the_minute_behind_a_request_under_way_is_never_asked(room: Room):
    room.model.delays[FIRST_TYPED] = 8.0                  # its request is out while he types, asks and taps
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(90.0)
        await phone.send(type="say", text=FIRST_TYPED, ref="q0", sample=5 * RATE)    # before the minute
        for _ in range(100):
            if room.model.asked(FIRST_TYPED):
                break
            await asyncio.sleep(0.05)
        assert room.model.asked(FIRST_TYPED), "the first line's request was not out"
        await phone.send(type="say", text=SECRET_TYPED, ref="q1", sample=60 * RATE)  # in it: waits behind that one
        await phone.wait("event", kind="say", ref="q1")
        await phone.send(type="say", text="delete that", ref="q-strike", sample=phone.samples)   # 30 s to 90 s
        offer = await phone.wait("card", 40.0, kind="notice", ref="q-strike")
        await phone.hear(5.0)
        await phone.send(type="say", text=LATER_TYPED, ref="q2", sample=phone.samples)   # after it, before his tap
        await phone.wait("event", kind="say", ref="q2")
        mark = phone.mark()
        await phone.send(type="strike", id=offer["strike"]["id"])
        struck = await phone.wait("event", since=mark, kind="strike")
        for _ in range(400):                              # the first request back, the next one asks
            if room.model.asked(LATER_TYPED):
                break
            await asyncio.sleep(0.05)
        await phone.stop()
    assert "q1" in struck["refs"] and "q2" not in struck["refs"]
    assert room.model.asked(LATER_TYPED), "the line typed after the minute was asked"
    assert "brass lamp" not in room.model.said_to_it(), "a line typed in the struck minute reached a model"
