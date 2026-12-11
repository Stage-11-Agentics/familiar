"""W16 Opus frames (Dec 3: on cellular the transcript fell up to 77 s behind): a phone that asks for `codec` `opus`
sends Opus frames, the server decodes each before anything is stored, and a phone that does not ask (0.8) sends PCM as
before."""
import asyncio
import json
import math
import struct
from array import array

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import opus, protocol, server

pytestmark = pytest.mark.skipif(not opus.available(), reason="libopus is not installed")

START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": 16000}


def voice(seconds: float, at: int = 0) -> bytes:
    """A voiced sound: a 140 Hz fundamental and its harmonics, swelling 3 times a second (sample `at` onward)."""
    out = array("h")
    for i in range(at, at + int(16000 * seconds)):
        t = i / 16000
        swell = 0.55 + 0.45 * math.sin(2 * math.pi * 3 * t)
        out.append(int(5000 * swell * sum(math.sin(2 * math.pi * 140 * k * t) / k for k in range(1, 6))))
    return out.tobytes()


def correlation(a: bytes, b: bytes, shift: int = 0) -> float:
    x, y = array("h", a), array("h", b)
    if shift > 0:
        x, y = x[shift:], y[:len(y) - shift]
    elif shift < 0:
        x, y = x[:shift], y[-shift:]
    sxy = sum(p * q for p, q in zip(x, y, strict=True))
    return sxy / math.sqrt(sum(p * p for p in x) * sum(q * q for q in y))


def test_a_frame_decodes_alone_to_its_samples_in_place():
    src = voice(0.5, at=8000)
    frame = opus.pack(123_456_789, src)
    assert len(frame) < len(src) / 5                      # 20 ms packets at libopus' voice rate: far under PCM
    first, pcm = opus.unpack(frame)
    assert first == 123_456_789 and len(pcm) == len(src)
    # In place: the decoded sound lines up with the source sample for sample, not a lead-in early or late.
    here = correlation(src, pcm)
    assert here > 0.8
    assert all(correlation(src, pcm, s) < here for s in (-opus.LOOKAHEAD, -40, 40, opus.LOOKAHEAD))


def test_frames_of_any_length_join_up():
    src = voice(1.0)
    cuts = [0, 1, 321, 3200, 3200 + 104, 9000, 16000]
    out = b""
    for a, b in zip(cuts, cuts[1:], strict=False):
        first, pcm = opus.unpack(opus.pack(a, src[2 * a:2 * b]))
        assert first == a and len(pcm) == 2 * (b - a)
        out += pcm
    assert len(out) == len(src) and correlation(src[640:], out[640:]) > 0.7


@pytest.mark.parametrize("damage, why", [
    (lambda f: f[:10], "shorter than its header"),
    (lambda f: f[:8] + struct.pack(">IH", 0, 104) + f[14:], "carries 0 samples"),
    (lambda f: f[:8] + struct.pack(">IH", opus.MAX_SAMPLES + 1, 104) + f[14:], "samples"),
    (lambda f: f[:8] + struct.pack(">IH", 3200, opus.MAX_SKIP + 1) + f[14:], "skip"),
    (lambda f: f[:8] + struct.pack(">IH", 16000 * 5, 104) + f[14:], "too few packets"),
    (lambda f: f[:8] + struct.pack(">IH", 4000, 104) + f[14:], "under its"),
    (lambda f: f + b"\x00", "ends inside a packet's length"),
    (lambda f: f + b"\x7f\xff", "wrong length"),
])
def test_a_malformed_frame_is_refused(damage, why):
    with pytest.raises(ValueError, match=why):
        opus.unpack(damage(opus.pack(0, voice(0.2))))


def test_the_codec_follows_what_was_asked_and_the_switch(monkeypatch):
    monkeypatch.delenv("FAMILIAR_OPUS", raising=False)
    assert opus.chosen("opus") == "opus"
    assert opus.chosen(None) == opus.chosen("pcm") == opus.chosen("flac") == opus.chosen(["opus"]) == "pcm"
    for off in ("off", "0", "false", " OFF "):
        monkeypatch.setenv("FAMILIAR_OPUS", off)
        assert opus.chosen("opus") == "pcm"
    monkeypatch.setenv("FAMILIAR_OPUS", "on")
    assert opus.chosen("opus") == "opus"


async def next_of(ws, type_, **match):
    while True:
        msg = await asyncio.wait_for(ws.receive_json(), 5)
        if msg.get("type") == type_ and all(msg.get(k) == v for k, v in match.items()):
            return msg


def stored(home, sid) -> bytes:
    (d,) = (home / "personal" / "sessions").glob(f"*/{sid}")
    return (d / "audio.pcm").read_bytes()


def test_an_opus_phone_and_a_pcm_phone(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    src = voice(2.0)

    async def scenario() -> tuple[str, str]:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json({**START, "codec": "opus", "start_id": "w16-a"})
            started = await next_of(phone, "started")
            assert started["codec"] == "opus"
            sid = started["session_id"]
            await phone.send_bytes(opus.pack(0, src[:2 * 16000]))
            await next_of(phone, "ack", samples=16000)
            # Past what the server holds: `need`, as for PCM; an overlap is trimmed to what is new.
            await phone.send_bytes(opus.pack(24000, src[2 * 24000:]))
            assert (await next_of(phone, "need"))["from_sample"] == 16000
            await phone.send_bytes(opus.pack(8000, src[2 * 8000:2 * 24000]))
            await next_of(phone, "ack", samples=24000)
            # A PCM frame on an Opus link is not taken as audio; the error says it was audio (review C2: the phone
            # sends PCM from then on, on a new link).
            await phone.send_bytes(protocol.pack_frame(24000, src[2 * 24000:2 * 24100]))
            refused = await next_of(phone, "error")
            assert refused["code"] == "bad_message" and refused["audio"] is True
            await phone.close()

            # The same session resumed on a new link that asks for Opus again: the rest goes as Opus.
            again = await client.ws_connect("/ws")
            await again.send_json({"type": "resume", "session_id": sid, "codec": "opus"})
            resumed = await next_of(again, "resumed")
            assert (resumed["codec"], resumed["next_sample"]) == ("opus", 24000)
            await again.send_bytes(opus.pack(24000, src[2 * 24000:]))
            await next_of(again, "ack", samples=32000)
            await again.send_json({"type": "stop"})
            await next_of(again, "stopped")
            await again.close()

            # A 0.8 phone asks for nothing: PCM, as before, and the answer says so.
            old = await client.ws_connect("/ws")
            await old.send_json(START)
            started = await next_of(old, "started")
            assert started["codec"] == "pcm"
            await old.send_bytes(protocol.pack_frame(0, src))
            await next_of(old, "ack", samples=32000)
            await old.send_json({"type": "stop"})
            await next_of(old, "stopped")
            await old.close()
            return sid, started["session_id"]

    opus_sid, pcm_sid = asyncio.run(scenario())
    kept = stored(tmp_path, opus_sid)
    assert len(kept) == len(src)                           # every sample once, at its index
    assert correlation(src[640:], kept[640:]) > 0.7        # the sound itself, decoded
    assert stored(tmp_path, pcm_sid) == src                # PCM untouched


def test_a_repeated_start_keeps_its_codec(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))

    async def scenario() -> None:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            first = await client.ws_connect("/ws")
            await first.send_json({**START, "codec": "opus", "start_id": "w16-b"})
            sid = (await next_of(first, "started"))["session_id"]
            await first.close()
            second = await client.ws_connect("/ws")
            await second.send_json({**START, "codec": "opus", "start_id": "w16-b"})
            started = await next_of(second, "started")
            assert (started["session_id"], started["codec"]) == (sid, "opus")
            await second.send_bytes(opus.pack(0, voice(0.5)))
            await next_of(second, "ack", samples=8000)
            await second.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("why", ["no libopus", "switched off"])
def test_without_opus_the_server_answers_pcm(tmp_path, monkeypatch, why):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    if why == "no libopus":
        monkeypatch.setattr(opus, "available", lambda: False)
    else:
        monkeypatch.setenv("FAMILIAR_OPUS", "off")

    async def scenario() -> None:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            phone = await client.ws_connect("/ws")
            await phone.send_json({**START, "codec": "opus"})
            assert (await next_of(phone, "started"))["codec"] == "pcm"
            await phone.send_bytes(protocol.pack_frame(0, voice(0.25)))
            await next_of(phone, "ack", samples=4000)
            await phone.close()

    asyncio.run(scenario())
    assert json.loads(next((tmp_path / "personal" / "sessions").glob("*/*/session.json")).read_text())
