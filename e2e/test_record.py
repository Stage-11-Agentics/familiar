"""Off the record: what is said or typed there is kept nowhere, and every client learns of it (PROTOCOL.md, `ai_out`
and `ai_in`, `paused_spans`, "Off the record wins")."""
import json

import pytest
from harness import RATE, Phone, Room, lib, local_time, pcm, reply, turns

BEFORE = "Good morning from the harbour office."
SECRET = "The cellar key is under the blue lantern."
AFTER = "Back on, the ferry leaves at noon."
# A second of other sound than the session's own at that place: if the server stored it, audio.pcm shows it.
UNHEARD_PCM = pcm(2 * RATE, RATE, take=1)


async def go_off(phone: Phone) -> dict:
    mark = phone.mark()
    await phone.send(type="ai_out")
    return await phone.wait("event", since=mark, kind="ai_out")


async def come_back(phone: Phone) -> dict:
    mark = phone.mark()
    await phone.send(type="ai_in")
    return await phone.wait("event", since=mark, kind="ai_in")


# The script's clock runs on while off the record, so SECRET (2.2 to 3.0 s) falls inside the span however slow the
# machine is, and AFTER (8 s) stays well clear of a span of a few seconds.
@pytest.mark.room(stt=turns((0.2, 1.6, BEFORE), (2.2, 3.0, SECRET), (8.0, 9.5, AFTER)),
                  replies={"what did you catch": reply("answer", "Nothing worth adding.")})
async def test_what_is_said_off_the_record_is_kept_nowhere(room: Room):
    async with room.phone() as phone, room.phone() as viewer:
        await phone.start()
        await viewer.watch()
        await phone.hear(2.0)
        await phone.heard(BEFORE)
        mark = phone.mark()
        await go_off(phone)
        status = await phone.wait("status", since=mark, ai_out=True)
        await phone.audio(phone.samples, UNHEARD_PCM)             # the room goes on talking; the server discards it
        await phone.never("transcript", 1.2, since=mark)          # the script's clock counts these wall seconds
        await come_back(phone)
        await phone.hear(8.0)
        after = await phone.heard(AFTER)
        await phone.say("what did you catch?")
        await phone.stop()

    assert status["samples"] == 2 * RATE
    assert [t["text"] for t in room.rows("transcript")] == [BEFORE, AFTER]
    assert after["audio_start"] <= 8.0 - 1.0, "the span's seconds were not taken out of the stored audio's clock"
    assert (room.session() / "audio.pcm").read_bytes() == pcm(0, 10 * RATE)      # the 2 s before and the 8 s after
    assert room.model.requests and BEFORE in room.model.said_to_it() and AFTER in room.model.said_to_it()
    for needle in ("cellar key", "blue lantern"):
        assert room.on_disk(needle) == [], f"{needle!r} was kept"
        assert needle not in room.model.said_to_it()
        assert needle not in json.dumps(phone.seen) and needle not in json.dumps(viewer.seen)


@pytest.mark.room(replies={"harbour tide": reply("answer", "High tide is at six.")})
async def test_a_line_typed_off_the_record_is_answered_once_back_on(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await go_off(phone)
        mark = phone.mark()
        await phone.send(type="say", text="when is the harbour tide?")
        await phone.wait("event", since=mark, kind="say")
        await phone.never("listener", 1.5, since=mark)           # long enough for two ticks of the server
        assert room.model.requests == []
        mark = phone.mark()
        back = await come_back(phone)
        thinking = await phone.wait("listener", since=mark, state="thinking", trigger="say")
        done = await phone.wait("listener", 40.0, since=mark, state="done", id=thinking["id"])
        cards = phone.all("card", since=mark)
        await phone.stop()
    assert [(c["kind"], c["text"]) for c in cards] == [("answer", "High tide is at six.")]
    assert (done["outcome"], done["card_id"]) == ("card", cards[0]["id"])
    asked = lib.parse_local(room.rows("requests")[0]["at"], "request at")
    assert asked >= lib.parse_local(back["at"], "ai_in at"), "the model was asked before he was back on the record"


@pytest.mark.room(replies={"mooring": reply("answer", "The mooring fee is forty dollars.")})
async def test_an_answer_that_lands_off_the_record_is_never_shown(room: Room):
    room.model.delays["mooring"] = 2.0
    async with room.phone() as phone:
        await phone.start()
        mark = phone.mark()
        await phone.send(type="say", text="what is the mooring fee?")
        thinking = await phone.wait("listener", since=mark, state="thinking", trigger="say")
        await go_off(phone)                                        # the model is still working on it
        done = await phone.wait("listener", since=mark, state="done", id=thinking["id"])
        await phone.never("card", 0.5, since=mark)
        assert (done["outcome"], done["held"], done["card_id"]) == ("held", "off_record", None)
        mark = phone.mark()
        await come_back(phone)
        notice = await phone.wait("card", since=mark, kind="notice")   # once back, he is told it was not shown
        await phone.stop()
    assert notice["text"].startswith('No answer to "what is the mooring fee?"')
    assert "forty dollars" not in json.dumps([c for c in phone.all("card")])
    assert {u["reason"] for u in room.rows("unshown")} == {"off_record"}
    assert [c["kind"] for c in room.rows("cards")] == ["notice"]


async def test_a_phone_that_resumes_is_told_which_spans_to_cut(room: Room):
    async with room.phone() as lens:
        async with room.phone() as phone:
            sid = (await phone.start())["session_id"]
            await phone.hear(2.0)
            await phone.drop()
        await lens.watch()                                         # another client pauses while the phone is away
        out = await go_off(lens)
        async with room.phone() as phone:
            mark = phone.mark()
            resumed = await phone.resume(sid)
            assert resumed["paused_spans"] == [{"from": out["at"], "to": None}]
            assert local_time(out["at"])
            await phone.wait("status", since=mark, ai_out=True)
            back = await come_back(lens)
            await phone.wait("status", since=mark, ai_out=False)
            await phone.drop()
        async with room.phone() as phone:
            resumed = await phone.resume(sid)
            assert resumed["paused_spans"] == [{"from": out["at"], "to": back["at"]}]
            assert local_time(back["at"])
            await phone.hear(1.0)                                  # acknowledged past the span: it is no longer news
            await phone.drop()
        async with room.phone() as phone:
            assert (await phone.resume(sid))["paused_spans"] == []
            await phone.stop()
    assert (room.session() / "audio.pcm").read_bytes() == pcm(0, 3 * RATE)
