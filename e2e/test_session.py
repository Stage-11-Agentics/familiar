"""A session's life: start, audio, a dropped link, a crash, the grace period, End (PROTOCOL.md, WebSocket `/ws`)."""
import asyncio
import json

import pytest
from harness import CANON, DECIDER, RATE, Room, lib, local_time, pcm, reply, sha256, turns


async def test_a_session_from_start_to_end(room: Room):
    async with room.phone() as phone:
        started = await phone.start()
        assert {k: started[k] for k in ("realm", "agent", "canon", "mode", "next_sample")} == {
            "realm": "personal", "agent": "gregorovich", "canon": "private", "mode": "casual", "next_sample": 0}
        status = await phone.wait("status", session_id=started["session_id"])
        assert (status["ai_out"], status["samples"], status["input"]) == (False, 0, "e2e")
        sent = await phone.hear(3.0)
        assert sent == 3 * RATE
        stopped = await phone.stop()
        assert stopped["session_id"] == started["session_id"]

    meta = room.meta()
    assert meta["session_id"] == started["session_id"] and meta["mode"] == "casual"
    assert local_time(meta["started_at"]) and local_time(meta["stopped_at"])
    assert meta["spend"]["requests"] == 0
    assert (room.session() / "audio.pcm").read_bytes() == pcm(0, 3 * RATE)
    kinds = [e["kind"] for e in room.rows("events")]
    assert kinds[0] == "started" and kinds[-1] == "stopped"
    assert all(local_time(e["at"]) for e in room.rows("events"))
    status, _, body = await room.get("/healthz")
    assert status == 200 and json.loads(body)["sessions"] == []


async def test_a_start_that_breaks_a_rule_is_refused(room: Room):
    refusals = [({}, "realm_required"), ({"realm": "public"}, "realm_invalid"),
                ({"realm": "personal", "canon": "public"}, "canon_refused"),
                ({"realm": "personal", "agent": "hal"}, "agent_invalid"),
                ({"realm": "personal", "mode": "loud"}, "mode_invalid")]
    for fields, code in refusals:
        async with room.phone(raw=True) as phone:
            await phone.send(type="start", input="e2e", sample_rate=RATE, **fields)
            await phone.refused(code)
    assert lib.session_dirs(room.home) == []


async def test_audio_is_stored_once_and_in_order(room: Room):
    sound = pcm(0, 2 * RATE)
    async with room.phone() as phone:
        await phone.start()
        await phone.audio(RATE, sound[2 * RATE:])                 # a frame from the future: the server asks for the gap
        need = await phone.wait("need")
        assert need["from_sample"] == 0
        await phone.audio(0, sound[:2 * RATE])
        await phone.audio(RATE // 2, sound[RATE:])                # overlaps what is stored: only the new part is kept
        await phone.wait("ack", samples=2 * RATE)
        await phone.audio(0, pcm(0, RATE, take=1))                # sent again with other sound: what is stored stays
        await phone.stop()
    assert (room.session() / "audio.pcm").read_bytes() == sound


async def test_a_dropped_link_resumes_where_the_audio_stopped(room: Room):
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.hear(1.0)
        await phone.drop()
    async with room.phone() as phone:
        resumed = await phone.resume(sid)
        assert resumed["next_sample"] == RATE and resumed["paused_spans"] == []
        await phone.hear(1.0)
        await phone.stop()
    kinds = [e["kind"] for e in room.rows("events")]
    assert kinds == ["started", "disconnect", "reconnect", "stopped"]
    assert (room.session() / "audio.pcm").read_bytes() == pcm(0, 2 * RATE)


async def test_a_start_sent_twice_opens_one_session(room: Room):
    async with room.phone() as first:
        sid = (await first.start(start_id="e2e-start-1"))["session_id"]
        await first.hear(1.0)
        async with room.phone() as again:                          # its `started` was lost: the phone asks again
            started = await again.start(start_id="e2e-start-1")
            assert (started["session_id"], started["next_sample"]) == (sid, RATE)
            await again.stop()
    assert len(lib.session_dirs(room.home)) == 1


@pytest.mark.room(grace=1.0)
async def test_a_session_closed_after_the_grace_period_reopens_on_resume(room: Room):
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.hear(1.0)
        await phone.drop()
    for _ in range(100):                                           # the producer never returns: the server ends it
        if room.meta().get("stopped_at"):
            break
        await asyncio.sleep(0.1)
    assert room.meta()["stopped_at"], "the session was still open 10 s after a 1 s grace period"
    assert room.rows("events")[-1]["reason"] == "producer never returned"

    async with room.phone() as phone:                              # it kept recording all along: its tail is taken
        resumed = await phone.resume(sid)
        assert resumed["next_sample"] == RATE
        await phone.hear(1.0)
        await phone.stop()
    assert room.meta()["stopped_at"]
    assert [e["kind"] for e in room.rows("events")] == ["started", "disconnect", "stopped", "reconnect", "stopped"]
    assert (room.session() / "audio.pcm").read_bytes() == pcm(0, 2 * RATE)


@pytest.mark.room(replies={"ping": reply("answer", "Pong.")})
async def test_a_crashed_server_takes_the_session_up_again(room: Room):
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.hear(1.0)
        _, cards = await phone.say("ping")
        await phone.react(cards[0]["id"], "like", ref="before-crash")
    room.kill()
    room.serve()
    async with room.phone() as phone:
        resumed = await phone.resume(sid)
        assert resumed["next_sample"] == RATE
        mark = phone.mark()
        await phone.send(type="react", id=cards[0]["id"], verdict="like", via="phone", ref="before-crash")
        echo = await phone.wait("event", since=mark, kind="react", ref="before-crash")
        done, again = await phone.say("ping")
        await phone.stop()
    assert echo["verdict"] == "like"
    assert [e["ref"] for e in room.rows("events") if e["kind"] == "react"] == ["before-crash"]
    assert again[0]["id"] != cards[0]["id"] and done["id"] != "r1", "an id from before the crash was used again"
    assert room.meta()["stopped_at"]


@pytest.mark.room(stt=turns((0.2, 1.0, "The first words of the morning.")))
async def test_a_stopped_server_finalizes_its_open_sessions(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(1.5)
        await phone.heard("The first words of the morning.")
        assert room.terminate() == 0
    meta = room.meta()
    assert meta["stopped_at"] and room.rows("events")[-1] == {
        **room.rows("events")[-1], "kind": "stopped", "reason": "server stopped"}
    assert [t["text"] for t in room.rows("transcript")] == ["The first words of the morning."]


@pytest.mark.room(stt=turns((0.2, 1.0, "Welcome, everyone.")), replies={"hello": reply("answer", "Hello back.")})
async def test_a_viewer_sees_the_session_from_its_start(room: Room):
    async with room.phone() as phone:
        sid = (await phone.start())["session_id"]
        await phone.hear(1.5)
        await phone.heard("Welcome, everyone.")
        async with room.phone() as viewer:
            status = await viewer.watch()
            assert status["session_id"] == sid
            assert [m["text"] for m in viewer.all("transcript")] == ["Welcome, everyone."]
            assert viewer.all("event", kind="started")
            mark = viewer.mark()
            _, cards = await phone.say("hello")                     # what happens next reaches the viewer too
            card = await viewer.wait("card", since=mark, id=cards[0]["id"])
            assert card["text"] == "Hello back."
            await viewer.send(type="stop")                          # only the producer ends a session
            error = await viewer.wait("error", since=mark)
            assert error["code"] == "bad_message"
        await phone.stop()


async def test_a_company_session_takes_no_audio_before_consent(room: Room):
    async with room.phone() as phone:
        await phone.start(realm="company")
        await phone.hear(1.0, acked=False, take=1)                 # other sound than what follows consent
        error = await phone.wait("error")
        assert error["code"] == "consent_required"
        await phone.send(type="consent", note="they agreed")
        await phone.wait("event", kind="consent")
        phone.samples = 0                                          # nothing was stored: the stream starts here
        await phone.hear(1.0)
        await phone.stop()
    assert (room.session("company") / "audio.pcm").read_bytes() == pcm(0, RATE)
    assert lib.session_dirs(room.home, "personal") == []


async def test_the_model_reads_the_canon_and_nothing_else_as_its_system_prompt(room: Room):
    room.model.replies["canon"] = reply("answer", "Read.")
    async with room.phone() as phone:
        await phone.start()
        await phone.say("canon check")
        await phone.stop()
    canon = CANON.read_text()
    assert room.model.requests and all(lib.system_text(r) == canon for r in room.model.requests)
    rows = room.rows("requests")
    assert rows[0]["model"] == DECIDER and {r["system_sha256"] for r in rows} == {sha256(CANON.read_bytes())}
