"""(d3) Strike the last minute (PROTOCOL.md, "D3: strike the last minute"): "Hey Familiar, delete that." (or typed)
offers the last minute of the open session, and his tap on the offer's STRIKE key (`strike` {id}) removes it
everywhere Familiar keeps it, its lines, its audio and what was drawn from it; one notice says what was struck, and
nothing before it is lost. An ask alone strikes nothing (the Captain, Sun Dec 6, 1:26 AM). Off unless FAMILIAR_STRIKE
is on. Every line here is made up."""
import json

import pytest
from harness import RATE, Room, pcm, reply, turns

STRIKE = {"FAMILIAR_STRIKE": "on"}
EARLY = "The ferry timetable changed in the spring."
STORY = ("My cousin smuggled a brass lighthouse lamp across the border.",
         "Nobody at the crossing ever asked about the lamp.")
ASK = "Hey Familiar, delete that."
LATER = "The ferry leaves at noon tomorrow."
STORY_WORDS = ("lighthouse lamp", "cousin", "crossing", "Brass lamps")
SPOKEN = turns((0.5, 6.0, EARLY), (70.5, 76.0, STORY[0]), (76.5, 82.0, STORY[1]), (84.5, 86.5, ASK),
               (90.5, 94.0, LATER))
REPLIES = {"what changed about the ferry": reply("answer", "The spring timetable moved every sailing."),
           "is a brass lighthouse lamp": reply("answer", "Brass lamps from that era fetch a lot at auction."),
           "when does the ferry leave": reply("answer", "At noon, from the north pier.")}


def holding(folder, words=STORY_WORDS) -> list[str]:
    """Every file under `folder` that holds any of `words`."""
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()
                  and any(w.encode() in p.read_bytes() for w in words))


@pytest.mark.room(stt=SPOKEN, replies=REPLIES, env=STRIKE)
async def test_hey_familiar_delete_that_strikes_the_last_minute_everywhere(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(10.0)
        await phone.heard(EARLY)
        _, (early,) = await phone.say("what changed about the ferry?")      # a card from before the minute
        await phone.hear(74.0)
        await phone.heard(STORY[1])
        _, (lamp,) = await phone.say("is a brass lighthouse lamp valuable?")   # typed in the minute, and drawn from it
        mark = phone.mark()
        await phone.hear(4.0)                                            # the ask falls due at 86.5 s
        offer = await phone.wait("card", since=mark, kind="notice")
        await phone.never("event", 0.5, since=mark, kind="strike")      # the ask alone strikes nothing
        assert offer["text"].startswith("Strike ") and "? Nothing goes until you tap STRIKE. A line running past" \
            " either end goes whole, and so does every card shown since " in offer["text"]
        assert STORY[0] in json.dumps(room.rows("transcript")), "nothing is struck before his tap"
        mark = phone.mark()
        await phone.send(type="strike", id=offer["strike"]["id"])        # his tap on STRIKE
        struck = await phone.wait("event", since=mark, kind="strike")
        notice = await phone.wait("card", since=mark, kind="notice")
        await phone.send(type="strike", id=offer["strike"]["id"])        # a second tap strikes nothing more
        asked = len(room.model.requests)
        await phone.hear(8.0)
        await phone.heard(LATER)
        _, (noon,) = await phone.say("when does the ferry leave?")          # the next request, after it
        async with room.phone() as viewer:                               # a viewer that attaches now is sent it again
            await viewer.watch()
            await viewer.wait("transcript", text=LATER)
            seen_lines = [m["text"] for m in viewer.all("transcript")]
            seen_cards = [m["id"] for m in viewer.all("card")]
        await phone.stop()
    session = room.session()
    meta = room.meta()
    (span,) = meta["strikes"]
    lo, hi = span["from"], span["to"]
    assert (lo, span["source"]) == (24.5, "spoken") and 86.5 <= hi <= 88.0
    assert (offer["strike"]["from"], offer["strike"]["to"]) == (lo, hi), "the span his tap struck is the one offered"
    assert [r["text"] for r in room.rows("transcript") if r.get("final", True)] == [EARLY, LATER]
    assert ASK not in json.dumps(room.rows("transcript")), "the ask goes with its span"
    cards = {c["id"]: c for c in room.rows("cards")}
    assert early["id"] in cards and noon["id"] in cards and lamp["id"] not in cards and offer["id"] not in cards
    assert [e["text"] for e in room.rows("events") if e["kind"] == "say"] == [
        "what changed about the ferry?", "when does the ferry leave?"], "the line typed in the minute goes too"
    assert notice["text"].startswith("Struck ") and "3 lines" in notice["text"]
    assert {lamp["id"], offer["id"]} <= set(struck["cards"]) and (struck["from"], struck["to"]) == (lo, hi)
    assert len(struck["lines"]) >= 3 and len(meta["strikes"]) == 1
    audio = (session / "audio.pcm").read_bytes()
    assert len(audio) == 96 * RATE * 2, "the audio keeps its length"
    a, b = round(lo * RATE) * 2, int(hi * RATE) * 2
    assert audio[:a] == pcm(0, round(lo * RATE)), "what came before the minute is as it was"
    assert audio[a:b] == bytes(b - a), "the minute is silence"
    assert audio[int(90 * RATE) * 2:] == pcm(int(90 * RATE), 6 * RATE), "and what came after it as sent"
    assert holding(session) == [], "no file of the session holds a word of it"
    assert holding(room.home) == [] and not any(w in room.log() for w in STORY_WORDS)
    later = json.dumps(room.model.requests[asked:])
    assert "lighthouse" not in later and "cousin" not in later, "no later request carries it"
    assert seen_lines == [EARLY, LATER] and lamp["id"] not in seen_cards and early["id"] in seen_cards


@pytest.mark.room(stt=turns((0.5, 6.0, STORY[0])), env=STRIKE)
async def test_a_typed_delete_that_offers_once_and_strikes_at_his_tap(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(8.0)
        await phone.heard(STORY[0])
        await phone.send(type="say", text="delete that", ref="q-strike")
        offer = await phone.wait("card", kind="notice")
        await phone.send(type="say", text="delete that", ref="q-strike")   # sent again: answered, never offered again
        again = await phone.wait("card", kind="notice", since=phone.seen.index(offer) + 1)
        await phone.never("event", 0.5, kind="strike")
        mark = phone.mark()
        await phone.send(type="strike", id="k00000000")                  # no such offer: nothing is struck
        lapsed = await phone.wait("card", since=mark, kind="notice")
        await phone.send(type="strike", id=offer["strike"]["id"])
        struck = await phone.wait("event", kind="strike")
        notice = await phone.wait("card", since=phone.seen.index(struck), kind="notice")
        await phone.stop()
    assert offer["ref"] == "q-strike" and offer["text"].startswith("Strike ") and again["id"] == offer["id"]
    assert lapsed["text"] == "Nothing was struck: that offer has lapsed. Ask again."
    assert notice["text"].startswith("Struck ") and "1 line" in notice["text"]
    assert len(room.meta()["strikes"]) == 1 and room.rows("transcript") == []
    assert [e for e in room.rows("events") if e["kind"] == "say"] == [], "no typed line is kept for it"
    assert holding(room.session()) == []


@pytest.mark.room(stt=turns((0.5, 6.0, STORY[0]), (100.5, 104.0, LATER)), env=STRIKE)
async def test_a_typed_ask_strikes_the_minute_before_his_place_not_the_newest_audio(room: Room):
    # (the second verifier, item 5b) typed at 8 s of his recording and taken when the server holds 110 s (a backlog
    # sent late): the offer is the minute before his place, so the story goes and the later line stays
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(110.0)
        await phone.heard(LATER)
        await phone.send(type="say", text="delete that", ref="q-placed", sample=8 * RATE)
        offer = await phone.wait("card", kind="notice")
        await phone.send(type="strike", id=offer["strike"]["id"])
        await phone.wait("event", kind="strike")
        await phone.stop()
    assert (offer["strike"]["from"], offer["strike"]["to"]) == (0.0, 8.0)
    assert [r["text"] for r in room.rows("transcript") if r.get("final", True)] == [LATER]
    assert holding(room.session()) == []


@pytest.mark.room(stt=turns((0.5, 6.0, STORY[0]), (100.5, 104.0, LATER)), env=STRIKE)
async def test_a_question_typed_after_the_span_stays_when_he_taps(room: Room):
    # (Astra on 69f400eb, item 4) the offer is 0 to 8 s; a question typed at 110 s, before his tap, is not in it
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(110.0)
        await phone.heard(LATER)
        await phone.send(type="say", text="delete that", ref="q-placed", sample=8 * RATE)
        offer = await phone.wait("card", kind="notice")
        await phone.send(type="say", text="Which pier does it leave from?", ref="q-later", sample=110 * RATE)
        await phone.wait("event", kind="say")
        await phone.send(type="strike", id=offer["strike"]["id"])
        struck = await phone.wait("event", kind="strike")
        await phone.stop()
    assert (offer["strike"]["from"], offer["strike"]["to"]) == (0.0, 8.0) and "q-later" not in struck["refs"]
    assert [e["text"] for e in room.rows("events") if e["kind"] == "say"] == ["Which pier does it leave from?"]


NOT_AN_ASK = "Can Familiar remove the last five minutes? That would be handy."


@pytest.mark.room(stt=turns((0.5, 6.0, STORY[0]), (8.5, 11.0, NOT_AN_ASK)), env=STRIKE)
async def test_a_name_as_the_subject_only_ever_offers_and_strikes_nothing_untapped(room: Room):
    # (Merge's verifier, train 91, item 2) talk about the feature reads like an ask; with no tap nothing goes
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(13.0)
        await phone.heard(NOT_AN_ASK)
        offer = await phone.wait("card", kind="notice")
        await phone.never("event", 1.0, kind="strike")
        await phone.stop()
    assert offer["text"].startswith("Strike ") and offer["strike"]["to"] - offer["strike"]["from"] <= 300.0
    assert [r["text"] for r in room.rows("transcript") if r.get("final", True)] == [STORY[0], NOT_AN_ASK]
    assert "strikes" not in room.meta() and holding(room.session()) != []


@pytest.mark.room(stt=turns((0.5, 6.0, STORY[0])), env=STRIKE)
async def test_a_phone_that_resumes_is_sent_every_strike_after_the_status_that_turns_it_on(room: Room):
    # (Merge, train 91, item 4) a phone away when the strike landed strikes its own copy when it comes back
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.hear(8.0)
        await phone.heard(STORY[0])
        await phone.send(type="say", text="delete that", ref="q-away")
        offer = await phone.wait("card", kind="notice")
        await phone.send(type="strike", id=offer["strike"]["id"])
        struck = await phone.wait("event", kind="strike")
        await phone.drop()
    async with room.phone() as phone:
        mark = phone.mark()
        await phone.resume(sid)
        again = await phone.wait("event", since=mark, kind="strike")
        status = phone.all("status", since=mark)
        await phone.stop()
    assert {k: again.get(k) for k in ("id", "from", "to", "lines", "cards")} == {
        k: struck.get(k) for k in ("id", "from", "to", "lines", "cards")}
    assert status and status[0]["strike"] is True
    assert phone.seen.index(status[0], mark) < phone.seen.index(again, mark), "the status that turns it on comes first"


@pytest.mark.room(stt=turns((0.5, 6.0, STORY[0])), env=STRIKE)
async def test_nothing_is_struck_without_his_tap_by_a_viewer_a_resume_or_a_restart(room: Room):
    # (Atin, Sun Dec 6, 8:30 AM: "we don't want any data deletion without a UI confirmation") an offer out: a viewer's
    # tap is refused, a phone that resumes is sent no strike, a restart drops the offer (his tap then strikes nothing),
    # and the same ask sent again after it only offers again
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.hear(8.0)
        await phone.heard(STORY[0])
        await phone.send(type="say", text="delete that", ref="q-held")
        offer = await phone.wait("card", kind="notice")
        async with room.phone() as viewer:
            await viewer.watch()
            await viewer.send(type="strike", id=offer["strike"]["id"])
            refused = await viewer.wait("error")
        await phone.never("event", 0.5, kind="strike")
        await phone.drop()                                               # the link lost with the offer out
    async with room.phone() as phone:
        mark = phone.mark()
        await phone.resume(sid)
        await phone.never("event", 0.5, since=mark, kind="strike")
    room.kill()                                                          # a crash with the offer out
    room.serve()
    async with room.phone() as phone:
        mark = phone.mark()
        await phone.resume(sid)
        await phone.send(type="strike", id=offer["strike"]["id"])        # his tap on the offer from before it
        lapsed = await phone.wait("card", since=mark, kind="notice")
        await phone.send(type="say", text="delete that", ref="q-held")   # the same ask sent again
        again = await phone.wait("card", since=phone.seen.index(lapsed, mark) + 1, kind="notice")
        await phone.never("event", 0.5, since=mark, kind="strike")
        await phone.stop()
    assert refused["message"] == "`strike` is the phone's, in its open session"
    assert lapsed["text"] == "Nothing was struck: that offer has lapsed. Ask again."
    assert again["text"].startswith("Strike ") and again["strike"]["id"] != offer["strike"]["id"]
    assert "strikes" not in room.meta()
    assert [r["text"] for r in room.rows("transcript") if r.get("final", True)] == [STORY[0]]
    assert (room.session() / "audio.pcm").read_bytes() == pcm(0, 8 * RATE), "the audio as it was sent"
    assert holding(room.session()) != []


GUEST_1 = "Your cousin's lighthouse lamp made it through; ask what the guards were watching for."
GUEST_2 = "At noon, from the north pier."


@pytest.mark.room(stt=turns((0.5, 6.0, STORY[0]), (6.5, 12.0, STORY[1])), env={**STRIKE, "FAMILIAR_CONVERSE": "on"},
                  replies={"What was that story about": GUEST_1, "When does the ferry leave": GUEST_2})
async def test_a_guests_conversation_reads_the_room_afresh_after_a_strike(room: Room):
    # (the stack's verifier, N3c) its first turn read the story; after his tap its next turn carries none of it
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(14.0)
        await phone.heard(STORY[1])
        await phone.send(type="converse", id="v1", on=True, agent="gregorovich")
        await phone.wait("converse", id="v1", state="open")
        await phone.send(type="say", text="What was that story about?", ref="g1", converse="v1", heard=True)
        first = await phone.wait("card", converse="v1", ref="g1")
        await phone.send(type="say", text="delete that", ref="q-strike")
        offer = await phone.wait("card", kind="notice", ref="q-strike")
        await phone.send(type="strike", id=offer["strike"]["id"])
        await phone.wait("event", kind="strike")
        asked = len(room.model.requests)
        await phone.send(type="say", text="When does the ferry leave?", ref="g2", converse="v1", heard=True)
        second = await phone.wait("card", converse="v1", ref="g2")
        await phone.stop()
    assert (first["text"], second["text"]) == (GUEST_1, GUEST_2)
    assert "lighthouse" in json.dumps(room.model.requests[:asked]), "the first turn read the story"
    later = json.dumps(room.model.requests[asked:])
    assert "lighthouse" not in later and "cousin" not in later, "nor its answer, nor the room's lines of it"


@pytest.mark.room(stt=turns((0.5, 6.0, STORY[0]), (8.5, 10.0, ASK)))
async def test_with_the_switch_off_an_ask_to_strike_is_a_line_like_any(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(12.0)
        await phone.heard(ASK)
        status = await phone.wait("status")
        await phone.never("event", 0.5, kind="strike")
        await phone.send(type="strike", id="k00000000")                  # off, a tap is an unknown message
        refused = await phone.wait("error")
        await phone.stop()
    assert "strike" not in status and "unknown message type" in refused.get("message", json.dumps(refused))
    assert [r["text"] for r in room.rows("transcript") if r.get("final", True)] == [STORY[0], ASK]
    assert "strikes" not in room.meta()
