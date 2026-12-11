"""W18: the conversation digest (familiar.conversations). Synthetic conversations only; no model, no network."""
import asyncio
import contextlib
import datetime as dt
import json
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import conversations as C
from familiar import engines, server
from familiar import ledger as fledger
from familiar.listener import Answer
from familiar.store import read_jsonl

DAY = "2026-12-04"
T0 = dt.datetime(2026, 12, 4, 18, 0, 0, tzinfo=dt.timezone(dt.timedelta(hours=-8)))
PEOPLE = {"people": [
    {"name": "Wren Ito", "slug": "wren-ito", "one_line": "Builds memory tools for agents."},
    {"name": "Lowell Thorne", "slug": "lowell-thorne", "kind": "attendee"},
    {"name": "Priya Shah", "slug": "priya-shah", "one_line": "Runs a lab on verifiers."},
]}
LINES = [
    (0, "Hi, I'm Wren Ito, I build memory tools for agents."),
    (20, "Atin here, I run a fleet of agents across a few machines and they keep notes for each other."),
    (40, "I'll send you the paper on agent memory tonight, it covers exactly that."),
    (60, "That would be great, and I can show you the swarm board tomorrow morning at breakfast."),
    (600, "App question: how do I change the voice?"),
    (900, "Lowell, let's find each other at lunch tomorrow and trade notes."),
    (920, "Sounds good, I am here for the whole weekend and leaving on Monday morning."),
]
REPLY = {"conversations": [
    {"kind": "conversation", "from": "18:00:00", "to": "18:01:00",
     "people": [{"name": "Wren Ito", "said": True, "listed": "Wren Ito"}, {"name": "Atin", "said": True}],
     "unnamed": 0, "about": "Memory tools for agents, and his fleet's shared notes.",
     "follow_ups": [{"owner": "them", "person": "Wren", "what": "send Atin the paper on agent memory",
                     "quote": "I'll send you the paper on agent memory tonight"},
                    {"owner": "atin", "person": "Wren", "what": "show Wren the swarm board at breakfast",
                     "quote": "I can show you the swarm board over coffee"}]},
    {"kind": "conversation", "from": "18:15:00", "to": "18:15:20",
     "people": [{"name": "Lowell", "said": True, "listed": "Lowell Thorne"}, {"name": "Sam", "said": False}],
     "unnamed": 1, "about": "Plans for the week.",
     "follow_ups": [{"owner": "both", "person": "Lowell", "what": "trade notes at lunch tomorrow",
                     "quote": "let's find each other at lunch tomorrow"}]},
]}


class Backend:
    model = "claude-opus-5-5"

    def __init__(self, text, ok=True):
        self.text, self.ok, self.calls = text, ok, []

    def call(self, request, within=None):
        self.calls.append(request)
        if isinstance(self.text, Exception):
            raise self.text
        return Answer(self.ok, text=self.text, usage={"input_tokens": 1000, "output_tokens": 500},
                      reason=None if self.ok else "network")


@pytest.fixture
def home(monkeypatch, tmp_path):
    h = tmp_path / "home"
    people = tmp_path / "people.json"
    people.write_text(json.dumps(PEOPLE))
    monkeypatch.setenv("FAMILIAR_HOME", str(h))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(people))
    monkeypatch.delenv("FAMILIAR_SELF", raising=False)
    return h


def at(seconds: float) -> str:
    return (T0 + dt.timedelta(seconds=seconds)).isoformat(timespec="milliseconds")


def session(home, sid="20261204-180000-aaaaaa", lines=LINES, stopped=None, events=()):
    d = home / "personal" / "sessions" / DAY / sid
    d.mkdir(parents=True)
    (d / "session.json").write_text(json.dumps({
        "session_id": sid, "realm": "personal", "agent": "gregorovich", "canon": "private", "mode": "casual",
        "input": "file", "sample_rate": 16000, "started_at": at(-60), "stopped_at": stopped}))
    with open(d / "transcript.jsonl", "w") as f:
        for i, (s, text) in enumerate(lines):
            f.write(json.dumps({"type": "transcript", "id": f"t{i}", "text": text, "final": True,
                                "audio_start": s, "audio_end": s + 5, "emitted_at": at(s)}) + "\n")
    with open(d / "events.jsonl", "w") as f:
        for e in events:
            f.write(json.dumps(e) + "\n")
    (d / "cards.jsonl").write_text(json.dumps({"type": "card", "id": "c1", "kind": "fact", "text": "A fact card.",
                                               "emitted_at": at(30)}) + "\n")
    (d / "requests.jsonl").touch()
    return d


def people():
    from familiar import people as fpeople
    return fpeople.from_env()


def test_a_digest_keeps_the_room_matches_people_and_checks_each_follow_up(home):
    d = session(home)
    w = C.read_window(d, None, at(1000))
    said = [C._said(t) for _, t in w.lines]
    assert said[0].startswith("Hi, I'm Wren Ito") and not any("App question" in s for s in said)   # his, to the app
    assert not any("A fact card" in t for _, t, _ in w.entries)          # the agent's cards are not conversation
    backend = Backend(json.dumps(REPLY))
    written = C.compose(d, C.END, at(1000), C.Settings(), backend, people())
    turn = backend.calls[0]["messages"][-1]["content"]
    turn = turn if isinstance(turn, str) else "".join(b.get("text", "") for b in turn)
    assert "<familiar_conversations>" in turn and "- Wren Ito: Builds memory tools" in turn
    assert "Attendees: Lowell Thorne" in turn and "App question" not in turn
    r = written.record
    first, second = r["conversations"]
    assert first["from"].startswith(f"{DAY}T18:00:00") and second["to"].startswith(f"{DAY}T18:15:20")
    assert [(p["name"], p["file"], p["unsure"]) for p in first["people"]] == [("Wren Ito", True, False)]   # no Atin
    assert [(p["name"], p["unsure"]) for p in second["people"]] == [("Lowell Thorne", True), ("Sam", True)]
    assert [f["heard"] for f in first["follow_ups"]] == [True, False]   # the second's quote was never said
    assert first["follow_ups"][0]["slug"] == "wren-ito"
    assert r["card_id"] == f"digest-{d.name}-1" and len(r["text"].split()) < C.CARD_WORDS
    assert "with Wren Ito, Lowell" in r["text"] and "Thorne" not in r["text"] and "Sam" not in r["text"]  # w22
    more = r["more"]
    assert "6:00 to 6:15 PM" in more and "Follow-up. Wren: send Atin the paper on agent memory." in more
    assert "Possible follow-up. You: show Wren the swarm board at breakfast." in more and "2 unnamed" in more
    assert "unsure" not in r["text"] + more
    C.keep(d, written)
    assert C.digests(d)[0]["n"] == 1 and C.last_upto(d) == at(1000)
    md = (d / C.MD).read_text()
    assert "### 6:00 to 6:01 PM, with Wren Ito" in md and "Lowell Thorne (unsure), Sam (unsure)" in md
    row = read_jsonl(d / "requests.jsonl")[0]
    assert row["trigger"] == "digest" and row["card_id"] == r["card_id"] and row["usd"] > 0


def test_few_words_make_no_request_and_a_reply_that_is_not_json_fails(home):
    d = session(home, lines=[(0, "Hello there.")])
    backend = Backend(json.dumps(REPLY))
    w = C.compose(d, C.INTERVAL, at(100), C.Settings(), backend, people())
    assert w.record["skipped"] == "few_words" and w.request is None and backend.calls == []
    assert w.record["upto"] is None                     # an interval's few words wait for the next digest
    d2 = session(home, sid="20261204-180000-bbbbbb")
    with pytest.raises(C.Failed) as e:
        C.compose(d2, C.END, at(1000), C.Settings(), Backend("I could not say."), people())
    assert str(e.value) == "not_json" and e.value.request["ok"] is False


def test_under_the_chatham_house_rule_a_line_is_marked_and_names_no_one(home, monkeypatch):
    d = session(home)
    monkeypatch.setattr(C, "chatham_at", lambda folder: {at(900), at(920)})    # Lowell's lines, under the rule
    backend = Backend(json.dumps(REPLY))
    r = C.compose(d, C.END, at(1000), C.Settings(), backend, people()).record
    turn = backend.calls[0]["messages"][-1]["content"]
    turn = turn if isinstance(turn, str) else "".join(b.get("text", "") for b in turn)
    assert "[18:15:00] [chatham] Lowell, let's find" in turn and "[18:00:00] Hi, I'm Wren Ito" in turn
    first, second = r["conversations"]
    assert [p["name"] for p in first["people"]] == ["Wren Ito"] and second["people"] == []   # named only under it
    assert [(f["person"], f["slug"], f["heard"]) for f in second["follow_ups"]] == [("", None, True)]   # unattributed
    monkeypatch.setattr(C, "chatham_at", lambda folder: None)                   # not known: no one is named
    r = C.compose(d, C.END, at(1000), C.Settings(), Backend(json.dumps(REPLY)), people()).record
    assert all(c["people"] == [] for c in r["conversations"])


def test_the_follow_ups_reach_promises_and_the_people_reach_met_without_twins(home):
    d = session(home)
    C.keep(d, C.compose(d, C.END, at(1000), C.Settings(), Backend(json.dumps(REPLY)), people()))
    (d / fledger.PROMISES_FILE).write_text(json.dumps({   # the ledger heard Wren's promise too
        "key": f"{d.name}/1", "when": at(40), "day": DAY, "session_id": d.name, "person": "Wren Ito",
        "slug": "wren-ito", "owner": "them", "what": "send Atin the paper on agent memory",
        "quote": "I'll send you the paper on agent memory tonight", "card_id": "c9", "held": None}) + "\n")
    rows = fledger.promise_rows(home, "personal")
    assert [(r["source"], r["owner"], r["what"]) for r in rows] == [
        ("heard", "them", "send Atin the paper on agent memory"),
        ("digest", "atin", "trade notes at lunch tomorrow")]    # the twin left out, the unheard quote too
    assert rows[1]["key"] == f"{d.name}/digest-1-2-1" and rows[1]["person"] == "Lowell"
    met = fledger.met_rows(home, "personal")
    assert [(m["name"], m["source"]) for m in met] == [("Wren Ito", "digest")]   # Lowell and Sam were unsure
    (d / fledger.MET_FILE).write_text(json.dumps({"when": at(0), "day": DAY, "name": "Wren Ito",
                                                  "slug": "wren-ito", "file": True, "does": "builds"}) + "\n")
    assert [m.get("source") for m in fledger.met_rows(home, "personal")] == [None]   # met already: once
    other = session(home, sid="20261204-180000-dddddd")
    said = [{"name": n, "slug": n.lower().replace(" ", "-"), "said": True, "unsure": False, "file": False}
            for n in ("Sam", "Noor Haddad")]
    (other / C.FILE).write_text(json.dumps({"row": "digest", "n": 1, "at": at(100), "since": None, "upto": at(1000),
                                            "conversations": [
        {"kind": "conversation", "from": at(0), "people": said, "about": "", "follow_ups": []}]}) + "\n")
    assert [m["name"] for m in C.met_rows(other, "personal", None, set())] == ["Noor Haddad"]   # no Sam: every Sam


def test_the_clock_writes_an_end_once_tries_a_failure_again_and_leaves_a_server_close_alone(home, monkeypatch):
    now = T0 + dt.timedelta(minutes=30)
    ended = session(home, stopped=at(1000), events=[{"kind": "stopped", "at": at(1000)}])
    closed = session(home, sid="20261204-180000-cccccc", stopped=at(1000),
                     events=[{"kind": "stopped", "at": at(1000), "reason": "producer never returned"}])

    class Hub:
        live = {}

    backend = Backend(RuntimeError("overloaded"))
    clock = C.DigestClock(Hub(), C.Settings(), backend_factory=lambda: backend, now=lambda: now)
    job = clock.due()
    assert job is not None and job.folder == ended and job.reason == C.END
    assert all(j.folder != closed for j in clock.ended_jobs(now))      # it reopens when its phone returns
    for n in range(C.ATTEMPTS):
        clock.next_try.clear()
        asyncio.run(clock.write(clock.due()))
        assert len(C.digests(ended)) == (1 if n == C.ATTEMPTS - 1 else 0)
    assert C.digests(ended)[0]["ok"] is False and clock.due() is None   # given up, said so, never asked again
    late = T0 + dt.timedelta(hours=5)
    assert C.DigestClock(Hub(), C.Settings(), now=lambda: late).ended_jobs(late) == []   # too long ago


START = {"type": "start", "realm": "personal", "agent": "gregorovich", "input": "file", "sample_rate": 16000}


async def until(ws, seen, pred, timeout=5.0):
    async def go():
        while True:
            msg = await ws.receive_json()
            seen.append(msg)
            if pred(msg):
                return msg
    return await asyncio.wait_for(go(), timeout)


def heard(live, lines):
    """Lines as the transcriber writes them, said now."""
    for i, text in enumerate(lines):
        live.session.append("transcript.jsonl", {"type": "transcript", "id": f"x{time.monotonic_ns()}-{i}",
                                                 "text": text, "final": True, "audio_start": i, "audio_end": i + 1,
                                                 "emitted_at": dt.datetime.now().astimezone().isoformat(
                                                     timespec="milliseconds")})


async def settle(clock):
    """The clock's looks, with the settle waited out."""
    await clock.maybe_show()
    for sid in list(clock.spell):
        producer, _ = clock.spell[sid]
        clock.spell[sid] = (producer, time.monotonic() - C.SETTLE - 1)
    await clock.maybe_show()


def test_on_a_real_server_the_card_shows_more_answers_from_it_and_the_end_shows_at_the_next_start(home, tmp_path):
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": []}))
    hub = server.Hub(lambda rate: engines.ScriptStt(ref, rate), None)
    clock = C.DigestClock(hub, C.Settings(every_s=0.2, model=C.FAKE))
    clock.lag = 0                                         # the lines just heard are the interval's (180 s live,
    clock.hold = 0                                        # and audio 132 s behind the newest)

    async def go():
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            await until(ws, seen, lambda m: m["type"] == "started")
            live = next(iter(hub.live.values()))
            heard(live, ["Hi, I'm Wren Ito, and I build memory tools for agents that keep their notes.",
                         "I'll send you the paper on agent memory tonight, it covers what your fleet does.",
                         "Thank you, that would help a lot with the notes my agents keep for each other."])
            await asyncio.sleep(0.3)
            await clock.step()                            # the interval has passed: one digest
            await clock.writing
            await settle(clock)
            got = await until(ws, seen, lambda m: m["type"] == "card" and m["kind"] == "remember")
            assert got[C.CARD_KEY]["reason"] == C.INTERVAL and "Wren Ito" in got["text"]
            assert "You: send you the paper on agent memory tonight" in got["text"]
            await ws.send_json({"type": "more", "id": got["id"]})
            more = await until(ws, seen, lambda m: m["type"] == "more")
            assert more["text"] == C.digests(live.session.path)[0]["more"] and "fake digest 1" in more["text"]
            await ws.send_json({"type": "rendered", "id": got["id"]})
            await ws.send_json({"type": "react", "target_id": got["id"], "verdict": "like"})
            await asyncio.sleep(0.2)
            assert got["id"] in live.digest_ids
            assert [r["row"] for r in C.rows(live.session.path)] == ["digest", "shown"]
            await settle(clock)                           # shown once: never again
            assert len([m for m in seen if m.get("kind") == "remember"]) == 1
            first = live.session.path
            heard(live, ["Later on, I'm Priya Shah, and I run a lab that works on verifiers for training runs.",
                         "I'll introduce you to my cofounder next week, she wants to see the swarm board too.",
                         "Wonderful, we can all meet on Saturday after the morning talks and look at it together."])
            await ws.send_json({"type": "stop"})
            await until(ws, seen, lambda m: m["type"] == "stopped")
            clock.s = C.Settings(every_s=3600, model=C.FAKE)
            await clock.step()                            # the End, from the files
            await clock.writing
            end = C.digests(first)[-1]
            assert end["reason"] == C.END and [p["name"] for p in end["conversations"][0]["people"]] == ["Priya Shah"]
            await ws.close()
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)                     # the next Start
            seen = []
            await until(ws, seen, lambda m: m["type"] == "started")
            await settle(clock)
            card = await until(ws, seen, lambda m: m["type"] == "card" and m["kind"] == "remember")
            assert card["id"] == end["card_id"] and card[C.CARD_KEY]["session_id"] == first.name
            await ws.send_json({"type": "stop"})
            with contextlib.suppress(asyncio.TimeoutError):
                await until(ws, seen, lambda m: m["type"] == "stopped")
        await clock.stop()

    asyncio.run(go())


# --- the Merge Captain's review of 09a42f18 ------------------------------------------------------------------------

ROOM = [
    (0, "Hi, I'm Wren Ito, I build memory tools for agents that keep their notes in shared files."),
    (10, "I'll send you the paper on agent memory tonight, it covers what your fleet does with its notes."),
    (20, "Thank you, that would help a lot with the notes my agents keep for each other every day."),
]
QUESTION = (200, "How do I end a session without losing the recording?")
LATER = [(300, "Let's meet for breakfast tomorrow at eight by the coffee cart near the main hall, all right?"),
         (310, "Perfect, see you at breakfast then, and I will bring the swarm board on my laptop to show you.")]
NEXT = [(600, "The afternoon panel argued that agents should keep a ledger of every promise they make to people."),
        (610, "I liked the part about expiring claims, a stalled agent should never block everyone behind it."),
        (620, "We should try that on the board next week, with a claim that lapses after ten minutes or so.")]


def label(d, text, audio_start, emitted):
    """A line the transcriber writes late: the phone's backlog after a dropout."""
    with open(d / "transcript.jsonl", "a") as f:
        f.write(json.dumps({"type": "transcript", "id": f"late{audio_start}", "text": text, "final": True,
                            "audio_start": audio_start, "audio_end": audio_start + 2, "emitted_at": emitted}) + "\n")


def said_to(backend):
    turn = backend.calls[-1]["messages"][-1]["content"]
    return turn if isinstance(turn, str) else "".join(b.get("text", "") for b in turn)


def test_an_interval_reads_a_line_only_once_a_label_that_comes_late_has_had_its_time(home):
    d = session(home, lines=ROOM + [QUESTION])
    backend = Backend(json.dumps({"conversations": []}))
    # 190 s after the question was transcribed: past the wall clock's 180 s, but its audio is the newest heard
    w = C.compose(d, C.INTERVAL, at(QUESTION[0] + 190 - C.LAG), C.Settings(), backend, people())
    assert "end a session" not in said_to(backend) and "Wren Ito" in said_to(backend)
    assert w.record["upto"] == at(20)                             # the rest is the next digest's
    C.keep(d, w)
    label(d, "App question.", QUESTION[0] + 6, at(QUESTION[0] + 250))   # said 1 s after it, here 250 s later
    with open(d / "transcript.jsonl", "a") as f:                  # and the room goes on
        for s, text in LATER + NEXT:
            f.write(json.dumps({"type": "transcript", "id": f"r{s}", "text": text, "final": True,
                                "audio_start": s, "audio_end": s + 5, "emitted_at": at(s + 200)}) + "\n")
    C.compose(d, C.END, at(1000), C.Settings(), backend, people())
    assert len(backend.calls) == 2
    assert "end a session" not in said_to(backend) and "breakfast tomorrow" in said_to(backend)


REPLY_B = {"conversations": [
    {"kind": "conversation", "from": "18:00:00", "to": "18:00:20", "people": [{"name": "Wren Ito", "said": True}],
     "unnamed": 0, "about": "Memory tools for agents.",
     "follow_ups": [{"owner": "them", "person": "Wren", "what": "send Atin the paper on agent memory",
                     "quote": "I'll send you the paper on agent memory tonight"}]},
    {"kind": "conversation", "from": "18:03:20", "to": "18:03:20", "people": [], "unnamed": 0,
     "about": "How to end a session without losing the recording.",
     "follow_ups": [{"owner": "atin", "person": "", "what": "find out how to end a session",
                     "quote": "How do I end a session without losing the recording"}]},
    {"kind": "conversation", "from": "18:05:00", "to": "18:05:10", "people": [{"name": "Wren", "said": False}],
     "unnamed": 0, "about": "Breakfast plans.",
     "follow_ups": [{"owner": "both", "person": "Wren", "what": "meet at breakfast by the coffee cart",
                     "quote": "Let's meet for breakfast tomorrow at eight"}]},
]}


def test_what_his_words_to_the_app_claim_after_a_digest_leaves_more_earlier_and_promises(home):
    d = session(home, lines=ROOM + [QUESTION] + LATER + NEXT)
    w = C.compose(d, C.END, at(400), C.Settings(), Backend(json.dumps(REPLY_B)), people())   # an End, then its phone
    C.keep(d, w)                                                                            # came back with the rest
    assert "end a session" in w.record["more"]
    label(d, "App question.", QUESTION[0] + 6, at(700))
    promised = fledger.promise_rows(home, "personal")
    assert [r["what"] for r in promised] == ["send Atin the paper on agent memory",
                                             "meet at breakfast by the coffee cart"]   # not the claimed one's
    assert promised[1]["key"] == f"{d.name}/digest-1-3-1"         # its place as written, whatever went
    assert "end a session" not in C.markdown(d)
    backend = Backend(json.dumps({"conversations": []}))
    C.compose(d, C.HAND, at(900), C.Settings(), backend, people())
    earlier = said_to(backend).split("<earlier>", 1)[1].split("</earlier>", 1)[0]
    assert "Wren Ito" in earlier and "end a session" not in earlier and "Memory tools" not in earlier   # no about
    view = C.views(d)[0]
    assert [c["about"] for c in view["conversations"]] == ["Memory tools for agents.", "Breakfast plans."]
    assert "end a session" not in view["more"]
    text, why = C.more_now({"session_id": d.name}, w.record["card_id"])                   # MORE, as the server asks
    tapped = C.views(d, now=C._now())[0]["more"]                  # the fixture's day is long past: MORE opens with when
    assert why is None and text == tapped and tapped.endswith(view["more"].split(".", 1)[1]) \
        and "Breakfast plans." in text


SAMS = {"people": [{"name": "Sam Lee", "slug": "sam-lee"}, {"name": "Sam Chen", "slug": "sam-chen"}]}
SAM_LINES = [
    (0, "Hi, I'm Sam Chen, and this is Sam Lee, we both work on benchmarks for agent memory at the lab."),
    (10, "I'll send you the benchmark results tonight, they are nearly done."),
    (20, "And I'll send you the benchmark results from our older runs as well."),
    (30, "I'll send the benchmark code too, once it is cleaned up for other people."),
    (40, "Great, I'll send Sam the paper and the slides right after the talk."),
]
SAM_REPLY = {"conversations": [{
    "kind": "conversation", "from": "18:00:00", "to": "18:00:40", "unnamed": 0, "about": "Benchmarks.",
    "people": [{"name": "Sam Lee", "said": True}, {"name": "Sam Chen", "said": True}],
    "follow_ups": [
        {"owner": "them", "person": "Sam Chen", "what": "send benchmark results",
         "quote": "I'll send you the benchmark results tonight"},
        {"owner": "them", "person": "Sam Lee", "what": "send benchmark results",
         "quote": "I'll send you the benchmark results from our older runs"},
        {"owner": "them", "person": "Sam Chen", "what": "send benchmark code", "quote": "I'll send the benchmark code"},
        {"owner": "atin", "person": "Sam", "what": "send Sam the paper", "quote": "I'll send Sam the paper"},
        {"owner": "atin", "person": "Sam", "what": "send Sam the slides",
         "quote": "I'll send Sam the paper and the slides"},
    ]}]}


def test_a_first_name_two_people_share_is_unsure_and_promises_never_merge_people_or_obligations(home, tmp_path,
                                                                                                  monkeypatch):
    sams = tmp_path / "sams.json"
    sams.write_text(json.dumps(SAMS))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(sams))
    d = session(home, lines=SAM_LINES)
    w = C.compose(d, C.END, at(100), C.Settings(), Backend(json.dumps(SAM_REPLY)), people())
    follows = w.record["conversations"][0]["follow_ups"]
    assert [(f["slug"], f.get("unsure")) for f in follows] == [("sam-chen", False), ("sam-lee", False),
                                                                ("sam-chen", False), (None, True), (None, True)]
    assert "Sam: send Sam the paper" not in w.record["more"]             # his own: "You: ..."
    assert "You: send Sam the paper." in w.record["more"]
    C.keep(d, w)
    assert "You: send Sam the paper (unsure)." in (d / C.MD).read_text()
    rows = [(r["slug"], r["what"]) for r in fledger.promise_rows(home, "personal")]
    assert rows == [("sam-chen", "send benchmark results"), ("sam-lee", "send benchmark results"),
                    ("sam-chen", "send benchmark code"), (None, "send Sam the paper"), (None, "send Sam the slides")]


def test_two_writers_never_share_a_number_and_the_cursor_never_moves_back(home):
    import fcntl
    import threading
    d = session(home)
    late = C.compose(d, C.HAND, at(1000), C.Settings(), Backend(json.dumps(REPLY)), people())
    early = C.compose(d, C.HAND, at(500), C.Settings(), Backend(json.dumps(REPLY)), people())
    assert late.record["n"] == early.record["n"] == 1             # both read the same state
    C.keep(d, late)
    C.keep(d, early)                                              # the older pass finishes last
    assert [(r["n"], r["card_id"]) for r in C.digests(d)] == [(1, f"digest-{d.name}-1"), (2, f"digest-{d.name}-2")]
    assert read_jsonl(d / "requests.jsonl")[-1]["card_id"] == f"digest-{d.name}-2"
    assert C.last_upto(d) == at(1000)                             # never back to at(500)
    third = C.compose(d, C.HAND, at(1000), C.Settings(), Backend(json.dumps(REPLY)), people())
    with open(d / C.FILE, "a") as f:                              # another writer holds the lock
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        t = threading.Thread(target=C.keep, args=(d, third))
        t.start()
        time.sleep(0.3)
        waited = len(C.digests(d))
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    t.join(5)
    assert waited == 2 and [r["n"] for r in C.digests(d)] == [1, 2, 3]   # it waited, then took the next number


def test_a_row_torn_by_a_crash_never_swallows_the_next(home):
    d = session(home)
    (d / C.FILE).write_text('{"row": "digest", "n": 1, "at": "2026-12-04T18:')   # no line break: a crash mid-write
    written = C.compose(d, C.END, at(1000), C.Settings(), Backend(json.dumps(REPLY)), people())
    C.keep(d, written)
    assert [r["card_id"] for r in C.digests(d)] == [written.record["card_id"]]


class Live:
    """A live session as the clock reads one."""

    def __init__(self, folder, producer=None):
        self.session = type("S", (), {"path": folder})()
        self.sid, self.realm, self.meta = folder.name, "personal", {"started_at": at(-60)}
        self.stopped = self.stopping = self.ai_out = False
        self.producer = producer
        self.held_sent, self.digest_ids, self.emitted, self.more_answers = set(), set(), {}, {}
        self.spend, self.sent = 0.0, []

    async def broadcast_status(self):
        pass

    async def show_night(self, msg, ready, drawn=None):
        self.sent.append(msg)
        return True


def hub_of(*lives):
    return type("Hub", (), {"live": {live.sid: live for live in lives}})()


def test_an_interval_given_up_tries_once_more_then_moves_past_and_every_attempt_is_a_request_row(home, monkeypatch):
    d = session(home)
    clock_at = [T0 + dt.timedelta(minutes=100)]
    monkeypatch.setattr(C, "now_local", lambda: clock_at[0].isoformat(timespec="milliseconds"))
    backend = Backend("I could not say.")                         # paid for, and not JSON
    clock = C.DigestClock(hub_of(Live(d)), C.Settings(), backend_factory=lambda: backend, now=lambda: clock_at[0])
    for _ in range(C.ATTEMPTS):
        clock.next_try.clear()
        asyncio.run(clock.write(clock.due()))
    paid = [r for r in read_jsonl(d / "requests.jsonl") if r["trigger"] == "digest"]
    assert len(paid) == C.ATTEMPTS and all(r["usd"] > 0 and r["ok"] is False for r in paid)   # every attempt
    assert [(r["ok"], r["upto"], r.get("moved")) for r in C.digests(d)] == [(False, None, False)]   # its lines wait
    assert clock.due() is None                                    # until the next interval
    clock_at[0] += dt.timedelta(minutes=91)
    asyncio.run(clock.write(clock.due()))                         # one more try, with what was heard since
    assert len(backend.calls) == C.ATTEMPTS + 1
    second = C.digests(d)[-1]
    assert second["ok"] is False and second.get("moved") is True and second["upto"] == at(60)   # moved past
    assert C.last_upto(d) == at(60) and clock.due() is None
    assert len([r for r in read_jsonl(d / "requests.jsonl") if r["trigger"] == "digest"]) == C.ATTEMPTS + 1


def test_the_clock_lets_an_ended_session_go_and_offers_no_card_a_day_old(home):
    d = session(home)
    live = Live(d, producer=object())
    clock = C.DigestClock(hub_of(live), C.Settings(), now=lambda: T0 + dt.timedelta(hours=30))
    clock.spell[live.sid] = (live.producer, time.monotonic() - C.SETTLE - 1)
    clock.msgs[("digest-x-1", live.sid)] = {"id": "digest-x-1"}
    old = {"row": "digest", "n": 1, "at": at(0), "card_id": f"digest-{d.name}-1", "text": "A card.", "more": "More.",
           "conversations": [{"from": at(0), "to": at(10), "follow_ups": []}], "session_id": d.name, "reason": "end"}
    clock.pending[old["card_id"]] = (d, old)                     # an End's card, written 30 hours ago
    asyncio.run(clock.maybe_show())
    assert live.sent == [] and clock.pending == {}                # offered no longer; it stays in the files
    live.stopped = True                                           # End
    asyncio.run(clock.maybe_show())
    assert clock.spell == {} and clock.msgs == {}                 # nothing of the session is held


# --- the Merge Captain's review of 5c5b350d ------------------------------------------------------------------------

TWINS_PEOPLE = {"people": [
    {"name": "Priya Halloran", "slug": "priya-halloran", "kind": "speaker", "one_line": "Builds robot hands."},
    {"name": "Jonah Feld", "slug": "jonah-feld", "kind": "attendee"},
]}
TWINS_LINES = [   # the car's own synthetic afternoon (checks/w18_conversations.py), three of its conversations
    (0, "Hi, sorry to jump in, I'm Priya Halloran, I saw you at the morning session."),
    (60, "That is close to what we do with the knots. I'll send you the link to our dataset tonight, it's public now."),
    (74, "Amazing. And I'll write up how the notes work and send it to you by Sunday."),
    (84, "Perfect, my email is on the conference site. Let's talk again after the closing panel."),
    (900, "Is this seat taken? I'm Tomasz Wierzbicki, I make tools for choirs that rehearse remotely."),
    (960, "Yes, a swarm board. We should get coffee tomorrow at nine before the first talk and I'll show you."),
    (972, "Yes, and I'll bring the prototype headset so you can hear the drift yourself."),
    (1800, "Jonah Feld, good to finally meet you in person after all those emails."),
    (1852, "I do, Maya runs their audio team. I'll introduce you to her by email tonight."),
    (1862, "That would mean a lot, thank you. I can send you a sample of ten recordings to try."),
    (1874, "Please do, I'll run them through what we have and tell you what it hears."),
]
# What the ledger heard and what the digest wrote of the same afternoon with the real models (the verifier's
# zz_verify_dedupe.py on 5c5b350d): four of the ledger's five promises came back from the digest in other words.
TWINS_LEDGER = [   # (seconds, person, slug, owner, what, quote)
    (60, "Priya Halloran", "priya-halloran", "them",
     "Priya Halloran will send you the link to her public dataset tonight",
     "I'll send you the link to our dataset tonight, it's public now."),
    (74, "Priya", "priya-halloran", "atin", "write up how the agent notes work and send it to Priya by Sunday",
     "And I'll write up how the notes work and send it to you by Sunday."),
    (960, "Tomasz Wierzbicki", "met-tomasz-wierzbicki", "atin",
     "coffee with Tomasz tomorrow at nine to show him the swarm board",
     "We should get coffee tomorrow at nine before the first talk and I'll show you."),
    (1852, "Jonah", None, "atin", "introduce Jonah Feld to Maya at the city sound library by email tonight",
     "I do, Maya runs their audio team. I'll introduce you to her by email tonight."),
    (1862, "Jonah", None, "them", "Jonah will send you a sample of ten field recordings to try",
     "I can send you a sample of ten recordings to try."),
]
TWINS_REPLY = {"conversations": [
    {"kind": "conversation", "from": "18:00:00", "to": "18:01:24", "unnamed": 0, "about": "Knots and shared notes.",
     "people": [{"name": "Priya Halloran", "said": True}],
     "follow_ups": [
         {"owner": "them", "person": "Priya", "what": "send Atin the link to the public knot dataset tonight",
          "quote": "I'll send you the link to our dataset tonight, it's public now"},
         {"owner": "atin", "person": "Priya", "what": "talk again after the closing panel",
          "quote": "Let's talk again after the closing panel."}]},
    {"kind": "conversation", "from": "18:15:00", "to": "18:16:12", "unnamed": 0, "about": "Choirs and latency.",
     "people": [{"name": "Tomasz Wierzbicki", "said": True}],
     "follow_ups": [
         {"owner": "atin", "person": "Tomasz", "what": "get coffee tomorrow at nine by the coffee cart near the main "
          "hall, where Atin shows Tomasz the swarm board",
          "quote": "Yes, a swarm board. We should get coffee tomorrow at nine before the first talk and I'll show you"},
         {"owner": "them", "person": "Tomasz", "what": "bring the prototype headset so Atin can hear the drift",
          "quote": "Yes, and I'll bring the prototype headset so you can hear the drift yourself."}]},
    {"kind": "conversation", "from": "18:30:00", "to": "18:31:14", "unnamed": 0, "about": "Field recordings.",
     "people": [{"name": "Jonah Feld", "said": True}],
     "follow_ups": [
         {"owner": "atin", "person": "Jonah Feld",
          "what": "introduce Jonah by email tonight to Maya, who runs the city sound library's audio team",
          "quote": "I do, Maya runs their audio team. I'll introduce you to her by email tonight"},
         {"owner": "them", "person": "Jonah", "what": "send Atin a sample of ten recordings to try",
          "quote": "I can send you a sample of ten recordings to try."},
         {"owner": "atin", "person": "Jonah",
          "what": "run Jonah's sample recordings through the agents and tell him what it hears",
          "quote": "Please do, I'll run them through what we have and tell you what it hears."}]},
]}


def ledger_heard(d, rows):
    with open(d / fledger.PROMISES_FILE, "a") as f:
        for n, (s, person, slug, owner, what, quote) in enumerate(rows, 1):
            f.write(json.dumps({"key": f"{d.name}/{n}", "when": at(s), "day": at(s)[:10], "session_id": d.name,
                                "person": person, "slug": slug, "owner": owner, "what": what, "quote": quote,
                                "card_id": None, "held": None}) + "\n")


def promises_cli(capsys, **over):
    """`familiar promises` as typed (FAMILIAR_DRAFT_MODEL=template: no model; no --push: nothing is saved)."""
    import argparse

    from familiar import promises as P
    ns = {"realm": "personal", "json": True, "drafts": False, "push": False, "mark": None, "dry_run": False,
          "command": None, "to": "operator@example.com", "day": None, **over}
    assert P.cmd_promises(argparse.Namespace(**ns)) == 0
    return capsys.readouterr().out


def drafted(capsys, **over):
    return [d["key"] for d in json.loads(promises_cli(capsys, drafts=True, **over))]


def test_a_promise_the_ledger_heard_is_drafted_once_and_the_digests_twin_is_listed_as_also_heard(
        home, tmp_path, monkeypatch, capsys):
    people_file = tmp_path / "twins.json"
    people_file.write_text(json.dumps(TWINS_PEOPLE))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(people_file))
    monkeypatch.setenv("FAMILIAR_DRAFT_MODEL", "template")
    d = session(home, lines=TWINS_LINES)
    C.keep(d, C.compose(d, C.END, at(2000), C.Settings(), Backend(json.dumps(TWINS_REPLY)), people()))
    ledger_heard(d, TWINS_LEDGER)
    k = d.name
    twins = {f"{k}/1": f"{k}/digest-1-1-1",      # Priya, the dataset link
             f"{k}/3": f"{k}/digest-1-2-1",      # Tomasz, coffee at nine
             f"{k}/4": f"{k}/digest-1-3-1",      # the intro of Jonah to Maya
             f"{k}/5": f"{k}/digest-1-3-2"}      # Jonah's ten sample recordings
    keys = drafted(capsys)
    for ledger_key, digest_key in twins.items():
        assert keys.count(ledger_key) == 1 and digest_key not in keys    # one draft each pair: the ledger's
    headset = f"{k}/digest-1-2-2"                # Tomasz owes it, and the ledger holds nothing he owes: a promise
    assert sorted(keys) == sorted([f"{k}/{n}" for n in range(1, 6)] + [headset])
    rows = fledger.promise_rows(home, "personal")
    assert sorted(r["key"] for r in rows) == sorted(keys) and all("also_heard" not in r for r in rows)
    listed = {r["key"]: [a["key"] for a in r.get("also_heard") or []]
              for r in fledger.promise_rows(home, "personal", also=True)}
    assert listed == {f"{k}/1": [twins[f"{k}/1"]], f"{k}/2": [f"{k}/digest-1-1-2"], f"{k}/3": [twins[f"{k}/3"]],
                      f"{k}/4": [twins[f"{k}/4"], f"{k}/digest-1-3-3"], f"{k}/5": [twins[f"{k}/5"]], headset: []}
    text = promises_cli(capsys, json=False)
    assert text.count("also heard, from the conversation digest:") == 6
    assert "also heard, from the conversation digest: send Atin the link to the public knot dataset tonight" in text
    assert "bring the prototype headset so Atin can hear the drift (from the conversation digest)" in text


def test_the_cars_own_distinct_promises_stay_promises_where_no_ledger_row_holds_them(
        home, tmp_path, monkeypatch, capsys):
    sams = tmp_path / "sams.json"
    sams.write_text(json.dumps(SAMS))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(sams))
    monkeypatch.setenv("FAMILIAR_DRAFT_MODEL", "template")
    d = session(home, lines=SAM_LINES)
    C.keep(d, C.compose(d, C.END, at(100), C.Settings(), Backend(json.dumps(SAM_REPLY)), people()))
    ledger_heard(d, [(0, "Wren Ito", "wren-ito", "them", "send the memory paper", "the paper on agent memory"),
                     (0, "Priya Shah", "priya-shah", "atin", "send Priya the deck", "I'll send you the deck")])
    rows = [(r["source"], r["slug"], r["what"]) for r in fledger.promise_rows(home, "personal")]
    assert [r for r in rows if r[0] == "digest"] == [
        ("digest", "sam-chen", "send benchmark results"), ("digest", "sam-lee", "send benchmark results"),
        ("digest", "sam-chen", "send benchmark code"), ("digest", None, "send Sam the paper"),
        ("digest", None, "send Sam the slides")]                  # results vs code, paper vs slides: five
    assert len(drafted(capsys)) == 7                              # the ledger's two and the digest's five


def test_a_first_name_two_people_share_is_unsure_whatever_either_was_heard_as(home, tmp_path, monkeypatch):
    sam_lee, sam_chen = ({"name": "Sam Lee", "heard": "Sam", "slug": "sam-lee"},
                         {"name": "Sam Chen", "heard": "Sam Chen", "slug": "sam-chen"})
    assert C.follow_slug("Sam", [sam_lee, sam_chen]) == (None, True)     # Sam Lee heard as "Sam": still either
    assert C.follow_slug("Sam", [sam_chen, sam_lee]) == (None, True)
    assert C.follow_slug("Sam Lee", [sam_lee, sam_chen]) == ("sam-lee", False)
    assert C.follow_slug("Sam Chen", [sam_lee, sam_chen]) == ("sam-chen", False)
    assert C.follow_slug("Sam", [sam_lee]) == ("sam-lee", False)          # one Sam: his
    sams = tmp_path / "sams.json"
    sams.write_text(json.dumps(SAMS))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(sams))
    reply = {"conversations": [{
        "kind": "conversation", "from": "18:00:00", "to": "18:00:40", "unnamed": 0, "about": "Benchmarks.",
        "people": [{"name": "Sam", "said": True, "listed": "Sam Lee"}, {"name": "Sam Chen", "said": True}],
        "follow_ups": [{"owner": "atin", "person": "Sam", "what": "send Sam the paper",
                        "quote": "I'll send Sam the paper"}]}]}
    d = session(home, lines=SAM_LINES)
    w = C.compose(d, C.END, at(100), C.Settings(), Backend(json.dumps(reply)), people())
    conv = w.record["conversations"][0]
    assert [(p["name"], p["heard"]) for p in conv["people"]] == [("Sam Lee", "Sam"), ("Sam Chen", "Sam Chen")]
    assert [(f["slug"], f["unsure"]) for f in conv["follow_ups"]] == [(None, True)]   # never Sam Lee's for sure


def test_a_card_drawn_while_a_writer_holds_the_lock_never_stalls_the_live_loop(home):
    import fcntl
    import threading
    d = session(home)
    cid = f"digest-{d.name}-1"
    clock = C.DigestClock(hub_of(Live(d)), C.Settings())
    clock.pending[cid] = (d, {})
    drawn = clock._drawn(cid, d, d.name)

    async def go():
        gaps: list[float] = []

        async def beat():                                         # the live loop's own work, every 10 ms
            last = time.monotonic()
            for _ in range(60):
                await asyncio.sleep(0.01)
                now = time.monotonic()
                gaps.append(now - last)
                last = now

        with open(d / C.FILE, "a") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)                # another writer holds digest.jsonl's lock
            release = threading.Timer(1.5, fcntl.flock, args=(f.fileno(), fcntl.LOCK_UN))
            release.start()
            beating = asyncio.create_task(beat())
            await asyncio.sleep(0.05)
            t = time.monotonic()
            drawn()                                               # the phone's `rendered`, on the loop
            took = time.monotonic() - t
            await beating
            await asyncio.to_thread(release.join)
            for _ in range(100):                                  # the row, once the lock is let go
                if any(r.get("row") == "shown" for r in C.rows(d)):
                    break
                await asyncio.sleep(0.03)
        return took, max(gaps)

    took, worst = asyncio.run(go())
    assert took < 0.1 and worst < 0.5                             # never waited for the lock (held 1.5 s)
    assert cid in clock.shown and cid not in clock.pending
    assert [(r["row"], r["card_id"]) for r in C.rows(d)] == [("shown", cid)]
    drawn()                                                       # once
    time.sleep(0.1)
    assert len(C.rows(d)) == 1


# --- the Merge Captain's review of 61ecde94 ------------------------------------------------------------------------
# A ledger row or a card left holds a digest follow-up only when it was heard inside that follow-up's conversation;
# two slugs hold only when equal; an unsure or unnamed follow-up, and a first name alone two of the conversation's
# people share, are held by the quote alone (4 words or more). The verifier's probes b1 to b4, Astra's 2, 3 and 5,
# the verifier's 28, and the reverts RE, RG and RH of the verifier's 26.

def people_as(tmp_path, monkeypatch, listed):
    path = tmp_path / "people-61ecde94.json"
    path.write_text(json.dumps({"people": listed}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(path))
    monkeypatch.setenv("FAMILIAR_DRAFT_MODEL", "template")


def digest_of(d, reply, end_s):
    w = C.compose(d, C.END, at(end_s), C.Settings(), Backend(json.dumps(reply)), people())
    C.keep(d, w)
    return w


def also(home, day=None):
    """`familiar promises` as listed: each promise's key, and under it the keys of the digest's also heard."""
    return {r["key"]: [a["key"] for a in r.get("also_heard") or []]
            for r in fledger.promise_rows(home, "personal", day, also=True)}


def test_b1_an_unsure_first_name_is_never_held_by_a_name_in_the_ledger(home, tmp_path, monkeypatch, capsys):
    people_as(tmp_path, monkeypatch, SAMS["people"])
    d = session(home, lines=SAM_LINES + [(50, "Sam Chen, I'll also send you my notes from the morning session.")])
    digest_of(d, SAM_REPLY, 100)
    ledger_heard(d, [(50, "Sam Chen", "sam-chen", "atin", "send Sam Chen the morning notes",
                      "I'll also send you my notes from the morning session.")])
    k = d.name
    keys = drafted(capsys)
    assert f"{k}/digest-1-1-4" in keys and f"{k}/digest-1-1-5" in keys      # "Sam": the paper, the slides
    assert also(home)[f"{k}/1"] == []


def test_b2_the_ledgers_bare_sam_holds_only_sam_chens_same_words(home, tmp_path, monkeypatch, capsys):
    """(b2; the Captain's ruling: a slug minted from a first name alone is a bare name) The ledger's "Sam" (met-sam)
    beside Sam Lee and Sam Chen holds by the quote alone: Sam Chen's results, the same words, are held (drafted
    once, the ledger's); Sam Lee's results and Sam Chen's code stay drafts."""
    people_as(tmp_path, monkeypatch, SAMS["people"])
    d = session(home, lines=SAM_LINES)
    digest_of(d, SAM_REPLY, 100)
    ledger_heard(d, [(10, "Sam", "met-sam", "them", "Sam will send you the benchmark results tonight",
                      "I'll send you the benchmark results tonight, they are nearly done.")])
    k = d.name
    keys = drafted(capsys)
    assert keys.count(f"{k}/1") == 1 and f"{k}/digest-1-1-1" not in keys   # Sam Chen's results: the ledger's draft
    assert f"{k}/digest-1-1-2" in keys                            # Sam Lee's results from the older runs
    assert f"{k}/digest-1-1-3" in keys                            # Sam Chen's code
    assert also(home)[f"{k}/1"] == [f"{k}/digest-1-1-1"]


def test_a_first_name_two_people_share_holds_by_the_quote_alone(home, tmp_path, monkeypatch, capsys):
    """(rule 4; RE: the quote rule off fails it) The ledger's bare "Sam" beside Sam Lee and Sam Chen: Sam Chen's
    results, the same words, are held by the quote; Sam Lee's results and Sam Chen's code are promises."""
    people_as(tmp_path, monkeypatch, SAMS["people"])
    d = session(home, lines=SAM_LINES)
    digest_of(d, SAM_REPLY, 100)
    ledger_heard(d, [(10, "Sam", None, "them", "Sam will send you the benchmark results tonight",
                      "I'll send you the benchmark results tonight, they are nearly done.")])
    k = d.name
    keys = drafted(capsys)
    assert keys.count(f"{k}/1") == 1 and f"{k}/digest-1-1-1" not in keys
    assert {f"{k}/digest-1-1-2", f"{k}/digest-1-1-3"} <= set(keys)
    assert also(home)[f"{k}/1"] == [f"{k}/digest-1-1-1"]


ALEX_PEOPLE = [{"name": "Alex Kim", "slug": "alex-kim"}, {"name": "Priya Shah", "slug": "priya-shah"}]
ALEX_LINES = [
    (0, "Hi, I'm Alex, I run the robotics meetup on Thursdays here in the city."),
    (10, "Alex, I'll send you my deck tonight, the one with the swarm board in it."),
    (3600, "Hello, I'm Alex Kim, I work on evaluation harnesses for agents at the lab."),
    (3610, "Great, I'll introduce you to Priya Shah by email tomorrow, she builds verifiers."),
    (3620, "Thank you, that would be a real help for the harness work we are doing this year."),
]
ALEX_REPLY = {"conversations": [
    {"kind": "conversation", "from": "18:00:00", "to": "18:00:10", "unnamed": 0, "about": "A robotics meetup.",
     "people": [{"name": "Alex", "said": True}],
     "follow_ups": [{"owner": "atin", "person": "Alex", "what": "send Alex the deck tonight",
                     "quote": "Alex, I'll send you my deck tonight"}]},
    {"kind": "conversation", "from": "19:00:00", "to": "19:00:20", "unnamed": 0, "about": "Evaluation harnesses.",
     "people": [{"name": "Alex Kim", "said": True}],
     "follow_ups": [{"owner": "atin", "person": "Alex Kim",
                     "what": "introduce Alex Kim to Priya Shah by email tomorrow",
                     "quote": "I'll introduce you to Priya Shah by email tomorrow"}]},
]}


def test_b3_a_bare_alex_never_holds_alex_kims_promise_an_hour_later(home, tmp_path, monkeypatch, capsys):
    people_as(tmp_path, monkeypatch, ALEX_PEOPLE)
    d = session(home, lines=ALEX_LINES)
    digest_of(d, ALEX_REPLY, 4000)
    ledger_heard(d, [(10, "Alex", "met-alex", "atin", "send Alex the deck tonight",
                      "Alex, I'll send you my deck tonight, the one with the swarm board in it.")])
    k = d.name
    keys = drafted(capsys)
    assert f"{k}/digest-1-2-1" in keys                            # the intro to Priya Shah: Alex Kim's own
    assert also(home)[f"{k}/1"] == [f"{k}/digest-1-1-1"]          # the deck, the same words: held


def test_an_unsure_follow_up_is_held_by_its_quote_alone(home, tmp_path, monkeypatch, capsys):
    """(rule 3) The meetup's "Alex" is unsure (matched loosely to Alex Kim): the ledger's "Alex" of that conversation,
    with no slug, holds his follow-up only by its words, never by the name."""
    people_as(tmp_path, monkeypatch, ALEX_PEOPLE)
    d = session(home, lines=ALEX_LINES[:2] + [(5, "Alex, I'll also bring you the meetup photos on Thursday.")]
                + ALEX_LINES[2:])
    digest_of(d, ALEX_REPLY, 4000)
    ledger_heard(d, [(5, "Alex", None, "atin", "bring Alex the meetup photos on Thursday",
                      "Alex, I'll also bring you the meetup photos on Thursday.")])
    k = d.name
    assert f"{k}/digest-1-1-1" in drafted(capsys)                 # the deck: other words, so a promise
    assert also(home)[f"{k}/1"] == []


def test_a_first_name_the_ledger_minted_holds_by_the_name_when_one_person_has_it(home, tmp_path, monkeypatch, capsys):
    """(the Captain's ruling on 61ecde94) Inside Alex Kim's own conversation, where no one else is an Alex, the
    ledger's stranger "Alex" (met-alex, a bare name) holds his promise by the name: drafted once, the ledger's."""
    people_as(tmp_path, monkeypatch, ALEX_PEOPLE)
    d = session(home, lines=ALEX_LINES)
    digest_of(d, ALEX_REPLY, 4000)
    ledger_heard(d, [(3620, "Alex", "met-alex", "atin", "send Alex the harness notes",
                      "that would be a real help for the harness work")])
    k = d.name
    keys = drafted(capsys)
    assert keys.count(f"{k}/1") == 1 and f"{k}/digest-1-2-1" not in keys
    assert also(home)[f"{k}/1"] == [f"{k}/digest-1-2-1"]


def test_two_slugs_hold_only_when_equal(home, tmp_path, monkeypatch, capsys):
    """(rule 2; RH: the slug guard taken out of `same_person`, or 61ecde94's met- exception put back, fails it) Inside
    Alex Kim's own conversation, the ledger's "Alex Kim" by another slug (met-alex-kim, minted from a whole name)
    never holds his promise, though the names are the same; nor does any other pair of slugs but a bare first name's."""
    people_as(tmp_path, monkeypatch, ALEX_PEOPLE)
    d = session(home, lines=ALEX_LINES)
    digest_of(d, ALEX_REPLY, 4000)
    ledger_heard(d, [(3620, "Alex Kim", "met-alex-kim", "atin", "send Alex Kim the harness notes",
                      "that would be a real help for the harness work")])
    k = d.name
    assert f"{k}/digest-1-2-1" in drafted(capsys)
    assert also(home)[f"{k}/1"] == [] and f"{k}/digest-1-2-1" in also(home)
    kim = {"name": "Alex Kim", "heard": "Alex Kim", "slug": "alex-kim"}
    f = {"person": "Alex Kim", "slug": "alex-kim"}
    for person, slug in (("Alex Chen", "alex-chen"), ("Alex Kim", "alex-kim-2"), ("Alex Kim", "met-alex-kim")):
        assert C.same_person(f, {"person": person, "slug": slug}, [kim]) is False
    carter = {"person": "Ann Lee Carter", "slug": "ann-lee-carter"}
    for slug in ("ann-lee", "met-ann-lee"):
        assert C.same_person(carter, {"person": "Ann Lee", "slug": slug}, []) is False
    assert C.same_person(f, {"person": "Alex Kim", "slug": "alex-kim"}, [kim]) is True
    assert C.same_person(f, {"person": "Alex", "slug": "met-alex"}, [kim]) is True        # a bare first name
    chen = {"name": "Alex Chen", "heard": "Alex Chen", "slug": "alex-chen"}
    assert C.same_person(f, {"person": "Alex", "slug": "met-alex"}, [kim, chen]) is None  # two Alexes: the quote


ANN_LINES = [
    (0, "Hi, I'm Ann Lee Carter, and this is my colleague Ann Lee, we both work on speech tools for agents."),
    (10, "Ann Lee Carter, I'll send you the deck on the swarm board tonight after dinner."),
    (20, "And Ann Lee, I'll send you the paper on agent memory tomorrow morning."),
]
ANN_REPLY = {"conversations": [{
    "kind": "conversation", "from": "18:00:00", "to": "18:00:20", "unnamed": 0, "about": "Speech tools.",
    "people": [{"name": "Ann Lee Carter", "said": True}, {"name": "Ann Lee", "said": True}],
    "follow_ups": [{"owner": "atin", "person": "Ann Lee Carter", "what": "send Ann Lee Carter the deck tonight",
                    "quote": "Ann Lee Carter, I'll send you the deck on the swarm board tonight"}]}]}


def test_ann_lee_never_holds_ann_lee_carters_promise(home, tmp_path, monkeypatch, capsys):
    """(Astra 2) Two people minted from what was heard, "Ann Lee" and "Ann Lee Carter": the ledger's row for the one
    never holds the other's promise, by her slug or, with none, by her name."""
    monkeypatch.setenv("FAMILIAR_DRAFT_MODEL", "template")
    for sid, slug in (("20261204-180000-aaaaaa", "met-ann-lee"), ("20261204-180000-bbbbbb", None)):
        d = session(home, sid=sid, lines=ANN_LINES)
        w = digest_of(d, ANN_REPLY, 100)
        assert [(f["slug"], f["unsure"]) for f in w.record["conversations"][0]["follow_ups"]] == [
            ("met-ann-lee-carter", False)]
        ledger_heard(d, [(20, "Ann Lee", slug, "atin", "send Ann Lee the paper on agent memory tomorrow",
                          "And Ann Lee, I'll send you the paper on agent memory tomorrow morning.")])
        assert f"{sid}/digest-1-1-1" in drafted(capsys)
        assert also(home)[f"{sid}/1"] == []


STRANGER_LINES = TWINS_LINES[:4] + [
    (600, "Sorry to interrupt, I'll send you the link when I'm back at my desk this evening."),
    (610, "Thanks, that would be great, I have been looking for that recording for a while now."),
]
STRANGER_REPLY = {"conversations": [
    TWINS_REPLY["conversations"][0],
    {"kind": "conversation", "from": "18:10:00", "to": "18:10:10", "unnamed": 1, "about": "A recording.",
     "people": [],
     "follow_ups": [{"owner": "them", "person": "", "what": "send Atin the link to the recording this evening",
                     "quote": "I'll send you the link"}]},
]}


def test_b4_a_strangers_promise_is_never_held_by_four_words_said_in_another_conversation(
        home, tmp_path, monkeypatch, capsys):
    people_as(tmp_path, monkeypatch, TWINS_PEOPLE["people"])
    d = session(home, lines=STRANGER_LINES)
    digest_of(d, STRANGER_REPLY, 900)
    ledger_heard(d, TWINS_LEDGER[:1])                             # Priya's dataset link: "I'll send you the link ..."
    k = d.name
    keys = drafted(capsys)
    assert f"{k}/digest-1-2-1" in keys                            # the stranger's link, ten minutes on
    assert also(home)[f"{k}/1"] == [f"{k}/digest-1-1-1"]          # Priya's own twin still pairs


SEND_REPLY = {"conversations": [
    {"kind": "conversation", "from": "18:00:00", "to": "18:00:20", "unnamed": 0, "about": "Verifiers.",
     "people": [{"name": "Priya Shah", "said": True}],
     "follow_ups": [{"owner": "them", "person": "Priya Shah", "what": "send Atin the verifier writeup tomorrow",
                     "quote": "I will send it tomorrow, the whole verifier writeup"}]},
    {"kind": "conversation", "from": "LATER_FROM", "to": "LATER_TO", "unnamed": 1, "about": "A recording.",
     "people": [],
     "follow_ups": [{"owner": "them", "person": "", "what": "send Atin the recording tomorrow",
                     "quote": "I will send it tomorrow"}]},
]}


def test_a_generic_quote_said_in_two_conversations_never_links_them(home, capsys, monkeypatch):
    """(Astra 3, rule 5) "I will send it tomorrow", said to Priya and then to someone unnamed: Priya's ledger row
    never holds the stranger's promise, whether the second conversation is fifteen minutes on or a minute on."""
    monkeypatch.setenv("FAMILIAR_DRAFT_MODEL", "template")
    for sid, later in (("20261204-180000-aaaaaa", 900), ("20261204-180000-bbbbbb", 90)):
        lines = [(0, "Hi, I'm Priya Shah, I run a lab that works on verifiers for training runs."),
                 (20, "I will send it tomorrow, the whole verifier writeup with the numbers in it."),
                 (later, "Sorry, quick one, could you share the recording you mentioned at lunch today?"),
                 (later + 10, "Sure, I will send it tomorrow when I am back at the hotel tonight.")]
        reply = json.loads(json.dumps(SEND_REPLY).replace("LATER_FROM", at(later)[11:19])
                           .replace("LATER_TO", at(later + 10)[11:19]))
        d = session(home, sid=sid, lines=lines)
        digest_of(d, reply, later + 100)
        ledger_heard(d, [(20, "Priya Shah", "priya-shah", "them", "Priya will send the verifier writeup tomorrow",
                          "I will send it tomorrow, the whole verifier writeup with the numbers in it.")])
        assert f"{sid}/digest-1-2-1" in drafted(capsys)            # the stranger's recording: a promise
        assert also(home)[f"{sid}/1"] == [f"{sid}/digest-1-1-1"]  # Priya's twin: held


def test_a_follow_up_is_unsure_whenever_its_person_is(home, tmp_path, monkeypatch):
    """(verifier 28) A bare "Alex" matched loosely to the file's Alex Kim is unsure, and so is his follow-up: it never
    takes alex-kim for sure."""
    people_as(tmp_path, monkeypatch, ALEX_PEOPLE)
    d = session(home, lines=ALEX_LINES)
    w = digest_of(d, ALEX_REPLY, 4000)
    meetup, lab = w.record["conversations"]
    assert [(p["name"], p["slug"], p["unsure"]) for p in meetup["people"]] == [("Alex Kim", "alex-kim", True)]
    assert [(f["slug"], f["unsure"]) for f in meetup["follow_ups"]] == [(None, True)]
    assert [(f["slug"], f["unsure"]) for f in lab["follow_ups"]] == [("alex-kim", False)]
    assert "You: send Alex the deck tonight." in w.record["more"] and "6:00 PM with Alex\n" in w.record["more"]
    assert "You: send Alex the deck tonight (unsure)." in C.markdown(d, [w.record])
    loose = {"name": "Alex Kim", "heard": "Alex", "slug": "alex-kim", "unsure": True}
    assert C.follow_slug("Alex", [loose]) == (None, True)
    assert C.follow_slug("Alex Kim", [loose]) == (None, True)
    assert C.follow_slug("Alex", [{**loose, "unsure": False}]) == ("alex-kim", False)
    assert [r["slug"] for r in fledger.promise_rows(home, "personal")] == [None, "alex-kim"]


MIDNIGHT = 21570                                                  # 11:59:30 PM on Dec 4
NIGHT_LINES = [
    (MIDNIGHT, "Hi, I'm Priya Shah, still up? I run the verifier lab across the street from here."),
    (MIDNIGHT + 50, "I'll send you the verifier writeup in the morning, the one with all the numbers."),
    (MIDNIGHT + 70, "Thank you, that would be a great help for the harness work we start next week."),
]
NIGHT_REPLY = {"conversations": [{
    "kind": "conversation", "from": "23:59:30", "to": "00:00:40", "unnamed": 0, "about": "Verifiers.",
    "people": [{"name": "Priya Shah", "said": True}],
    "follow_ups": [{"owner": "them", "person": "Priya Shah", "what": "send Atin the verifier writeup in the morning",
                    "quote": "I'll send you the verifier writeup in the morning"}]}]}


def test_a_conversation_across_midnight_is_drafted_once_the_ledgers_on_its_own_day(home, capsys, monkeypatch):
    """(RG: `cover` reading only the day's rows fails it) The conversation starts on Dec 4 and the ledger heard the
    promise at 12:00:20 AM on Dec 5: the Dec 4 drafts never hold the digest's twin of it."""
    monkeypatch.setenv("FAMILIAR_DRAFT_MODEL", "template")
    d = session(home, lines=NIGHT_LINES)
    w = digest_of(d, NIGHT_REPLY, MIDNIGHT + 100)
    assert w.record["conversations"][0]["from"].startswith(f"{DAY}T23:59:30")
    ledger_heard(d, [(MIDNIGHT + 50, "Priya Shah", "priya-shah", "them", "Priya will send the writeup in the morning",
                      "I'll send you the verifier writeup in the morning, the one with all the numbers.")])
    k = d.name
    assert drafted(capsys, day=DAY) == []
    assert drafted(capsys, day="2026-12-05") == [f"{k}/1"]
    assert sorted(drafted(capsys)) == [f"{k}/1"]


def test_a_shown_row_waiting_on_the_lock_is_written_before_the_server_stops(home, monkeypatch):
    """(Astra 5) The server stops while a card's `shown` row waits on digest.jsonl's lock: the stop waits for it (up
    to DRAIN_S), so a restart never offers the card again; past DRAIN_S the stop goes on."""
    import fcntl
    import threading
    d = session(home)
    cids = [f"digest-{d.name}-{n}" for n in (1, 2)]
    with open(d / C.FILE, "a") as f:
        for n, cid in enumerate(cids, 1):
            f.write(json.dumps({"row": "digest", "n": n, "card_id": cid, "text": "A card.", "at": C.now_local()})
                    + "\n")

    def fresh():
        clock = C.DigestClock(hub_of(Live(d)), C.Settings())
        clock.folders = lambda: [("personal", d)]
        clock.unshown()
        return clock

    async def stopped_while_locked(cid, hold_s):
        clock = fresh()
        assert cid in clock.pending
        with open(d / C.FILE, "a") as g:
            fcntl.flock(g.fileno(), fcntl.LOCK_EX)                # another writer holds the lock
            release = threading.Timer(hold_s, fcntl.flock, args=(g.fileno(), fcntl.LOCK_UN))
            release.start()
            clock._drawn(cid, d, d.name)()                        # the phone's `rendered`
            t = time.monotonic()
            await clock.stop()                                    # the server stops
            took = time.monotonic() - t
            written = [r["card_id"] for r in C.rows(d) if r.get("row") == "shown"]
            await asyncio.to_thread(release.join)
        return took, written

    took, written = asyncio.run(stopped_while_locked(cids[0], 0.3))
    assert written == [cids[0]] and took < 2
    after = fresh()
    assert cids[0] not in after.pending and cids[0] in after.shown   # a restart never offers it again
    monkeypatch.setattr(C, "DRAIN_S", 0.3)
    took, written = asyncio.run(stopped_while_locked(cids[1], 1.0))
    assert written == [cids[0]] and 0.25 < took < 0.9                # bounded: the stop went on
    for t in [t for t in threading.enumerate() if t.name == "familiar-digest-shown"]:
        t.join(5)
    assert [r["card_id"] for r in C.rows(d) if r.get("row") == "shown"] == cids


def _record(end_hour, end_min=47, people=("Juno",)):
    """A made-up digest as `views` hands it to `card_text`: six conversations ending at `end_hour:end_min`, Dec 4."""
    tz = dt.timezone(dt.timedelta(hours=-8))
    start = dt.datetime(2026, 12, 4, end_hour, 12, 0, tzinfo=tz)
    end = dt.datetime(2026, 12, 4, end_hour, end_min, 0, tzinfo=tz)
    convs = [{"kind": "conversation", "from": start.isoformat(), "to": end.isoformat(),
              "people": [{"name": n, "said": True, "listed": n} for n in people], "follow_ups": []}] * 6
    return {"conversations": convs, "highlights": []}


def test_a_card_from_an_earlier_day_opens_with_when_and_stays_under_the_word_limit():
    tz = dt.timezone(dt.timedelta(hours=-8))
    record = _record(22)                                          # ended 10:47 PM on Fri Dec 4
    same_day = dt.datetime(2026, 12, 4, 23, 30, tzinfo=tz)
    assert C.card_text(record, same_day) == C.card_text(record) == C.card_text(record, None)
    assert C.card_text(record).startswith("6 conversations, 10:12 to 10:47 PM")
    morning = dt.datetime(2026, 12, 5, 7, 30, tzinfo=tz)
    assert C.card_text(record, morning).startswith("Last night: 6 conversations, 10:12 to 10:47 PM with Juno.")
    assert C.more_text(record, morning).startswith("Last night, 10:12 to 10:47 PM, 6 in all.")
    assert C.more_text(record, same_day) == C.more_text(record)
    # the prefix counts toward the limit
    crowd = _record(22, people=("Juno", "Tobin", "Marit", "Odell", "Pia", "Quill"))
    assert len(C.card_text(crowd, morning).split()) < C.CARD_WORDS
    assert C.card_text(crowd, morning).startswith("Last night: ")


def test_the_day_before_the_evening_is_yesterday_and_an_older_day_is_its_weekday():
    tz = dt.timezone(dt.timedelta(hours=-8))
    afternoon = _record(15, 40)                                   # ended 3:40 PM on Fri Dec 4
    assert C.card_text(afternoon, dt.datetime(2026, 12, 5, 8, 0, tzinfo=tz)).startswith("Yesterday: 6 conversations")
    assert C.card_text(afternoon, dt.datetime(2026, 12, 6, 8, 0, tzinfo=tz)).startswith("Friday: 6 conversations")
    evening = _record(18, 20)                                     # 6 PM and after is the evening
    assert C.card_text(evening, dt.datetime(2026, 12, 5, 8, 0, tzinfo=tz)).startswith("Last night: ")
    # the day is the span's own local day, whatever offset `now` was written in
    utc_early = dt.datetime(2026, 12, 5, 6, 0, tzinfo=dt.timezone.utc)   # 10 PM on Dec 4 at -8: still that day
    assert C.card_text(_record(21), utc_early) == C.card_text(_record(21))


def test_a_highlights_only_digest_from_an_earlier_day_opens_with_when_too():
    tz = dt.timezone(dt.timedelta(hours=-8))
    highs = [{"at": dt.datetime(2026, 12, 4, 21, 5, tzinfo=tz).isoformat(), "id": "h1", "words": "a made-up line"}]
    record = {"conversations": [], "highlights": highs}
    morning = dt.datetime(2026, 12, 5, 7, 30, tzinfo=tz)
    assert C.card_text(record, morning) == "Last night: 1 highlight, 9:05 PM. MORE has it."
    assert C.card_text(record) == "1 highlight, 9:05 PM. MORE has it."
    assert C.more_text(record, morning).startswith("Last night's highlights.")
    assert C.more_text(record).startswith("Highlights.")


def test_after_midnight_belongs_to_the_evening_before_and_a_fresh_digest_has_no_lead():
    tz = dt.timezone(dt.timedelta(hours=-8))
    late = {"conversations": _record(0, 30)["conversations"], "highlights": []}
    for c in late["conversations"]:                               # ended 12:30 AM on Sat Dec 5
        c["from"] = dt.datetime(2026, 12, 5, 0, 3, tzinfo=tz).isoformat()
        c["to"] = dt.datetime(2026, 12, 5, 0, 30, tzinfo=tz).isoformat()
    # first sent at 8 AM the same calendar day: still last night
    assert C.card_text(late, dt.datetime(2026, 12, 5, 8, 0, tzinfo=tz)).startswith("Last night: ")
    assert C.more_text(late, dt.datetime(2026, 12, 5, 8, 0, tzinfo=tz)).startswith("Last night, ")
    # an hour later on the same evening, or before 4 hours have passed: no lead
    assert C.card_text(late, dt.datetime(2026, 12, 5, 1, 30, tzinfo=tz)) == C.card_text(late)
    assert C.card_text(late, dt.datetime(2026, 12, 5, 4, 29, tzinfo=tz)) == C.card_text(late)
    # the next evening it is Friday night's, named by the evening it belongs to
    assert C.card_text(late, dt.datetime(2026, 12, 6, 8, 0, tzinfo=tz)).startswith("Friday: ")
    # ended 11:58 PM, first sent at 12:05 AM: minutes old, no lead
    fresh = _record(23, 58)
    assert C.card_text(fresh, dt.datetime(2026, 12, 5, 0, 5, tzinfo=tz)) == C.card_text(fresh)
    assert C.more_text(fresh, dt.datetime(2026, 12, 5, 0, 5, tzinfo=tz)) == C.more_text(fresh)
    # but a morning's read of it is last night
    assert C.card_text(fresh, dt.datetime(2026, 12, 5, 4, 0, tzinfo=tz)).startswith("Last night: ")
    # a highlights-only digest from an earlier evening reads naturally
    highs = [{"at": dt.datetime(2026, 12, 4, 15, 5, tzinfo=tz).isoformat(), "id": "h1", "words": "a line"}]
    assert C.more_text({"conversations": [], "highlights": highs},
                       dt.datetime(2026, 12, 5, 8, 0, tzinfo=tz)).startswith("Yesterday's highlights.")
