"""(w16) The phone's words through the server in chosen orders: phone lines and Atlas's lines are put straight into a
session's Live (no audio, a listener that only records what reaches it), as the Merge Captain's verifier did on
fe95651 (PW4b, PW2b)."""
import asyncio
import json
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import server
from familiar import words as fw

START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": 16000}


class Heard:
    """A listener that keeps what reaches it."""
    last = None

    def __init__(self, info=None):
        self.helps: list = []
        Heard.last = self

    async def heard(self, line, t):
        return []

    async def said(self, text, t):
        return []

    async def tick(self, t):
        return []

    async def help(self, action, t):
        self.helps.append(action.question)
        return []

    async def direct(self, action, t):
        return []

    def forget(self, lines):
        pass


class Session:
    def __init__(self, live):
        self.live, self.fed = live, []
        put = live.lis_q.put_nowait

        def keep(item):
            self.fed.append(item)
            return put(item)
        live.lis_q.put_nowait = keep

    async def phone(self, text, start, end, said=None):
        await self.live.phone_words(fw.Words(text, start, end, said=said))

    async def atlas(self, text, start, end):
        await self.live.emit_line({"text": text, "audio_start": start, "audio_end": end, "final": True})

    def heard(self):
        return [a.get("text") for k, a in (x for x in self.fed if isinstance(x, tuple)) if k == "heard"]

    def rows(self, name):
        path = self.live.session.path / name
        return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []

    def left_out(self):
        return {str(i) for i in self.live.meta.get("afterglow_left_out") or []}


def run(tmp_path, monkeypatch, scenario, start=START) -> Session:
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setenv(fw.SWITCH, "on")
    out = {}

    async def go():
        hub = server.Hub(None, Heard)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(start)
            while (msg := await asyncio.wait_for(ws.receive_json(), 5))["type"] != "started":
                pass
            out["s"] = s = Session(hub.live[msg["session_id"]])
            await scenario(s)
            await asyncio.sleep(0.1)
            await ws.send_json({"type": "stop"})
            while (await asyncio.wait_for(ws.receive_json(), 5))["type"] != "stopped":
                pass
    asyncio.run(go())
    return out["s"]


# PW4b: room speech beside his key, by less than the two recognizers' cut apart, stays the room's

@pytest.mark.parametrize("room_start", [20.2, 19.8, 19.6])
def test_a_room_line_beside_his_key_stays_the_rooms(tmp_path, monkeypatch, room_start):
    async def scenario(s):
        await s.phone("the orchard has apples and pears", 14.0, 18.6)
        await s.phone("Mark that.", 18.9, 19.9)
        await s.phone("so the bees pollinate the whole orchard", 20.3, 25.0)
        await s.atlas("The orchard has apples and pears. Mark that.", 14.0, room_start)
        await s.atlas("So the bees pollinate the whole orchard, and the cider press is next door.", room_start, 30.0)
    s = run(tmp_path, monkeypatch, scenario)
    assert len(s.rows("marks.jsonl")) == 1
    assert "t2" not in s.left_out() and "t2" not in s.live.not_room


@pytest.mark.parametrize("overlap", [0.0, 0.1, 0.3])
def test_his_words_on_wifi_make_no_chain_of_his(tmp_path, monkeypatch, overlap):
    """Atlas's lines first: his app question, then the room's sentences, each phone line a little across the last."""
    async def scenario(s):
        await s.atlas("App question, how do I end a session?", 10.0, 13.0 + overlap)
        await s.phone("app question how do I end a session", 10.0, 12.9)
        await s.phone("so the bees pollinate the whole orchard", 13.05, 16.0)
        await s.atlas("So the bees pollinate the whole orchard. The cider press is next door.", 13.0 + overlap, 19.5)
        await s.phone("the cider press is next door", 16.1, 19.4)
        await s.phone("and we press it every october", 19.45, 22.0)
        await s.atlas("And we press it every October.", 19.5, 22.0)
    s = run(tmp_path, monkeypatch, scenario)
    assert Heard.last.helps == ["how do I end a session?"]
    assert "t2" not in s.left_out() and "t3" not in s.left_out()
    assert any("bees" in (t or "") for t in s.heard())


# PW2b: a label only Atlas wrote reads his words before it, never the phone's garbled copy of the label

@pytest.mark.parametrize("phone_end", [4.3, 4.5])
@pytest.mark.parametrize("label, garbled", [("Feedback item.", "feed back item"),
                                            ("That's a feedback item.", "thats a feed back item")])
def test_a_label_only_atlas_wrote_takes_his_words_before_it(tmp_path, monkeypatch, phone_end, label, garbled):
    async def scenario(s):
        await s.phone("the cards are too small to read", 0.2, 3.1)
        await s.atlas("The cards are too small to read.", 0.2, 3.0)
        await s.phone(garbled, 3.4, phone_end)
        await s.atlas(label, 3.4, 4.4)
    s = run(tmp_path, monkeypatch, scenario)
    assert [r["text"] for r in s.rows("feedback.jsonl")] == ["the cards are too small to read"]
    assert {"t1", "w1", "t2", "w2"} <= s.left_out()


@pytest.mark.parametrize("phone_end", [4.3, 4.5])
def test_an_app_question_only_atlas_wrote_asks_the_question_before_it(tmp_path, monkeypatch, phone_end):
    async def scenario(s):
        await s.phone("How do I end a session?", 0.2, 3.1)
        await s.atlas("How do I end a session?", 0.2, 3.0)
        await s.phone("apple question", 3.4, phone_end)
        await s.atlas("App question.", 3.4, 4.4)
    s = run(tmp_path, monkeypatch, scenario)
    assert Heard.last.helps == ["How do I end a session?"]
    assert {"t1", "w1", "t2", "w2"} <= s.left_out()


# (w15, the Merge Captain's reading, Dec 3 2:00 PM) Off the record: a dropped line keeps no words on disk, and the
# server checks his own pauses by the said clock too (`said_at` between an `ai_out` and the `ai_in` after it).

APPLES, BEES, CIDER = "the orchard has apples and pears", "she kept bees between the old rows", "we press cider"


async def tick() -> float:
    """A moment apart from the last (events are timed to the millisecond), and its wall seconds."""
    await asyncio.sleep(0.03)
    said = time.time()
    await asyncio.sleep(0.03)
    return said


def words_rows(s):
    return [r for r in s.rows("words.jsonl") if r["row"] == "words"]


def dropped_without_words(row) -> bool:
    return (row["taken"], row["why"]) == (False, "off_record") and "text" not in row \
        and {"id", "ref", "audio_start", "audio_end", "said_at", "at"} <= set(row)


def test_a_line_said_in_a_viewers_pause_keeps_no_words(tmp_path, monkeypatch):
    async def scenario(s):
        await s.live.go_out(viewer=True)
        inside = await tick()
        await s.live.come_in()
        await s.phone(APPLES, 1.0, 3.0, said=inside)
    s = run(tmp_path, monkeypatch, scenario)
    (row,) = words_rows(s)
    assert dropped_without_words(row) and APPLES not in s.heard()
    assert APPLES not in (s.live.session.path / "words.jsonl").read_text()


def test_a_line_said_in_his_own_pause_is_dropped_and_lines_either_side_are_taken(tmp_path, monkeypatch):
    async def scenario(s):
        before = await tick()
        await s.live.go_out()
        inside = await tick()
        await s.live.come_in()
        after = await tick()
        await s.phone(APPLES, 1.0, 3.0, said=before)
        await s.phone(BEES, 3.5, 6.0, said=inside)       # came on the record, said off it
        await s.phone(CIDER, 6.5, 8.0, said=after)
    s = run(tmp_path, monkeypatch, scenario)
    before, inside, after = words_rows(s)
    assert (before["text"], before["taken"], after["text"], after["taken"]) == (APPLES, True, CIDER, True)
    assert dropped_without_words(inside)
    assert s.heard() == [APPLES, CIDER] and s.rows("transcript.jsonl") == []
    assert BEES not in (s.live.session.path / "words.jsonl").read_text()


def test_a_line_held_off_the_record_and_said_in_his_pause_is_dropped_at_his_tap_back_on(tmp_path, monkeypatch):
    async def scenario(s):
        before = await tick()
        await s.live.go_out()
        inside = await tick()
        await s.phone(APPLES, 1.0, 3.0, said=before)     # said before his pause, came while he was off
        await s.phone(BEES, 3.5, 6.0, said=inside)
        assert s.rows("words.jsonl") == []                # held until his tap back on
        await s.live.come_in()                            # take_words, at BACK
    s = run(tmp_path, monkeypatch, scenario)
    before, inside = words_rows(s)
    assert (before["text"], before["taken"]) == (APPLES, True) and dropped_without_words(inside)
    assert s.heard() == [APPLES]
    assert BEES not in (s.live.session.path / "words.jsonl").read_text()


def test_a_line_held_off_the_record_at_the_stop_keeps_no_words(tmp_path, monkeypatch):
    async def scenario(s):
        await s.live.go_out()
        inside = await tick()
        await s.phone(BEES, 3.5, 6.0, said=inside)       # still off when the session stops
    s = run(tmp_path, monkeypatch, scenario)
    (row,) = words_rows(s)
    assert dropped_without_words(row) and s.heard() == []
    assert BEES not in (s.live.session.path / "words.jsonl").read_text()


# (w15 follow) The Merge Captain's probes on 1ac6b68 (Dec 3, 2:50 PM; verify-1ac6b687.md, item 3), as written: a
# phone clock off by seconds, or no `said_at`, never lets a line from a viewer's pause through.

SECRET = "the secret plan is under the oak"


def leaked(s):
    path = s.live.session.path / "words.jsonl"
    return (SECRET in (path.read_text() if path.exists() else "")) or SECRET in s.heard()


def test_probe_viewer_pause_phone_clock_3s_behind(tmp_path, monkeypatch):
    async def scenario(s):
        await s.live.go_out(viewer=True)
        inside = await tick()
        await s.phone(SECRET, 1.0, 3.0, said=inside - 3.0)   # said inside; phone clock 3 s behind
        await s.live.come_in()
    s = run(tmp_path, monkeypatch, scenario)
    print("ROWS", words_rows(s))
    assert not leaked(s)


def test_probe_viewer_pause_phone_clock_3s_ahead(tmp_path, monkeypatch):
    async def scenario(s):
        await s.live.go_out(viewer=True)
        inside = await tick()
        await s.phone(SECRET, 1.0, 3.0, said=inside + 3.0)   # said inside; phone clock 3 s ahead
        await s.live.come_in()
        await asyncio.sleep(0.05)
    s = run(tmp_path, monkeypatch, scenario)
    print("ROWS", words_rows(s))
    assert not leaked(s)


def test_probe_viewer_pause_no_said_at_slow_release(tmp_path, monkeypatch):
    async def scenario(s):
        await s.live.go_out(viewer=True)
        await tick()
        await s.phone(SECRET, 1.0, 3.0, said=None)            # no said_at, came inside the viewer's pause
        slow = s.live.desk_release

        async def later():
            await asyncio.sleep(1.2)                         # anything at BACK that takes over a second
            await slow()
        s.live.desk_release = later
        await s.live.come_in()
    s = run(tmp_path, monkeypatch, scenario)
    print("ROWS", words_rows(s))
    assert not leaked(s)


def test_probe_stop_while_viewer_pause_clock_behind(tmp_path, monkeypatch):
    async def scenario(s):
        await s.live.go_out(viewer=True)
        inside = await tick()
        await s.phone(SECRET, 1.0, 3.0, said=inside - 3.0)   # still out at the stop
    s = run(tmp_path, monkeypatch, scenario)
    print("ROWS", words_rows(s))
    assert not leaked(s)


def test_probe_own_pause_no_said_at_held_is_kept(tmp_path, monkeypatch):
    """Not a leak by design: the phone hears nothing in his own pause, so a held line is said outside it."""
    async def scenario(s):
        await s.live.go_out()
        await tick()
        await s.phone("we press cider", 1.0, 3.0, said=None)
        await s.live.come_in()
    s = run(tmp_path, monkeypatch, scenario)
    print("ROWS", words_rows(s))


def test_probe_unreadable_events_fail_closed(tmp_path, monkeypatch):
    async def scenario(s):
        def boom(name):
            raise OSError("unreadable")
        real = s.live.session.rows
        s.live.session.rows = lambda name: boom(name) if name == "events.jsonl" else real(name)
        s.live.out_walls = None
        await s.phone(SECRET, 1.0, 3.0, said=None)
        s.live.session.rows = real
    s = run(tmp_path, monkeypatch, scenario)
    print("ROWS", words_rows(s))
    assert not leaked(s)


# (w15 follow) No row that was not taken keeps its words, but `atlas` (on the record, and Atlas's line keeps them
# anyway); the audio-crossing check fails closed too; a pause is read from the moment its event is written.

def test_a_line_still_held_at_the_stop_keeps_no_words_whatever_its_why(tmp_path, monkeypatch):
    async def scenario(s):
        before = await tick()
        await s.live.go_out()
        await tick()
        await s.phone(APPLES, 1.0, 3.0, said=before)     # said on the record, came while off, never taken
    s = run(tmp_path, monkeypatch, scenario)
    (row,) = words_rows(s)
    assert (row["taken"], row["why"]) == (False, "stopped") and "text" not in row and s.heard() == []


def test_a_line_before_a_company_sessions_consent_keeps_no_words(tmp_path, monkeypatch):
    async def scenario(s):
        await s.phone(APPLES, 1.0, 3.0, said=time.time())
    s = run(tmp_path, monkeypatch, scenario, start={**START, "realm": "company"})
    (row,) = words_rows(s)
    assert (row["taken"], row["why"]) == (False, "consent") and "text" not in row and s.heard() == []


def test_events_unreadable_for_the_audio_check_fail_closed(tmp_path, monkeypatch):
    async def scenario(s):
        s.live.out_walls, s.live.off_spans = [], None    # the pauses read already; the audio's points not yet
        real = s.live.session.rows
        s.live.session.rows = lambda name: (_ for _ in ()).throw(OSError("unreadable")) if name == "events.jsonl" \
            else real(name)
        await s.phone(SECRET, 1.0, 3.0, said=time.time())
        s.live.session.rows = real
    s = run(tmp_path, monkeypatch, scenario)
    (row,) = words_rows(s)
    assert dropped_without_words(row) and not leaked(s)


def test_a_pause_counts_from_the_moment_its_event_is_written(tmp_path, monkeypatch):
    judged = []

    async def scenario(s):
        s.live.said_off(fw.Words(APPLES, 1.0, 3.0, said=time.time()))   # the pauses read: none yet
        publish = s.live.publish

        async def judging(msg):                           # a line judged while `ai_out` is still being sent
            if msg.get("kind") == "ai_out":
                judged.append(s.live.said_off(fw.Words(BEES, 3.5, 6.0, said=time.time())))
            return await publish(msg)
        s.live.publish = judging
        await s.live.go_out()
        await s.live.come_in()
    run(tmp_path, monkeypatch, scenario)
    assert judged == [True]
