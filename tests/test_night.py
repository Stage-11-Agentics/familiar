import asyncio
import contextlib
import datetime as dt
import json
import os
from argparse import Namespace

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import clock, engines, server
from familiar import digest as D
from familiar import night as N
from familiar.listener import Answer

PHOSPHOR = ("---\ncanon: 1\nupdated: 2026-12-02\n---\n\n# I · the voice\n\nphosphor\n\n"
            "# II · the covenant\n\nc\n\n# III · the knowing\n\nk\n")
DAY = "2026-12-04"
UNDERTOW_REPLY = json.dumps({"idea": "Everyone circled trust between agents without naming it.",
                             "word": "legibility",
                             "text": "Today's undertow: trust between agents. The word: legibility."})
STAR_REPLY = "Here it is: " + json.dumps({"door": "Ask Elowen about the vagus paper.", "talk": "Odessa at 2:10 PM.",
                                          "person": None, "text": "Elowen's paper; Odessa at 2:10."})


class Fake:
    model = "fake"

    def __init__(self, text, ok=True):
        self.text, self.ok = text, ok
        self.requests = []

    def call(self, request):
        self.requests.append(request)
        return Answer(self.ok, text=self.text, usage={}, reason=None if self.ok else "network")


def session(home, realm, day, sid, lines, cards=()):
    d = home / realm / "sessions" / day / sid
    d.mkdir(parents=True)
    at = f"{day}T10:00:00.000-08:00"
    (d / "session.json").write_text(json.dumps({"session_id": sid, "realm": realm, "input": "file",
                                                "started_at": at, "stopped_at": at}))
    with open(d / "transcript.jsonl", "w") as f:
        for i, text in enumerate(lines):
            f.write(json.dumps({"id": f"t{i}", "text": text, "final": True,
                                "emitted_at": f"{day}T10:00:{i % 60:02d}.000-08:00"}) + "\n")
    with open(d / "cards.jsonl", "w") as f:
        for c in cards:
            f.write(json.dumps({"emitted_at": f"{day}T10:30:00.000-08:00", **c}) + "\n")
    return d


@pytest.fixture
def home(monkeypatch, tmp_path):
    canon = tmp_path / "phosphor.md"
    canon.write_text(PHOSPHOR)
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_CANON_PHOSPHOR", str(canon))
    monkeypatch.delenv("FAMILIAR_PEOPLE", raising=False)
    monkeypatch.delenv("FAMILIAR_CLOCK", raising=False)
    for name in N.SETTINGS.values():
        monkeypatch.delenv(name, raising=False)
    return tmp_path / "home"


def test_parse_reply_is_lenient():
    assert N.parse_reply('sure: {"idea": "x", "text": "y"} done')["idea"] == "x"
    assert N.parse_reply("NOTHING.") is None
    with pytest.raises(N.Failed):
        N.parse_reply("I could not find one")


def test_fit_keeps_a_card_under_forty_words():
    long = "One two three four five six seven eight nine ten. " * 6
    out = N.fit(long)
    assert len(out.split()) < 40 and out.endswith(".")
    assert len(N.fit("word " * 80).split()) < 40


def test_due_at_and_off(monkeypatch):
    assert N.due_at(N.UNDERTOW) is None
    monkeypatch.setenv("FAMILIAR_UNDERTOW_AT", "off")
    assert N.due_at(N.UNDERTOW) is None
    monkeypatch.setenv("FAMILIAR_UNDERTOW_AT", "18:00")
    assert N.due_at(N.UNDERTOW) == dt.time(18, 0)
    monkeypatch.setenv("FAMILIAR_UNDERTOW_AT", "6pm")
    with pytest.raises(ValueError):
        N.due_at(N.UNDERTOW)


def test_undertow_reads_only_the_days_personal_sessions(home):
    session(home, "personal", DAY, "a", ["agents need to be legible to each other"] * 5)
    session(home, "company", DAY, "c", ["client secret words"])
    session(home, "personal", "2026-12-03", "y", ["yesterday words"])
    fake = Fake(UNDERTOW_REPLY)
    rec = N.compose(N.UNDERTOW, DAY, fake, min_words=10)
    assert rec["day"] == DAY and rec["word"] == "legibility" and rec["agent"] == "phosphor"
    user = fake.requests[0]["messages"][-1]["content"][-1]["text"]
    assert "<familiar_undertow>" in user and "legible to each other" in user
    assert "client secret" not in user and "yesterday words" not in user
    assert fake.requests[0]["system"][0]["text"] == PHOSPHOR             # Phosphor's canon, verbatim
    rows = N._rows(N.requests_path())
    assert rows[0]["trigger"] == N.UNDERTOW and rows[0]["day"] == DAY and rows[0]["ok"] is True
    with pytest.raises(N.NotEnough):
        N.compose(N.UNDERTOW, DAY, fake)                                  # 1500 words wanted by the clock


def test_undertow_nothing_is_written_and_never_shown(home):
    session(home, "personal", DAY, "a", ["words"] * 3)
    rec = N.compose(N.UNDERTOW, DAY, Fake("NOTHING"), min_words=1)
    assert rec["nothing"] is True and rec["text"] is None


def test_morning_star_reads_the_day_before_with_people_and_schedule(home, monkeypatch, tmp_path):
    people = {"people": [
        {"name": "Odessa", "one_line": "Writes about tide clocks.",
         "talks": [{"date": "2026-12-05", "start": "14:10", "end": "14:40", "stage": "Stage 1", "title": "Sims"}]},
        {"name": "Elowen Example", "kind": "attendee", "site_profile": {"line": "Builds vagus tools"}},
    ]}
    pf = tmp_path / "people.json"
    pf.write_text(json.dumps(people))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(pf))
    person_card = {"id": "c1", "kind": "person", "heard": "introduced", "person": {"name": "Elowen Example"}}
    session(home, "personal", DAY, "a", ["we should talk about the vagus paper"] * 4, cards=[person_card])
    fake = Fake(STAR_REPLY)
    rec = N.compose(N.MORNING_STAR, "2026-12-05", fake, min_words=1)
    assert rec["for"] == "2026-12-05" and rec["from"] == DAY
    assert [v["kind"] for v in rec["vectors"]] == ["door", "talk"]       # a null vector is left out
    user = fake.requests[0]["messages"][-1]["content"][-1]["text"]
    assert "vagus paper" in user and "Elowen Example (introduced)" in user
    assert "2:10 PM–2:40 PM · Stage 1 · Odessa · Sims" in user and "Builds vagus tools" in user
    assert N.compose(N.MORNING_STAR, "2026-12-05", Fake("NOTHING"), min_words=1) is None


def test_carries_by_card_or_threshold():
    rec = {"written_at": "w1", "text": "Elowen's paper; Odessa at 2:10.",
           "vectors": [{"kind": "door", "text": "A."}, {"kind": "talk", "text": "B."}]}
    assert N.carries({"kind": N.MORNING_STAR, N.MORNING_STAR: {"written_at": "w1"}}, N.MORNING_STAR, rec)
    assert not N.carries({"kind": N.MORNING_STAR, N.MORNING_STAR: {"written_at": "w0"}}, N.MORNING_STAR, rec)
    assert N.carries({"kind": "day", "day": {"morning_star": {**rec, "text": "A. B."}}}, N.MORNING_STAR, rec)
    assert not N.carries({"kind": "day", "day": {"morning_star": {"written_at": "w0"}}}, N.MORNING_STAR, rec)
    assert not N.carries({"kind": "day", "day": {"morning_star": None}}, N.MORNING_STAR, rec)
    assert not N.carries({"kind": "day", "day": {"morning_star": rec}}, N.UNDERTOW, rec)


def test_night_main_writes_refuses_again_and_prints(home, monkeypatch, capsys):
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:30:00-08:00")
    session(home, "personal", DAY, "a", ["words"] * 3)
    args = Namespace(what="undertow", day=None, again=False, dry=False)
    assert N.night_main(args, backend=Fake(UNDERTOW_REPLY)) == 0
    assert N.undertow(DAY)["word"] == "legibility"
    assert N.night_main(args, backend=Fake(UNDERTOW_REPLY)) == 2            # one a day unless --again
    first = N.undertow(DAY)["written_at"]
    assert N.night_main(Namespace(what="undertow", day=None, again=False, dry=True),
                        backend=Fake(UNDERTOW_REPLY)) == 0
    assert N.undertow(DAY)["written_at"] == first                          # --print writes nothing
    assert N.night_main(Namespace(what="undertow", day=None, again=True, dry=False),
                        backend=Fake(UNDERTOW_REPLY)) == 0
    assert N.undertow(DAY)["written_at"] != first
    capsys.readouterr()
    assert N.night_main(Namespace(what="status", day=None, again=False, dry=False)) == 0
    out = json.loads(capsys.readouterr().out)
    assert out[f"undertow:{DAY}"]["shown"] == [] and out["undertow_at"] == "off"


def test_default_day_is_the_next_morning():
    assert N.default_day(N.MORNING_STAR, dt.datetime(2026, 12, 4, 23, 0)) == "2026-12-05"
    assert N.default_day(N.MORNING_STAR, dt.datetime(2026, 12, 5, 2, 0)) == "2026-12-05"
    assert N.default_day(N.UNDERTOW, dt.datetime(2026, 12, 4, 23, 0)) == DAY


def test_clock_reads_a_simulated_time(monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-04T17:59:58-08:00")
    now = clock.now()
    assert now.astimezone(dt.timezone(dt.timedelta(hours=-8))).strftime("%Y-%m-%d %H:%M") == "2026-12-04 17:59"
    monkeypatch.setenv("FAMILIAR_CLOCK", "2026-12-04 17:59")
    with pytest.raises(ValueError):
        clock.check()


class FakeLive:
    def __init__(self, sid, realm="personal", ai_out=False, started_at="2026-12-04T08:00:00.000-08:00"):
        self.sid, self.realm, self.ai_out = sid, realm, ai_out
        self.producer, self.stopping, self.stopped = object(), False, False
        self.meta = {"started_at": started_at}
        self.shown, self.ids = [], []
        self.out_after_show = False
        self.fail = 0                                       # sends the phone does not take
        self.draws = True                                   # the phone reports each card it is sent `rendered`
        self.held_sent = set()                              # cards the phone now attached was sent (server.Live)
        self.lines_heard = 0                                # final lines heard in the session so far

    async def show_night(self, msg, ready, drawn=None):
        if not ready(self):
            return False
        if self.fail:
            self.fail -= 1
            return False
        kind = msg["kind"]
        self.shown.append((kind, msg["text"], {kind: msg[kind]}))
        self.ids.append(msg["id"])
        self.held_sent.add(msg["id"])
        if self.out_after_show:                             # he goes off the record while the card goes out
            self.ai_out = True
        if self.draws and drawn is not None:
            drawn()
        return True


class FakeHub:
    def __init__(self, *lives):
        self.live = {x.sid: x for x in lives}


def test_clock_shows_each_once_on_the_record_and_waits_for_threshold(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:00:30-08:00")
    N.write(N.UNDERTOW, DAY, {"day": DAY, "written_at": "u1", "idea": "i", "word": "w", "text": "The undertow."})
    N.write(N.MORNING_STAR, DAY, {"for": DAY, "from": "2026-12-03", "written_at": "2026-12-04T03:00:05.000-08:00",
                                  "text": "Star.", "vectors": [{"kind": "door", "text": "Star."}]})
    out = FakeLive("s0", ai_out=True, started_at="2026-12-04T07:00:00.000-08:00")   # an older one, off the record
    company, on = FakeLive("s1", realm="company", started_at="2026-12-04T09:00:00.000-08:00"), FakeLive("s2")
    nc = N.NightClock(FakeHub(out, company, on))

    async def go():
        await nc.maybe_show(clock.now())                    # just eligible: neither shows yet
        assert on.shown == []
        nc.since["s2"] -= N.SETTLE
        await nc.maybe_show(clock.now())                    # the Undertow after SETTLE, the Morning Star not yet
        assert [s[0] for s in on.shown] == [N.UNDERTOW] and on.shown[0][2][N.UNDERTOW]["word"] == "w"
        nc.since["s2"] -= N.GRACE
        await nc.maybe_show(clock.now())
        await nc.maybe_show(clock.now())
        assert [s[0] for s in on.shown] == [N.UNDERTOW, N.MORNING_STAR]
        assert out.shown == [] and company.shown == []      # never off the record, never in a company session

    asyncio.run(go())


def test_clock_skips_a_morning_star_threshold_carried(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T09:00:00-08:00")
    rec = {"for": DAY, "from": "2026-12-03", "written_at": "2026-12-04T03:00:05.000-08:00", "text": "Star.",
           "vectors": [{"kind": "door", "text": "Star."}]}
    N.write(N.MORNING_STAR, DAY, rec)
    session(home, "personal", DAY, "t", [], cards=[{"id": "c1", "kind": "day", "text": "Friday. Star.",
                                                    "day": {"morning_star": rec}}])
    on = FakeLive("s2")
    nc = N.NightClock(FakeHub(on))

    async def go():
        await nc.maybe_show(clock.now())
        nc.since["s2"] -= N.GRACE + 1
        await nc.maybe_show(clock.now())

    asyncio.run(go())
    assert on.shown == []


def test_clock_writes_when_due_and_retries_a_failure(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:00:01-08:00")
    monkeypatch.setenv("FAMILIAR_UNDERTOW_AT", "18:00")
    session(home, "personal", DAY, "a", ["word"] * 1600)
    backends = [Fake("", ok=False), Fake(UNDERTOW_REPLY)]
    nc = N.NightClock(FakeHub(), backend_factory=lambda: backends.pop(0))

    async def go():
        nc.maybe_write(clock.now())
        await nc.writing
        assert N.undertow(DAY) is None and nc.attempts[(N.UNDERTOW, DAY)] == 1
        nc.next_look.clear()
        nc.maybe_write(clock.now())
        await nc.writing
        assert N.undertow(DAY)["word"] == "legibility"
        nc.maybe_write(clock.now())                         # written: never again that day
        assert nc.writing.done()

    asyncio.run(go())


def test_morning_star_takes_his_picks_and_what_he_kept_when_those_seams_are_here(home, monkeypatch):
    import sys
    import types

    zone = dt.timezone(dt.timedelta(hours=-8))

    class Item:
        def __init__(self, ident, hour, label, title="", stage="Stage 2"):
            self.id, self.label, self.title, self.stage = ident, label, title, stage
            self.starts_at = dt.datetime(2026, 12, 5, hour, 10, tzinfo=zone)
            self.ends_at = self.starts_at + dt.timedelta(minutes=30)
            self.date = "2026-12-05"

    picked = Item("138", 15, "Perrin Garrow", "Shared minds")
    myday = types.ModuleType("familiar.myday")
    myday.programme = lambda: [Item("137", 14, "Odessa"), picked]
    myday.load = lambda: types.SimpleNamespace(on=lambda day: [picked] if day == "2026-12-05" else [])
    afterglow = types.ModuleType("familiar.afterglow")
    afterglow.kept = lambda realm, day: [{"from": f"{day}T15:40:00-08:00", "to": f"{day}T15:58:00-08:00",
                                          "who": "Perrin", "glow": "memory by consent", "door": "who keeps the keys?"}]
    monkeypatch.setitem(sys.modules, "familiar.myday", myday)
    monkeypatch.setitem(sys.modules, "familiar.afterglow", afterglow)
    session(home, "personal", DAY, "a", ["words"] * 3)
    fake = Fake(STAR_REPLY)
    N.compose(N.MORNING_STAR, "2026-12-05", fake, min_words=1)
    user = fake.requests[0]["messages"][-1]["content"][-1]["text"]
    assert "- 2:10 PM–2:40 PM · Stage 2 · Odessa" in user
    assert "- [his pick] 3:10 PM–3:40 PM · Stage 2 · Perrin Garrow · Shared minds" in user
    kept = "<kept_afterglows>\n- 15:40–15:58 with Perrin; glowed: memory by consent; open door: who keeps the keys?"
    assert kept in user

    def broken(realm, day):
        raise RuntimeError("not today")

    afterglow.kept = broken
    myday.programme = lambda: (_ for _ in ()).throw(RuntimeError("no file"))
    fake = Fake(STAR_REPLY)
    N.compose(N.MORNING_STAR, "2026-12-05", fake, min_words=1)           # another seat's failure costs its block
    user = fake.requests[0]["messages"][-1]["content"][-1]["text"]
    assert "<kept_afterglows>" not in user and "(no schedule)" in user


STAR_AT_3 = {"for": DAY, "from": "2026-12-03", "written_at": "2026-12-04T03:00:05.000-08:00", "text": "Star.",
             "vectors": [{"kind": "door", "text": "Star."}]}


def test_clock_shows_nothing_more_once_he_goes_off_the_record_in_the_same_look(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:30:00-08:00")
    N.write(N.UNDERTOW, DAY, {"day": DAY, "written_at": "u1", "idea": "i", "word": "w", "text": "The undertow."})
    N.write(N.MORNING_STAR, DAY, STAR_AT_3)
    on = FakeLive("s2")
    on.out_after_show = True
    nc = N.NightClock(FakeHub(on))

    async def go():
        await nc.maybe_show(clock.now())
        nc.since["s2"] -= N.GRACE + 1
        await nc.maybe_show(clock.now())                    # the Undertow goes out, then he is off: no Morning Star

    asyncio.run(go())
    assert [s[0] for s in on.shown] == [N.UNDERTOW]


def test_morning_star_greets_the_first_start_or_resume_from_four(home, monkeypatch):
    """(3) A session left open overnight still gets its Morning Star: at its first resume from 04:00, never before."""
    N.write(N.MORNING_STAR, DAY, STAR_AT_3)
    overnight = FakeLive("s1", started_at="2026-12-03T22:00:00.000-08:00")
    nc = N.NightClock(FakeHub(overnight))

    async def look(at):
        monkeypatch.setenv("FAMILIAR_CLOCK", at)
        await nc.maybe_show(clock.now())
        nc.since["s1"] -= N.GRACE + 1
        await nc.maybe_show(clock.now())

    asyncio.run(look(f"{DAY}T03:30:00-08:00"))              # on screen since before four: not its morning
    asyncio.run(look(f"{DAY}T07:30:00-08:00"))              # still the same spell: not yet
    assert overnight.shown == []
    overnight.producer = object()                           # he opens the app: the session resumes
    asyncio.run(look(f"{DAY}T07:31:00-08:00"))
    asyncio.run(look(f"{DAY}T07:40:00-08:00"))
    assert [s[0] for s in overnight.shown] == [N.MORNING_STAR]


def test_clock_counts_a_failed_write_and_never_replaces_one_written_by_hand(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:00:01-08:00")
    monkeypatch.setenv("FAMILIAR_UNDERTOW_AT", "18:00")
    session(home, "personal", DAY, "a", ["word"] * 1600)
    nc = N.NightClock(FakeHub(), backend_factory=lambda: Fake(UNDERTOW_REPLY))

    def full_disk(kind, day, record):
        raise OSError(28, "No space left on device")

    async def go():
        monkeypatch.setattr(N, "write", full_disk)
        nc.maybe_write(clock.now())
        await nc.writing
        assert nc.attempts[(N.UNDERTOW, DAY)] == 1 and (N.UNDERTOW, DAY) in nc.next_look
        nc.maybe_write(clock.now())                         # waits RETRY: no request bought on the next look
        assert nc.writing.done()
        monkeypatch.undo()
        monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:00:01-08:00")
        monkeypatch.setenv("FAMILIAR_HOME", str(home))
        monkeypatch.setenv("FAMILIAR_CANON_PHOSPHOR", str(home.parent / "phosphor.md"))
        nc.next_look.clear()
        real_compose = N.compose

        def compose_while_hand_writes(kind, day, backend=None, **kw):
            rec = real_compose(kind, day, backend, **kw)
            N.write(kind, day, {"day": day, "written_at": "by-hand", "text": "By hand."})
            return rec

        monkeypatch.setattr(N, "compose", compose_while_hand_writes)
        nc.maybe_write(clock.now())
        await nc.writing
        assert N.undertow(DAY)["written_at"] == "by-hand"      # the clock's reply never replaces it

    asyncio.run(go())


def test_a_clock_that_is_not_a_time_is_refused(monkeypatch):
    monkeypatch.setenv("FAMILIAR_CLOCK", "nan")
    with pytest.raises(ValueError):
        N.check_settings()


def test_a_no_ais_gap_is_neither_counted_nor_listed(home, monkeypatch):
    """W15 Rules' gaps (a stand-in `familiar.rules` until it is on main): nothing inside one reaches a night card."""
    import sys
    import types

    rules = types.ModuleType("familiar.rules")
    rules.gaps = lambda events: [(e["from"], e["to"]) for e in events if e.get("reason") == "no_ais"]
    rules.visible = lambda rows, found, key="emitted_at": [r for r in rows if not any(a <= str(r.get(key)) < b
                                                                                    for a, b in found)]
    monkeypatch.setitem(sys.modules, "familiar.rules", rules)
    card = {"id": "c1", "kind": "person", "person": {"name": "Wren Checkpoint"}, "heard": "introduced",
            "emitted_at": f"{DAY}T10:00:05.000-08:00"}
    d = session(home, "personal", DAY, "a", [f"one w{i}" for i in range(10)], cards=[card])
    assert N.words_heard(DAY) == 20 and N._carded([d], DAY) == ["Wren Checkpoint (introduced)"]
    (d / "events.jsonl").write_text(json.dumps({"kind": "ai_out", "reason": "no_ais",
                                                "from": f"{DAY}T10:00:00.000-08:00",
                                                "to": f"{DAY}T10:00:08.000-08:00"}) + "\n")
    assert N.words_heard(DAY) == 4 and N._carded([d], DAY) == []
    user = N.user_turn(N.UNDERTOW, DAY)
    assert "one w8" in user and "one w9" in user and not any(f"one w{i}\n" in user for i in range(8))


# --- the merge review's repairs (familiar-merge, night-8890129) -------------------------------------------------------

UNDERTOW_REC = {"day": DAY, "written_at": "2026-12-04T18:00:05.000-08:00", "idea": "i", "word": "w",
                "text": "The undertow."}


def test_clock_asks_nothing_while_a_personal_session_is_off_the_record(home, monkeypatch):
    """(1, Fable's) No request while he is off the record: held, not counted, and made once he is back."""
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:00:01-08:00")
    monkeypatch.setenv("FAMILIAR_UNDERTOW_AT", "18:00")
    session(home, "personal", DAY, "a", ["word"] * 1600)
    fake, out = Fake(UNDERTOW_REPLY), FakeLive("s0", ai_out=True)
    nc = N.NightClock(FakeHub(out), backend_factory=lambda: fake)

    async def go():
        nc.maybe_write(clock.now())
        if nc.writing is not None:
            await nc.writing
        assert fake.requests == [] and N.undertow(DAY) is None and not nc.attempts   # held, and not a failure
        out.ai_out = False
        nc.next_look.clear()
        nc.maybe_write(clock.now())
        await nc.writing
        assert len(fake.requests) == 1 and N.undertow(DAY)["word"] == "legibility"

    asyncio.run(go())


def test_a_session_left_open_overnight_counts_on_the_day_its_words_were_heard(home):
    """(2, Fable's) A session begun on the 3rd and never Ended: what it heard on the 4th is the 4th's."""
    d = session(home, "personal", "2026-12-03", "open", ["thursday words"] * 5)     # started Thursday, never Ended
    with open(d / "transcript.jsonl", "a") as f:
        for i in range(400):
            f.write(json.dumps({"id": f"u{i}", "text": "friday legible words here", "final": True,
                                "emitted_at": f"{DAY}T11:{i // 60:02d}:{i % 60:02d}.000-08:00"}) + "\n")
    assert N.words_heard(DAY) == 1600
    fake = Fake(UNDERTOW_REPLY)
    assert N.compose(N.UNDERTOW, DAY, fake)["word"] == "legibility"                  # the clock's 1,500 words are there
    assert "friday legible words here" in fake.requests[0]["messages"][-1]["content"][-1]["text"]
    fake = Fake(STAR_REPLY)
    assert N.compose(N.MORNING_STAR, "2026-12-05", fake) is not None                 # and the next morning's 300
    assert "friday legible words here" in fake.requests[0]["messages"][-1]["content"][-1]["text"]


def test_each_day_gets_only_its_own_words_typed_lines_and_people(home, monkeypatch):
    """(2, Astra's repair check 1) One session paused and resumed across midnight: each card reads only its day."""
    thu, fri = "2026-12-03", DAY
    d = session(home, "personal", thu, "open", [])
    rows = []
    for day, tag, hour in ((thu, "thu", "21"), (fri, "fri", "09")):
        for i in range(4):
            rows.append(("transcript.jsonl", {"id": f"{tag}{i}", "text": f"{tag}-heard-{i}", "final": True,
                                              "emitted_at": f"{day}T{hour}:00:0{i}-08:00"}))
        rows.append(("events.jsonl", {"kind": "say", "text": f"{tag}-typed", "at": f"{day}T{hour}:01:00-08:00"}))
        rows.append(("cards.jsonl", {"id": f"p{tag}", "kind": "person", "heard": "introduced",
                                     "person": {"name": f"Person {tag}"}, "emitted_at": f"{day}T{hour}:02:00-08:00"}))
    for name, row in rows:
        with open(d / name, "a") as f:
            f.write(json.dumps(row) + "\n")
    meta = json.loads((d / "session.json").read_text())
    (d / "session.json").write_text(json.dumps({**meta, "stopped_at": None}))
    assert N.words_heard(thu) == 4 and N.words_heard(fri) == 4
    for kind, day, mine, other in ((N.UNDERTOW, fri, "fri", "thu"), (N.MORNING_STAR, "2026-12-05", "fri", "thu"),
                                   (N.MORNING_STAR, fri, "thu", "fri"), (N.UNDERTOW, thu, "thu", "fri")):
        fake = Fake(UNDERTOW_REPLY if kind == N.UNDERTOW else STAR_REPLY)
        N.compose(kind, day, fake, min_words=1)
        user = fake.requests[0]["messages"][-1]["content"][-1]["text"]
        assert f"{mine}-heard-3" in user and f"{mine}-typed" in user, (kind, day)
        assert f"{other}-heard" not in user and f"{other}-typed" not in user, (kind, day)
        if kind == N.MORNING_STAR:
            assert f"Person {mine} (introduced)" in user and f"Person {other}" not in user


def test_a_card_the_phone_took_is_never_shown_again_whatever_folder_holds_it(home, monkeypatch):
    """(2, Astra's repair check 1) A record taken in a session older than yesterday: after a restart it is not
    shown again, and `familiar night status` names the card."""
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:30:00-08:00")
    N.write(N.UNDERTOW, DAY, UNDERTOW_REC)
    old = FakeLive("s-old", started_at="2026-12-01T09:00:00.000-08:00")   # open since three days ago
    nc = N.NightClock(FakeHub(old))

    async def go(nc, live):
        await nc.maybe_show(clock.now())
        nc.since[live.sid] -= N.SETTLE + 1
        await nc.maybe_show(clock.now())

    asyncio.run(go(nc, old))
    assert old.ids == [N.card_id(N.UNDERTOW, UNDERTOW_REC)]
    fresh = FakeLive("s-new", started_at=f"{DAY}T18:10:00.000-08:00")
    asyncio.run(go(N.NightClock(FakeHub(fresh)), fresh))      # a restarted server, a new session
    assert fresh.shown == []
    assert N.status(DAY)[f"undertow:{DAY}"]["shown"] == old.ids


def test_only_the_newest_session_is_shown_a_night_card(home, monkeypatch):
    """(4, Astra's repair check 2) An ended engine still uploading beside the current one: each card once, to the
    current session; while the newest is off the record, the older one is never chosen."""
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:30:00-08:00")
    N.write(N.UNDERTOW, DAY, UNDERTOW_REC)
    N.write(N.MORNING_STAR, DAY, STAR_AT_3)
    draining = FakeLive("s-ended", started_at=f"{DAY}T08:00:00.000-08:00")
    current = FakeLive("s-now", started_at=f"{DAY}T18:20:00.000-08:00", ai_out=True)
    nc = N.NightClock(FakeHub(draining, current))

    async def looks():
        for _ in range(3):
            await nc.maybe_show(clock.now())
            for sid in nc.since:
                nc.since[sid] -= N.GRACE + 1

    asyncio.run(looks())
    assert draining.shown == [] and current.shown == []      # the newest is off the record: nobody
    current.ai_out = False
    asyncio.run(looks())
    assert sorted(s[0] for s in current.shown) == sorted(N.KINDS) and draining.shown == []


def test_a_send_the_phone_did_not_take_is_sent_again_with_the_same_id(home, monkeypatch):
    """(5, with Fakes) A failed send leaves the record pending; the next look, or a restarted clock, sends it again."""
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:30:00-08:00")
    N.write(N.UNDERTOW, DAY, UNDERTOW_REC)
    live = FakeLive("s2")
    live.fail = 1

    async def go(nc):
        await nc.maybe_show(clock.now())
        nc.since["s2"] -= N.SETTLE + 1
        await nc.maybe_show(clock.now())

    asyncio.run(go(N.NightClock(FakeHub(live))))
    assert live.shown == [] and N.delivered(N.UNDERTOW, UNDERTOW_REC) == []
    asyncio.run(go(N.NightClock(FakeHub(live))))            # restarted
    assert live.ids == [N.card_id(N.UNDERTOW, UNDERTOW_REC)] == N.delivered(N.UNDERTOW, UNDERTOW_REC)


# real sockets: the server's own Live, its publishing lock and its sends

START = {"type": "start", "realm": "personal", "agent": "gregorovich", "input": "file", "sample_rate": 16000}


async def until(ws, seen, pred, timeout=8.0):
    """The first message, already seen or still to come, that `pred` takes."""
    for m in seen:
        if pred(m):
            return m

    async def go():
        while True:
            msg = await ws.receive_json()
            seen.append(msg)
            if pred(msg):
                return msg
    return await asyncio.wait_for(go(), timeout)


async def phone(tmp_path, body, listener=None):
    """A real hub and a phone in a personal session; `body(hub, client, ws, seen)`; the session stopped after."""
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": []}))
    hub = server.Hub(lambda rate: engines.ScriptStt(ref, rate), listener)
    async with TestClient(TestServer(server.build_app(hub))) as client:
        ws = await client.ws_connect("/ws")
        await ws.send_json(START)
        seen: list[dict] = []
        await until(ws, seen, lambda m: m["type"] == "started")
        out = await body(hub, client, ws, seen)
        ws = out.pop("ws", ws) if isinstance(out, dict) else ws
        await ws.send_json({"type": "stop"})
        await until(ws, seen, lambda m: m["type"] == "stopped", timeout=15)
        return out


async def ready_to_show(nc, live, wait=N.GRACE):
    await nc.maybe_show(clock.now())
    nc.since[live.sid] -= wait + 1


def night_cards(seen):
    return [m for m in seen if m["type"] == "card" and m["kind"] in N.KINDS]


async def drain(ws, seen, quiet=0.3):
    """Every message that arrives until none has for `quiet` seconds."""
    with contextlib.suppress(asyncio.TimeoutError):
        while True:
            seen.append(await asyncio.wait_for(ws.receive_json(), quiet))


def test_a_card_queued_behind_a_slow_send_waits_while_he_is_off_the_record(home, monkeypatch, synthetic_canon,
                                                                          tmp_path):
    """(6, Astra's repair check 4) A status send holds the lock, each night card queues behind it, he goes Off the
    record: no card while out, exactly one of each once he is back."""
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:30:00-08:00")
    N.write(N.UNDERTOW, DAY, UNDERTOW_REC)
    N.write(N.MORNING_STAR, DAY, STAR_AT_3)

    async def body(hub, client, ws, seen):
        live = next(iter(hub.live.values()))
        nc = N.NightClock(hub)
        await ready_to_show(nc, live)
        await live.lock.acquire()                           # a status send under way
        showing = asyncio.create_task(nc.maybe_show(clock.now()))
        await asyncio.sleep(0.05)
        going = asyncio.create_task(live.go_out())          # Off the record while the card waits for the lock
        await asyncio.sleep(0.05)
        live.lock.release()
        await showing
        await going
        await until(ws, seen, lambda m: m.get("kind") == "ai_out")
        await nc.maybe_show(clock.now())                    # a look while out
        assert night_cards(seen) == [] and N.delivered(N.UNDERTOW, UNDERTOW_REC) == []
        await live.come_in()
        await ready_to_show(nc, live)
        await nc.maybe_show(clock.now())
        await until(ws, seen, lambda m: m["type"] == "card" and m["kind"] == N.MORNING_STAR)
        return {"seen": seen}

    seen = asyncio.run(phone(tmp_path, body))["seen"]
    out_at = next(i for i, m in enumerate(seen) if m.get("kind") == "ai_out")
    in_at = next(i for i, m in enumerate(seen) if m.get("kind") == "ai_in")
    cards = [(i, m) for i, m in enumerate(seen) if m["type"] == "card" and m["kind"] in N.KINDS]
    assert sorted(m["kind"] for _, m in cards) == sorted(N.KINDS) and all(i > in_at > out_at for i, _ in cards)


def test_a_failed_send_is_sent_again_after_a_reconnect_and_a_restart_with_the_same_id(home, monkeypatch,
                                                                                      synthetic_canon, tmp_path):
    """(5, Astra's repair check 3) For each kind: the phone does not take the send, reconnects, the clock restarts,
    and the card arrives once, under the id it was stored with, stored once."""
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:30:00-08:00")
    N.write(N.UNDERTOW, DAY, UNDERTOW_REC)
    real_send, failed, blocked = server.Conn.send, [], [True]

    async def flaky(conn, msg):
        if msg.get("type") == "card" and msg.get("kind") in N.KINDS and blocked[0]:
            failed.append(msg["id"])
            return False
        return await real_send(conn, msg)

    monkeypatch.setattr(server.Conn, "send", flaky)

    async def body(hub, client, ws, seen):
        live, got = next(iter(hub.live.values())), []
        for kind, record in ((N.UNDERTOW, UNDERTOW_REC), (N.MORNING_STAR, STAR_AT_3)):
            N.write(kind, DAY, record)
            blocked[0] = True
            nc = N.NightClock(hub)
            await ready_to_show(nc, live)
            await nc.maybe_show(clock.now())
            assert failed[-1] == N.card_id(kind, record) and N.delivered(kind, record) == []
            await ws.close()
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "resume", "session_id": live.sid})
            seen = []
            await until(ws, seen, lambda m: m["type"] == "resumed")
            blocked[0] = False
            nc = N.NightClock(hub)                          # restarted
            await ready_to_show(nc, live)
            await nc.maybe_show(clock.now())
            got.append(await until(ws, seen, lambda m, k=kind: m["type"] == "card" and m["kind"] == k))
            assert len(night_cards(seen)) == 1
            await ws.send_json({"type": "rendered", "id": got[-1]["id"]})   # his phone draws it, as the app does
            await asyncio.sleep(0.1)
        return {"got": got, "ws": ws, "sid": live.sid}

    out = asyncio.run(phone(tmp_path, body))
    assert [m["id"] for m in out["got"]] == sorted(set(failed), key=failed.index)   # the stored id, once each
    stored = [c for c in D.read_jsonl(next(home.glob(f"personal/sessions/*/{out['sid']}")) / "cards.jsonl")
              if c.get("kind") in N.KINDS]
    assert [c["id"] for c in stored] == [m["id"] for m in out["got"]]               # stored once each, never twice


def test_a_like_on_a_night_card_reaches_neither_the_listener_nor_the_digest(home, monkeypatch, synthetic_canon,
                                                                            tmp_path):
    """(7) Phosphor's night cards are not the room listener's: a LIKE on one never reaches its next request, and the
    digest never lists one as the agent's own card."""
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:30:00-08:00")
    N.write(N.UNDERTOW, DAY, UNDERTOW_REC)
    N.write(N.MORNING_STAR, DAY, STAR_AT_3)
    reacts: list[str] = []

    async def body(hub, client, ws, seen):
        live = next(iter(hub.live.values()))
        put = live.lis_q.put_nowait
        live.lis_q.put_nowait = lambda item: (reacts.append(item[1][0]) if item and item[0] == "react" else None,
                                              put(item))
        nc = N.NightClock(hub)
        await ready_to_show(nc, live)
        await nc.maybe_show(clock.now())
        for kind in N.KINDS:
            card = await until(ws, seen, lambda m, k=kind: m["type"] == "card" and m["kind"] == k)
            await ws.send_json({"type": "react", "id": card["id"], "verdict": "like", "ref": kind})
            await until(ws, seen, lambda m, k=kind: m.get("kind") == "react" and m.get("ref") == k)
        for text in ("one", "two", "three"):                # the fake listener cards every third trigger
            await ws.send_json({"type": "say", "text": text})
        theirs = await until(ws, seen, lambda m: m["type"] == "card" and m["kind"] not in N.KINDS, timeout=10)
        await ws.send_json({"type": "react", "id": theirs["id"], "verdict": "like", "ref": "l"})
        await until(ws, seen, lambda m: m.get("kind") == "react" and m.get("ref") == "l")
        return {"theirs": theirs["id"], "sid": live.sid}

    out = asyncio.run(phone(tmp_path, body, listener=lambda info: engines.FakeListener()))
    assert reacts == [out["theirs"]]
    rows = "\n".join(D.session_rows(next(home.glob(f"personal/sessions/*/{out['sid']}"))))
    assert "The undertow." not in rows and "Star." not in rows and "(your card, comment)" in rows


def test_by_hand_reads_the_deploys_settings_or_refuses_a_bare_morning_star(home, monkeypatch, tmp_path):
    """(8) On the deploy, `familiar night morning-star` takes the server's people file and event (deploy.json, then
    serve.sh's defaults); with no people file anywhere it refuses, so no bare record stands in the clock's way."""
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T07:00:00-08:00")
    monkeypatch.setattr(os, "environ", {k: v for k, v in os.environ.items() if k not in ("FAMILIAR_EVENT",)})
    session(home, "personal", "2026-12-03", "a", ["the vagus paper"] * 3)
    args = Namespace(what="morning-star", day=None, again=False, dry=False)
    monkeypatch.setattr(N, "DEPLOY_ROOT", tmp_path / "nowhere")
    assert N.night_main(args, backend=Fake(STAR_REPLY)) == 2 and N.morning_star(DAY) is None
    people = tmp_path / "people.json"
    people.write_text(json.dumps({"people": [{"name": "Mara Example", "one_line": "Builds reefs."}]}))
    root = tmp_path / "root"
    root.mkdir()
    (root / "deploy.json").write_text(json.dumps({"sha": "x", "home": str(home), "env": {"FAMILIAR_EVENT": "Reefcon"}}))
    (root / "serve.sh").write_text(f'export FAMILIAR_PEOPLE="${{FAMILIAR_PEOPLE:-{people}}}"\n'
                                   'export FAMILIAR_EVENT="${FAMILIAR_EVENT:-the Harbor Conference}"\n')
    monkeypatch.setattr(N, "DEPLOY_ROOT", root)
    fake = Fake(STAR_REPLY)
    assert N.night_main(args, backend=fake) == 0 and N.morning_star(DAY) is not None
    user = fake.requests[0]["messages"][-1]["content"][-1]["text"]
    assert "Mara Example" in user and "at Reefcon" in user


# --- the verification's five gaps (familiar-merge, night-3c63533) -----------------------------------------------------

def test_a_session_closed_by_grace_while_off_the_record_still_holds_the_request(home, monkeypatch, tmp_path):
    """(gap 1) Off the record, then the phone away past GRACE: the server closes the session, yet he is still off the
    record in it (a resume brings it back so). No request until he is back on the record."""
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:00:01-08:00")
    monkeypatch.setenv("FAMILIAR_UNDERTOW_AT", "18:00")
    session(home, "personal", DAY, "a", ["word"] * 1600)
    fake, asked = Fake(UNDERTOW_REPLY), {}

    async def body(hub, client, ws, seen):
        live = next(iter(hub.live.values()))
        nc = N.NightClock(hub, backend_factory=lambda: fake)

        async def look(when):
            nc.maybe_write(clock.now())
            if nc.writing is not None:
                await nc.writing
            asked[when] = len(fake.requests)

        await ws.send_json({"type": "ai_out"})
        await until(ws, seen, lambda m: m.get("kind") == "ai_out")
        await ws.close()                                    # the phone goes quiet, off the record
        await asyncio.sleep(0.1)
        await live.finalize(server.GRACE_REASON)            # 30 minutes on, the server closes it
        assert live.sid not in hub.live
        await look("away")
        ws = await client.ws_connect("/ws")                 # he opens the app: the session comes back, still out
        await ws.send_json({"type": "resume", "session_id": live.sid})
        seen = []
        await until(ws, seen, lambda m: m["type"] == "resumed")
        assert hub.live[live.sid].ai_out
        await look("back, still out")
        await ws.send_json({"type": "ai_in"})
        await until(ws, seen, lambda m: m.get("kind") == "ai_in")
        await look("back on the record")
        return {"ws": ws}

    asyncio.run(phone(tmp_path, body))
    assert asked == {"away": 0, "back, still out": 0, "back on the record": 1}


def test_a_night_card_counts_as_shown_only_once_the_phone_draws_it(home, monkeypatch, synthetic_canon, tmp_path):
    """(gap 2) Sent is not shown. A card the phone never reports `rendered` (its link died unseen) stays pending and
    goes again, the same id, at the next resume; the web panel's render never counts; the phone's does, and then it
    is never sent again."""
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:30:00-08:00")
    N.write(N.UNDERTOW, DAY, UNDERTOW_REC)
    cid = N.card_id(N.UNDERTOW, UNDERTOW_REC)

    async def body(hub, client, ws, seen):
        live = next(iter(hub.live.values()))
        panel = await client.ws_connect("/ws")
        await panel.send_json({"type": "watch", "session_id": live.sid})
        nc = N.NightClock(hub)

        async def resume(ws):
            await ws.close()
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "resume", "session_id": live.sid})
            seen = []
            await until(ws, seen, lambda m: m["type"] == "resumed")
            await ready_to_show(nc, live, N.SETTLE)
            await nc.maybe_show(clock.now())
            await drain(ws, seen)
            return ws, seen

        await ready_to_show(nc, live, N.SETTLE)
        await nc.maybe_show(clock.now())
        await until(ws, seen, lambda m: m.get("id") == cid)          # sent; never drawn
        await panel.send_json({"type": "rendered", "id": cid})        # drawn by the web panel: not his phone
        await asyncio.sleep(0.1)
        await nc.maybe_show(clock.now())                              # the same phone is not sent it twice
        await drain(ws, seen)
        assert N.delivered(N.UNDERTOW, UNDERTOW_REC) == [] and [m["id"] for m in night_cards(seen)] == [cid]
        ws, seen = await resume(ws)                                   # the next eligible moment: again, same id
        assert [m["id"] for m in night_cards(seen)] == [cid]
        await ws.send_json({"type": "rendered", "id": cid})           # his phone draws it
        await asyncio.sleep(0.1)
        assert N.delivered(N.UNDERTOW, UNDERTOW_REC) == [cid]
        ws, seen = await resume(ws)
        assert night_cards(seen) == []                                # shown: never again
        await panel.close()
        return {"ws": ws}

    asyncio.run(phone(tmp_path, body))


def test_a_night_card_held_for_the_phone_never_comes_back_at_a_resume_off_the_record(home, monkeypatch,
                                                                                    synthetic_canon, tmp_path):
    """(gap 2, with W14 Talks' held cards) A night card the phone never drew is held for it, and a resume sends held
    cards again (`catch_up`). While he is off the record it does not: back on the record, it comes once, same id."""
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:30:00-08:00")
    N.write(N.UNDERTOW, DAY, UNDERTOW_REC)
    cid = N.card_id(N.UNDERTOW, UNDERTOW_REC)

    async def body(hub, client, ws, seen):
        live = next(iter(hub.live.values()))
        nc = N.NightClock(hub)
        await ready_to_show(nc, live, N.SETTLE)
        await nc.maybe_show(clock.now())
        await until(ws, seen, lambda m: m.get("id") == cid)          # sent; never drawn
        await ws.send_json({"type": "ai_out"})
        await until(ws, seen, lambda m: m.get("kind") == "ai_out")
        await ws.close()
        ws = await client.ws_connect("/ws")                           # back, still off the record
        await ws.send_json({"type": "resume", "session_id": live.sid})
        seen = []
        await until(ws, seen, lambda m: m["type"] == "resumed")
        await nc.maybe_show(clock.now())
        await drain(ws, seen)
        assert night_cards(seen) == [] and cid in live.held_cards     # held, not shown off the record
        await ws.send_json({"type": "ai_in"})
        await until(ws, seen, lambda m: m.get("kind") == "ai_in")
        await ready_to_show(nc, live, N.SETTLE)
        await nc.maybe_show(clock.now())
        await drain(ws, seen)
        assert [m["id"] for m in night_cards(seen)] == [cid]
        await ws.send_json({"type": "rendered", "id": cid})
        await asyncio.sleep(0.1)
        assert N.delivered(N.UNDERTOW, UNDERTOW_REC) == [cid] and cid not in live.held_cards
        return {"ws": ws}

    asyncio.run(phone(tmp_path, body))


def test_an_ended_engine_that_never_draws_a_card_leaves_it_for_his_next_start(home, monkeypatch):
    """(gap 2, with Fakes) An engine he Ended offline, uploading alone, is sent the card but never draws it (its
    messages stay off his screen): the record stays pending, and his next Start shows it, the same id."""
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T19:00:00-08:00")
    N.write(N.UNDERTOW, DAY, UNDERTOW_REC)
    draining = FakeLive("s-ended", started_at=f"{DAY}T15:00:00.000-08:00")
    draining.draws = False
    hub = FakeHub(draining)
    nc = N.NightClock(hub)

    async def look(sid):
        await nc.maybe_show(clock.now())
        nc.since[sid] -= N.SETTLE + 1
        await nc.maybe_show(clock.now())
        await nc.maybe_show(clock.now())

    asyncio.run(look("s-ended"))
    assert N.delivered(N.UNDERTOW, UNDERTOW_REC) == [] and len(draining.ids) == 1   # sent once, not shown
    hub.live.pop("s-ended")
    start = FakeLive("s-next", started_at=f"{DAY}T20:00:00.000-08:00")
    hub.live["s-next"] = start
    asyncio.run(look("s-next"))
    assert start.ids == draining.ids == N.delivered(N.UNDERTOW, UNDERTOW_REC) == [N.card_id(N.UNDERTOW, UNDERTOW_REC)]


def test_off_the_record_during_a_slow_panel_send_never_reaches_the_phone_after(home, monkeypatch, synthetic_canon,
                                                                             tmp_path):
    """(gap 3) The web panel watches and its send is slow; he taps Off the record meanwhile. The phone is never sent
    the card once he is off the record."""
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T18:30:00-08:00")
    N.write(N.UNDERTOW, DAY, UNDERTOW_REC)
    real_send, phone_saw = server.Conn.send, []

    async def slow(conn, msg):
        if msg.get("type") == "card" and msg.get("kind") in N.KINDS:
            if conn.role == "viewer":
                await asyncio.sleep(0.3)
            else:
                phone_saw.append(conn.live.ai_out)
        return await real_send(conn, msg)

    monkeypatch.setattr(server.Conn, "send", slow)

    async def body(hub, client, ws, seen):
        live = next(iter(hub.live.values()))
        panel = await client.ws_connect("/ws")
        await panel.send_json({"type": "watch", "session_id": live.sid})
        await asyncio.sleep(0.1)
        nc = N.NightClock(hub)
        await ready_to_show(nc, live, N.SETTLE)
        showing = asyncio.create_task(nc.maybe_show(clock.now()))
        await asyncio.sleep(0.1)                            # a send under way
        await ws.send_json({"type": "ai_out"})              # he taps Off the record
        await showing
        await until(ws, seen, lambda m: m.get("kind") == "ai_out")
        await panel.close()
        return {}

    asyncio.run(phone(tmp_path, body))
    assert phone_saw in ([], [False]), f"the phone was sent the card with ai_out={phone_saw}"


def test_a_session_on_the_record_all_night_gets_the_morning_star_at_its_first_line_from_four(home, monkeypatch):
    """(gap 4) Left open on the record overnight, the socket never drops, so there is no resume: his first line heard
    from 04:00 is his morning (he is up and talking). Once; never for a line before four, nor without one."""
    N.write(N.MORNING_STAR, DAY, STAR_AT_3)
    s1 = FakeLive("s1", started_at="2026-12-03T22:00:00.000-08:00")
    nc = N.NightClock(FakeHub(s1))

    async def look(at, lines=0):
        monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T{at}-08:00")
        s1.lines_heard += lines
        await nc.maybe_show(clock.now())
        nc.since["s1"] -= N.GRACE + 1
        await nc.maybe_show(clock.now())

    asyncio.run(look("03:30:00", lines=2))                  # talking at half past three: not yet his morning
    asyncio.run(look("04:05:00"))                           # four, and nothing heard since: not yet
    assert s1.shown == []
    asyncio.run(look("06:40:00", lines=1))                  # his first line from four
    asyncio.run(look("06:45:00", lines=3))
    asyncio.run(look("09:00:00", lines=1))
    assert [s[0] for s in s1.shown] == [N.MORNING_STAR]


def _words_to_the_app(home):
    d = session(home, "personal", DAY, "a", ["the room talks about reefs"] * 3)
    with open(d / "transcript.jsonl", "a") as f:
        for i, (at, text) in enumerate((("11:00:00", "App question: how do I end a session?"),
                                        ("11:01:00", "How do I change the voice?"),
                                        ("11:01:05", "App question."),
                                        ("11:02:00", "Feedback item: the cards are too small."),
                                        ("11:03:00", "The reef survey starts Monday."))):
            end = int(at[3:5]) * 60.0 + int(at[6:8]) + 600       # where in the stored audio, as the server writes
            f.write(json.dumps({"id": f"q{i}", "text": text, "final": True, "audio_start": end - 2, "audio_end": end,
                                "emitted_at": f"{DAY}T{at}.000-08:00"}) + "\n")
    with open(d / "events.jsonl", "a") as f:                # typed: a line a later typed label claims, and the room's
        for i, (at, text, to) in enumerate((("11:04:00", "How do I pause?", None), ("11:04:03", "App question.", "app"),
                                            ("11:05:00", "Remind me to call Wren.", None))):
            f.write(json.dumps({"id": f"e{i}", "kind": "say", "text": text, "at": f"{DAY}T{at}.000-08:00",
                                **({"to": to} if to else {})}) + "\n")
    return d


@pytest.mark.parametrize("kind,day", [(N.UNDERTOW, DAY), (N.MORNING_STAR, "2026-12-05")])
def test_his_spoken_words_to_the_app_reach_neither_card_nor_the_digest(home, kind, day):
    """(gap 5) Spoken words to the app (a keyed line, and a line a label after it claimed) are never the room's: left
    out of both cards' requests and of the digest, which share `digest.session_rows`."""
    d = _words_to_the_app(home)
    turn, rows = N.user_turn(kind, day), "\n".join(D.session_rows(d))
    for his in ("how do I end a session", "How do I change the voice", "App question", "the cards are too small",
                "How do I pause?"):
        assert his not in turn and his not in rows
    for room in ("The reef survey starts Monday.", "Remind me to call Wren."):
        assert room in turn and room in rows


def test_a_room_line_my_day_gave_back_stays_in_the_digest_and_both_cards(home, monkeypatch):
    """(gap 5a) "My day." said alone takes the next line; the read finds it was the room's and gives it back. That is
    kept in session.json (`given_back`), so once the session has ended the digest and both cards still read the line
    as the room's ("My day." itself stays his)."""
    from familiar import myday
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T15:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")
    taken = "And Ines Achterberg said alignment is hard."

    def reader(words, typed, at, agent, items):
        return myday.fake_reader(words, typed, at, agent, items)[0], {"at": "", "model": "fake", "trigger": "day",
                                                                      "step": "day", "usd": 0.0, "card_id": None}

    async def go():
        hub = server.Hub(None, None)
        hub.day_reader = reader
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen = []
            await until(ws, seen, lambda m: m["type"] == "started")
            live = next(iter(hub.live.values()))
            await live.emit_line({"text": "My day.", "audio_start": 0.0, "audio_end": 1.0})
            await live.emit_line({"text": taken, "audio_start": 3.0, "audio_end": 6.0})
            await live.emit_line({"text": "Then the panel began.", "audio_start": 7.0, "audio_end": 9.0})
            await until(ws, seen, lambda m: m["type"] == "card" and m.get("kind") == "day")
            await asyncio.sleep(0.2)
            assert live.given_back                                      # the read gave it back
            await ws.send_json({"type": "stop"})
            await until(ws, seen, lambda m: m["type"] == "stopped", timeout=15)
            return live.sid

    sid = asyncio.run(go())
    d = next(home.glob(f"personal/sessions/*/{sid}"))
    today = d.parent.name                                             # its lines carry the real time
    tomorrow = (dt.date.fromisoformat(today) + dt.timedelta(days=1)).isoformat()
    for name, text in (("digest", "\n".join(D.session_rows(d))), ("undertow", N.user_turn(N.UNDERTOW, today)),
                       ("morning_star", N.user_turn(N.MORNING_STAR, tomorrow))):
        assert taken in text and "Then the panel began." in text, name
        assert "My day." not in text, name


@pytest.mark.parametrize("label", ["That's a feedback item.", "That's an app question."])
def test_a_line_given_back_then_claimed_by_his_label_is_his_again(home, monkeypatch, label):
    """(gap 5, the give-back's blocker) "My day." takes a line, its read gives it back to the room, then his label
    claims the line before it (a feedback item, an app question): his again, for good. Out of the digest and both
    cards once the session has ended, and no longer given back, in memory or in session.json."""
    from familiar import myday
    monkeypatch.setenv("FAMILIAR_CLOCK", f"{DAY}T15:00:00-08:00")
    monkeypatch.setenv("FAMILIAR_THRESHOLD", "off")
    taken = "And Ines Achterberg said alignment is hard."
    state = {}

    def reader(words, typed, at, agent, items):
        return myday.fake_reader(words, typed, at, agent, items)[0], {"at": "", "model": "fake", "trigger": "day",
                                                                      "step": "day", "usd": 0.0, "card_id": None}

    async def go():
        hub = server.Hub(None, None)
        hub.day_reader = reader
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen = []
            await until(ws, seen, lambda m: m["type"] == "started")
            live = next(iter(hub.live.values()))
            await live.emit_line({"text": "The room keeps talking about reefs.", "audio_start": 0.0, "audio_end": 2.0})
            await live.emit_line({"text": "My day.", "audio_start": 3.0, "audio_end": 4.0})
            await live.emit_line({"text": taken, "audio_start": 5.0, "audio_end": 8.0})
            await until(ws, seen, lambda m: m["type"] == "card" and m.get("kind") == "day")
            await asyncio.sleep(0.2)
            assert len(live.given_back) == 1 and live.meta.get("given_back") == list(live.given_back)
            await live.emit_line({"text": label, "audio_start": 9.0, "audio_end": 10.0})
            await asyncio.sleep(0.2)
            state.update(mem=set(live.given_back), kept=list(live.meta.get("given_back") or []))
            await ws.send_json({"type": "stop"})
            await until(ws, seen, lambda m: m["type"] == "stopped", timeout=15)
            return live.sid

    sid = asyncio.run(go())
    assert state == {"mem": set(), "kept": []}
    d = next(home.glob(f"personal/sessions/*/{sid}"))
    today = d.parent.name
    tomorrow = (dt.date.fromisoformat(today) + dt.timedelta(days=1)).isoformat()
    for name, text in (("digest", "\n".join(D.session_rows(d))), ("undertow", N.user_turn(N.UNDERTOW, today)),
                       ("morning_star", N.user_turn(N.MORNING_STAR, tomorrow))):
        assert taken not in text and "The room keeps talking about reefs." in text, name
