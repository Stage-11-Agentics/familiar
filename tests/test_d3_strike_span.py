"""(d3; the stack verifier at 775bcc24, 5a and N2) What an offer's span covers: a spoken ask's minute ends with the ask,
however far transcription lags; a line its end cuts goes whole; an ask the phone heard far ahead of its audio waits
for Atlas's line. Every line is made up."""
import time
from pathlib import Path

from test_d3_strike_inflight import a_live, run

from familiar import server, store
from familiar import strike as fstrike

ASK = "Hey Familiar, delete that."


def a_room(tmp_path: Path, stored_s: float) -> server.Live:
    """A session with a story, the ask at 50 to 55 s, a line said after it, and `stored_s` of audio stored (Atlas
    has the lines of the audio stored, no more)."""
    live = a_live(tmp_path)
    for i, (a, b, text) in enumerate([(0.0, 10.0, "The brass lamp crossed the river in a coat."),
                                      (50.0, 55.0, ASK), (56.0, 62.0, "Anyway, the ferry leaves at four.")]):
        if b > stored_s:
            continue
        live.session.append(store.TRANSCRIPT, {"type": "transcript", "id": f"t{i + 1}", "text": text, "final": True,
                                               "audio_start": a, "audio_end": b})
    live.next_sample = int(stored_s * 16000)
    return live


def offered(live: server.Live, back_from: float, ask_end: float) -> list[tuple[float, float]]:
    ask = fstrike.spoken(ASK)
    assert ask is not None
    run(live, lambda: live.offer_strike(ask, back_from, ask_end))
    return [(o["from"], o["to"]) for o in live.strike_offers.values()]


def test_a_spoken_asks_minute_ends_with_the_ask_however_much_audio_is_stored(tmp_path):
    # Atlas transcribed the ask with 70 s stored: the line said after it (56 to 62 s) is not offered
    assert offered(a_room(tmp_path, 70.0), 50.0, 55.0) == [(0.0, 55.0)]


def test_a_line_the_spans_end_cuts_goes_whole():
    lines = [{"audio_start": 40.0, "audio_end": 58.0}, {"audio_start": 10.0, "audio_end": 22.0}]
    assert fstrike.span(lines, 50.0, 55.0, 30.0) == (10.0, 58.0)


def test_an_ask_the_phone_heard_far_ahead_of_its_audio_offers_nothing_yet(tmp_path):
    # an upload backlog: 30 s stored, the phone's words of the ask at 50 to 55 s
    live = a_room(tmp_path, 30.0)
    assert offered(live, 50.0, 55.0) == []
    live.next_sample = int(70.0 * 16000)                  # its audio came; Atlas's line for it offers the minute
    assert offered(live, 50.0, 55.0) == [(0.0, 55.0)]


def test_an_ask_the_phone_heard_just_ahead_of_its_audio_is_offered(tmp_path):
    assert offered(a_room(tmp_path, 52.0), 50.0, 55.0) == [(0.0, 52.0)]


class Link:
    """A link as `take_strike` sees it: its device's address, and what it was sent."""

    def __init__(self, peer: str) -> None:
        self.peer, self.keep_wait, self.sent = peer, None, []

    async def send(self, msg: dict, *then: dict) -> bool:
        self.sent += [msg, *then]
        return True


def an_offer(tmp_path: Path, stored_s: float = 70.0) -> tuple[server.Live, Link, str]:
    """A session held by his phone, and the offer made to it for the ask at 50 to 55 s."""
    live, phone = a_room(tmp_path, stored_s), Link("100.64.0.7")
    live.attached(phone)
    assert offered(live, 50.0, 55.0) == [(0.0, 55.0)]
    [oid] = live.strike_offers
    return live, phone, oid


def test_an_offer_past_its_time_strikes_nothing_at_his_tap(tmp_path, monkeypatch):
    # (Atin, Sun Dec 6, 8:30 AM: "we don't want any data deletion without a UI confirmation") the key on his screen
    # lapses with the offer: a tap after `strike.OFFER_S` strikes nothing and says so
    monkeypatch.setattr(fstrike, "OFFER_S", 0.0)
    live, phone, oid = an_offer(tmp_path)
    before = (live.session.path / store.TRANSCRIPT).read_bytes()
    run(live, lambda: live.take_strike(phone, oid))
    assert live.strikes == [] and "strikes" not in live.meta
    assert (live.session.path / store.TRANSCRIPT).read_bytes() == before


def test_only_the_device_an_offer_was_made_to_strikes_with_it(tmp_path):
    # (Astra on 9ea22921, item 1) another allowed device watched the offer come, resumed the session and sent its id
    live, phone, oid = an_offer(tmp_path)
    other = Link("100.64.0.9")
    live.attached(other)
    run(live, lambda: live.take_strike(other, oid))
    assert live.strikes == [] and [m["type"] for m in other.sent] == ["error"]
    live.attached(phone)                                                  # his phone back: its tap strikes
    run(live, lambda: live.take_strike(phone, oid))
    assert live.strikes == [(0.0, 55.0)]


def test_a_line_typed_after_the_offer_stays_when_he_taps_though_no_audio_came_since(tmp_path):
    # (Astra on 9ea22921, item 2) paused once the ask was stored, he typed to CHAT, then tapped: with no audio since,
    # `ended` is the tap; the offer bounds it
    live, phone, oid = an_offer(tmp_path, stored_s=55.0)
    live.arrivals.append((time.time() - 30.0, 55 * 16000))
    time.sleep(0.01)                                                      # he reads the offer, types, then taps
    live.session.append(store.EVENTS, {"type": "event", "kind": "say", "id": "e9", "at": server.now_local(),
                                       "text": "Is the pier cafe open late?"})
    time.sleep(0.01)
    run(live, lambda: live.take_strike(phone, oid))
    assert live.strikes == [(0.0, 55.0)]
    assert [r.get("text") for r in live.session.rows(store.EVENTS) if r.get("kind") == "say"] == [
        "Is the pier cafe open late?"]
