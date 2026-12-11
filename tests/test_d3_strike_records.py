"""(d3; Merge's verifier, train 91, items 7 and 8) A strike reaches the talks he attended: the struck lines and talk
cards leave every attended record of the session (the open visit's too), the talks never again tell the card writer
a struck card was shown, and a page made from a record whose source holds any of them (one made while recording was
paused) is taken down: its source and forms written empty, its shared copy off the host, never by the strike's lock.
Every name and line is made up; the host is stubbed, nothing reaches a network."""
import asyncio
import datetime as dt
import json
import threading
from pathlib import Path

import pytest

from familiar import attended as fa
from familiar import pages, server, store
from familiar import strike as fstrike
from familiar import talks as ft

Z = dt.timezone(dt.timedelta(hours=-8))
A, B = "2026-12-05-1630-stage-1", "2026-12-05-1700-stage-1"
STORY = "My cousin smuggled a brass lamp across the border in his coat and nobody asked him a thing"
SPEECH = ("Old maps of the harbour drew the tide line where the merchants wanted it and not where the water "
          "stood so we measured the stones")
TOKEN = "tok_" + "a" * 18


def at(h, m, s=0):
    return (dt.datetime(2026, 12, 5, h, m, tzinfo=Z) + dt.timedelta(seconds=s)).isoformat()


def ep(value):
    return dt.datetime.fromisoformat(value).timestamp()


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setenv("FAMILIAR_CLOCK", at(17, 20))
    for name in ("FAMILIAR_PAGES", "FAMILIAR_PAGES_HOST", "FAMILIAR_PAGES_MODEL", "FAMILIAR_PEOPLE",
                 "FAMILIAR_ATTENDED", "FAMILIAR_ROOM_TALK"):
        monkeypatch.delenv(name, raising=False)
    getattr(pages, "_STRUCK", set()).clear()
    yield tmp_path
    getattr(pages, "_STRUCK", set()).clear()           # never left for another file's test in this worker


@pytest.fixture
def host(monkeypatch):
    """The page host, stubbed: every call it is asked for, and whether it answers."""
    calls: list[tuple[str, str]] = []
    up = {"ok": True}

    def call(method, url, body, token, kind="", extra=None):
        calls.append((method, url))
        if not up["ok"]:
            raise pages.HostError("unreachable: stubbed")
        return {}
    monkeypatch.setattr(pages, "_call", call)
    monkeypatch.setattr(pages, "host", lambda: "https://pages.example.test")
    monkeypatch.setattr(pages, "admin_token", lambda: "k")
    return calls, up


def record_a(sid: str) -> dict:
    """A talk he left, finished: his session's lines (the story first) and one of another session's of the same id."""
    lines = [{"start": at(16, 30, 20), "end": at(16, 30, 40), "who": "stage", "text": STORY, "session": sid,
              "id": "t2"}]
    lines += [{"start": at(16, 31, i * 30), "end": at(16, 31, 25 + i * 30), "who": "stage", "text": SPEECH,
               "session": sid, "id": f"t{10 + i}"} for i in range(10)]
    lines.append({"start": at(16, 37), "end": at(16, 37, 8), "who": "room", "text": "The tide tables were wrong.",
                  "session": "s-other", "id": "t2"})
    return {"version": 1, "id": A,
            "talk": {"key": "a", "title": "Harbour Maps", "track": "", "stage": "Stage 1", "kind": "talk",
                     "starts_at": at(16, 30), "ends_at": at(17, 0), "schedule_id": None,
                     "speakers": [{"slug": "wren-ito", "name": "Wren Ito", "links": []}]},
            "visits": [{"id": f"{sid}-1", "session": sid, "session_started_at": at(16, 0), "arrived_at": at(16, 30, 10),
                        "left_at": at(16, 40), "source": "heard", "left": "walked", "off": []},
                       {"id": "s-other-1", "session": "s-other", "session_started_at": at(16, 0),
                        "arrived_at": at(16, 36), "left_at": at(16, 38), "source": "heard", "left": "walked",
                        "off": []}],
            "arrived_at": at(16, 30, 10), "left_at": at(16, 40), "finished": True, "kept": None, "chatham": False,
            "card_ids": [], "gaps": [], "lines": lines,
            "talk_cards": [
                {"id": "c3", "at": at(16, 34), "session": sid, "n": 1, "minutes": 4,
                 "question": "Ask where the oldest chart was drawn.",
                 "lines": [{"agent": "gregorovich", "text": "Who paid for the survey?"}]},
                {"id": "c5", "at": at(16, 38), "session": sid, "n": 2, "minutes": 8,
                 "question": "What did the cousin carry over the border?",
                 "lines": [{"agent": "phosphor", "text": "A brass lamp, in a coat."}]},
                {"id": "c5", "at": at(16, 37, 30), "session": "s-other", "n": 1, "minutes": 1,
                 "question": "Ask about the tide tables.", "lines": []}]}


def record_b(sid: str) -> dict:
    """The talk he is in now (his visit open), with a talk card shown in it."""
    return {"version": 1, "id": B,
            "talk": {"key": "b", "title": "Night Ferries", "track": "", "stage": "Stage 1", "kind": "talk",
                     "starts_at": at(17, 0), "ends_at": at(17, 30), "schedule_id": None,
                     "speakers": [{"slug": "dana-reyes", "name": "Dana Reyes", "links": []}]},
            "visits": [{"id": f"{sid}-2", "session": sid, "session_started_at": at(16, 0), "arrived_at": at(17, 1),
                        "left_at": None, "source": "heard", "left": None, "off": []}],
            "kept": None, "chatham": False, "card_ids": [], "gaps": [], "lines": [],
            "talk_cards": [{"id": "c7", "at": at(17, 12), "session": sid, "n": 1, "minutes": 5,
                            "question": "Was the lamp ever declared?",
                            "lines": [{"agent": "gregorovich", "text": "The cousin's coat again."}]}]}


def attendance(sid: str, talks: ft.SessionTalks | None = None) -> fa.Attendance:
    fa.save(record_a(sid))
    fa.save(record_b(sid))
    talks = talks or ft.SessionTalks(None, ft.Day(None, myday=object()), None)
    return fa.Attendance(sid, talks, lambda a, b: [], confirm=False, started_at=ep(at(16, 0)))


def files_hold(root: Path, word: bytes) -> list[str]:
    return [str(p.relative_to(root)) for p in sorted(root.rglob("*")) if p.is_file() and word in p.read_bytes()]


def a_page(record_id: str = A) -> dict:
    """A page made from the record as it stands (the fake model: no request leaves)."""
    state = pages.make(fa.load(fa.folder() / f"{record_id}.json"), model_name="fake")
    assert state["state"] == "made", state
    return state


def test_a_strike_takes_its_lines_and_talk_cards_from_every_record_of_the_session_the_open_visits_too():
    att = attendance("s1")
    assert att.current is not None and att.record_ids() == [B, A]
    hit = att.strike({"t2", "t99"}, {"c5", "c7"})
    assert [(rid, [x["id"] for x in lines], [c["id"] for c in cards]) for rid, lines, cards in hit] == [
        (B, [], ["c7"]), (A, ["t2"], ["c5"])]
    a, b = fa.load(fa.folder() / f"{A}.json"), fa.load(fa.folder() / f"{B}.json")
    # another session's line and card of the same ids stay; his other lines and cards stay
    assert [(x["session"], x["id"]) for x in a["lines"]][:1] == [("s1", "t10")]
    assert ("s-other", "t2") in {(x["session"], x["id"]) for x in a["lines"]} and len(a["lines"]) == 11
    assert [(c["session"], c["id"]) for c in a["talk_cards"]] == [("s1", "c3"), ("s-other", "c5")]
    assert b["talk_cards"] == [] and b["visits"][0]["left_at"] is None          # the visit is still open
    assert files_hold(fa.folder(), b"cousin") == [] and files_hold(fa.folder(), b"brass") == []
    assert att.strike({"t2"}, {"c5", "c7"}) == []                               # a second time changes nothing


def test_a_card_kept_before_cards_named_their_session_goes_only_from_a_record_of_this_session_alone():
    a = record_a("s1")
    for c in a["talk_cards"]:
        c.pop("session")
    a["talk_cards"] = a["talk_cards"][:2]
    fa.save(a)
    fa.save(record_b("s1"))
    att = fa.Attendance("s1", ft.SessionTalks(None, ft.Day(None, myday=object()), None), lambda x, y: [],
                        confirm=False, started_at=ep(at(16, 0)))
    att.strike(set(), {"c5"})                       # record A has another session's visit: whose card it was is unknown
    assert [c["id"] for c in fa.load(fa.folder() / f"{A}.json")["talk_cards"]] == ["c3", "c5"]
    b = record_b("s1")
    b["talk_cards"][0].pop("session")
    fa.save(b)
    att.strike(set(), {"c7"})                       # record B is his session's alone: it was his
    assert fa.load(fa.folder() / f"{B}.json")["talk_cards"] == []


def test_the_next_talk_card_is_never_told_a_struck_card_was_on_his_phone():
    talks = ft.SessionTalks(None, ft.Day(None, myday=object()), None)
    talk = {"key": "b", "starts_at": at(17, 0), "ends_at": at(17, 30), "stage": "Stage 1"}
    talks.restore([{"kind": ft.KIND, "id": "c7", "question": "Was the lamp ever declared?", "talk": talk,
                    "lines": [{"agent": "gregorovich", "text": "The cousin's coat again."}],
                    "emitted_at": at(17, 12)},
                   {"kind": ft.KIND, "id": "c8", "question": "Ask who ran the ferry.", "talk": talk, "lines": [],
                    "emitted_at": at(17, 16)}])
    talks.strike_cards(["c7"])
    shown = talks.shown["b"]
    assert len(shown) == 2                                                      # no card's number is used again
    assert (shown[0]["question"], shown[0]["lines"]) == (None, []) and shown[1]["question"] == "Ask who ran the ferry."
    assert "lamp" not in json.dumps(talks.shown) and "cousin" not in json.dumps(talks.shown)


def test_a_shared_page_holding_a_struck_line_is_taken_down_its_forms_emptied_and_off_the_host(home, host):
    calls, _ = host
    att = attendance("s1")
    a_page()
    pages.publish(A)
    where = pages.page_dir(A)
    assert {"source.json", "page.html"} <= set(files_hold(where, b"brass"))     # made while he was paused
    [(rid, lines, cards)] = [h for h in att.strike({"t2"}, {"c5", "c7"}) if h[0] == A]
    state = pages.strike_page(rid, lines, [])                                   # its line alone is enough
    assert (state["state"], state["down_reason"], state.get("host_left")) == ("down", "struck", None)
    assert calls[-1] == ("DELETE", f"https://pages.example.test/admin/t/{pages.read_state(A)['token']}")
    for name in pages.STRUCK_FORMS:                                             # written empty, never deleted (Vela)
        assert (where / name).exists() and (where / name).read_bytes() == b"", name
    assert files_hold(home, b"brass") == [] and files_hold(home, b"cousin") == []
    assert pages.due() == []                                                    # never made again by itself
    with pytest.raises(pages.HostError):
        pages.publish(A)                                                        # nor shared again


def test_a_struck_page_keeps_no_quote_in_its_state_or_its_requests(home, host):
    # (Astra on 69f400eb, item 2) the check's line and why, and problems that quote the reply, go too; numbers stay
    att = attendance("s1")
    state = a_page()
    state.update(heard_check={"verdict": "other", "talk": "12", "line": "a brass lamp across the border",
                              "why": "The cousin story is not this talk.", "model": "fake", "usd": 0.01},
                 problems=["five_lines 2 quotes no line: a brass lamp"])
    pages.write_state(state, home)
    log = pages.folder(home) / "requests.jsonl"
    with open(log, "a") as f:
        for rid, bad in ((A, ["five_lines 2 quotes no line: a brass lamp"]), ("other-talk", ["no line: a ferry"])):
            f.write(json.dumps({"at": at(17, 0), "trigger": "page", "record": rid, "usd": 0.02, "ok": False,
                                "problems": bad}) + "\n")
    [(rid, lines, cards)] = [h for h in att.strike({"t2"}, {"c5", "c7"}) if h[0] == A]
    pages.strike_page(rid, lines, [])
    assert files_hold(home, b"brass") == [] and files_hold(home, b"cousin") == []
    kept = pages.read_state(A)
    assert "problems" not in kept and kept["heard_check"] == {"verdict": "other", "talk": "12", "model": "fake",
                                                              "usd": 0.01}
    rows = [json.loads(x) for x in log.read_text().splitlines()]
    assert [(r["record"], r["problems"], r.get("struck"), r["usd"]) for r in rows if r.get("problems") is not None
            and r.get("usd") == 0.02] == [(A, [], True, 0.02), ("other-talk", ["no line: a ferry"], None, 0.02)]


def test_a_page_whose_source_holds_nothing_struck_stands(home, host):
    calls, _ = host
    att = attendance("s1")
    a_page()
    before = {p.name: p.read_bytes() for p in pages.page_dir(A).iterdir()}
    # a line and a talk card the page's source never held
    assert pages.strike_page(A, [{"start": at(16, 45), "end": at(16, 45, 9)}],
                             [{"at": at(16, 39, 59)}]) is None
    assert pages.strike_page(B, [], [{"at": at(17, 12)}]) is None               # a record with no page
    assert not pages.page_dir(B).exists()
    assert {p.name: p.read_bytes() for p in pages.page_dir(A).iterdir()} == before and calls == []
    # a talk card struck that the page holds is enough
    [(_, _, cards)] = [h for h in att.strike(set(), {"c5"}) if h[0] == A]
    assert pages.strike_page(A, [], cards)["down_reason"] == "struck"
    assert calls == []                                                          # never put on the host: no call


def test_a_host_that_cannot_be_reached_never_stops_the_strike_and_the_sweep_tries_again(home, host, capsys):
    calls, up = host
    att = attendance("s1")
    a_page()
    pages.publish(A)
    up["ok"] = False
    [(_, lines, cards)] = [h for h in att.strike({"t2"}, set()) if h[0] == A]
    state = pages.strike_page(A, lines, cards)
    assert (state["state"], state["host_left"]) == ("down", True)
    assert pages.read_state(A)["host_left"] is True and pages.page_dir(A).joinpath("page.html").read_bytes() == b""
    assert '"pages_down_failed"' in capsys.readouterr().err
    up["ok"] = True
    pages.sweep()
    assert "host_left" not in pages.read_state(A) and calls[-1][0] == "DELETE"
    n = len(calls)
    pages.sweep()
    assert len(calls) == n                                                      # once off, never asked again


def test_a_page_composing_across_a_strike_writes_nothing_of_itself(home, host, monkeypatch):
    att = attendance("s1")
    write = pages.fake_doc

    def during(src):                                                # the strike lands while the model writes
        [(rid, lines, cards)] = [h for h in att.strike({"t2"}, {"c5", "c7"}) if h[0] == A]
        assert pages.strike_page(rid, lines, cards)["state"] == "down"
        doc = write(src)
        assert "brass" in json.dumps(doc)                           # it wrote from the copy it read
        return doc
    monkeypatch.setattr(pages, "fake_doc", during)
    state = pages.make(fa.load(fa.folder() / f"{A}.json"), model_name="fake")
    assert (state["state"], state["down_reason"]) == ("down", "struck")
    assert files_hold(home, b"brass") == [] and files_hold(home, b"cousin") == []


def test_a_page_begun_from_a_copy_read_before_a_strike_writes_nothing_and_is_made_from_the_record_as_it_stands(home):
    att = attendance("s1")
    old = fa.load(fa.folder() / f"{A}.json")                       # the maker read it (`due`) ...
    hit = att.strike({"t2"}, {"c5"})                                # ... a strike takes from it ...
    pages.struck_records([rid for rid, _, _ in hit])
    state = pages.make(old, model_name="fake")                     # ... before its page wrote anything
    assert state["state"] == "struck" and not (pages.page_dir(A) / "source.json").exists()
    assert not (pages.page_dir(A) / "page.json").exists()           # so the next pass makes it
    assert [r["id"] for r in pages.due()] == [A]
    assert a_page()["state"] == "made" and files_hold(home, b"brass") == []


def a_reply_quoting(src, words: str) -> str:
    """A model's page whose one line is not found word for word: its problem quotes `words`."""
    doc = pages.fake_doc(src)
    doc["lines"] = [{"text": words, "at": "00:20"}]
    return json.dumps(doc)


USAGE = {"input_tokens": 900, "output_tokens": 300}


@pytest.mark.parametrize("taken_down", [True, False])
def test_a_page_call_out_across_a_strike_keeps_its_numbers_and_none_of_its_words_and_is_never_asked_again(
        home, host, monkeypatch, taken_down):
    # (d3; Astra on 9ea22921, item 6) the strike lands while the model writes; its reply's problem quotes the story.
    # Its row keeps its numbers, quotes nothing, and no retry sends the copy read before the strike (nor the reply).
    att = attendance("s1")
    sent: list[str] = []

    def ask(request):
        sent.append(json.dumps(request))
        if len(sent) == 1:                                      # the strike, as `Live.strike_records` makes it
            pages.struck_records(att.record_ids())
            [(rid, lines, cards)] = [h for h in att.strike({"t2"}, {"c5", "c7"}) if h[0] == A]
            if taken_down:                                      # its page's step has run (else it is still to come)
                assert pages.strike_page(rid, lines, cards)["state"] == "down"
        src = pages.Source(fa.load(fa.folder() / f"{A}.json"))
        return a_reply_quoting(src, "a brass lamp over the border in a coat"), USAGE
    monkeypatch.setattr(pages, "ask", ask)
    state = pages.make(fa.load(fa.folder() / f"{A}.json"), model_name="claude-opus-5-5")
    assert len(sent) == 1 and "brass" in sent[0]                # it was sent the story once, and never again
    rows = [json.loads(x) for x in (pages.folder(home) / "requests.jsonl").read_text().splitlines()]
    assert [(r["record"], r["attempt"], r["problems"], r["struck"], r["input_tokens"]) for r in rows] == [
        (A, 1, [], True, 900)]
    assert rows[0]["usd"] > 0
    if taken_down:
        assert (state["state"], state["down_reason"]) == ("down", "struck")
    else:                                                       # nothing of it written; a later pass makes it
        assert (state["state"], state["tries"], state["usd"]) == ("waiting", 0, rows[0]["usd"])
        assert "problems" not in state and not (pages.page_dir(A) / "doc.json").exists()
        lines = [x for x in record_a("s1")["lines"] if x["id"] == "t2" and x["session"] == "s1"]
        assert pages.strike_page(A, lines, [])["down_reason"] == "struck"   # then its page's step runs
    assert files_hold(home, b"brass") == [] and files_hold(home, b"cousin") == []


def test_a_check_out_across_a_strike_keeps_its_verdict_and_not_its_line(home, host, monkeypatch):
    # (d3; Astra on 9ea22921, item 6) the check quotes a struck line; the page is made from the record as it stands,
    # and the check's answer it keeps holds its verdict and numbers, not the line
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "on")
    att = attendance("s1")

    def ask_check(request):
        pages.struck_records(att.record_ids())
        att.strike({"t2"}, {"c5", "c7"})                        # its page's step comes later: the source is not yet
        return json.dumps({"verdict": "named", "talk": None, "line": "a brass lamp across the border",
                           "why": "The cousin and the lamp are this talk."}), USAGE
    monkeypatch.setattr(pages, "ask_check", ask_check)
    monkeypatch.setattr(pages, "ask", lambda request: (json.dumps(pages.fake_doc(
        pages.Source(fa.load(fa.folder() / f"{A}.json")))), USAGE))
    state = pages.make(fa.load(fa.folder() / f"{A}.json"), model_name="claude-opus-5-5")
    assert state["state"] == "made" and state["heard_check"]["verdict"] == "named"
    assert "line" not in state["heard_check"] and "why" not in state["heard_check"]
    assert files_hold(home, b"brass") == [] and files_hold(home, b"cousin") == []


def test_the_server_strikes_the_records_and_takes_the_page_down_off_its_lock(home, host):
    calls, _ = host
    session = store.Session.create("personal", "gregorovich", "private", "file", home=home, mode="casual")
    live = server.Live(server.Hub(None, None), session, consented=True)
    talks = ft.SessionTalks(None, ft.Day(None, myday=object()), None)
    talks.restore([{"kind": ft.KIND, "id": "c7", "question": "Was the lamp ever declared?", "lines": [],
                    "talk": {"key": "b", "starts_at": at(17, 0), "ends_at": at(17, 30), "stage": "Stage 1"},
                    "emitted_at": at(17, 12)}])
    live.attendance, live.talks = attendance(live.sid, talks), talks
    a_page()
    pages.publish(A)
    struck = fstrike.Struck(5.0, 65.0, lines=["t2"], cards=["c5", "c7"])

    async def go() -> None:
        async with live.lock:                                       # as `Live.strike` holds it
            live.strike_memory(struck, dt.datetime.now().astimezone())
            assert calls[-1][0] == "PUT"                            # no host call under the lock ...
            await asyncio.gather(*list(live.hub._tasks))            # ... and the page's step never waits on it
    asyncio.run(go())
    assert struck.files.get("attended") == 2
    a, b = fa.load(fa.folder() / f"{A}.json"), fa.load(fa.folder() / f"{B}.json")
    assert [c["id"] for c in a["talk_cards"]] == ["c3", "c5"] and a["talk_cards"][1]["session"] == "s-other"
    assert b["talk_cards"] == [] and not any(x["id"] == "t2" and x["session"] == live.sid for x in a["lines"])
    assert pages.read_state(A)["down_reason"] == "struck" and calls[-1][0] == "DELETE"
    assert talks.shown["b"][0]["question"] is None
    assert files_hold(home / "personal", b"brass") == [] and files_hold(home / "personal", b"cousin") == []


def test_a_page_step_a_stop_cut_off_is_finished_by_the_next_starts_first_pass_and_keeps_no_word(home, host,
                                                                                                 monkeypatch):
    # (Astra on 8d99d6f8, item 3) the strike's page step waits on the page's lock (a publish holds it) and the server
    # stops before it runs: the step is owed on disk, as times alone, and the next start's first pass of the maker
    # takes the page down; nothing is left owed
    calls, _ = host
    session = store.Session.create("personal", "gregorovich", "private", "file", home=home, mode="casual")
    live = server.Live(server.Hub(None, None), session, consented=True)
    talks = ft.SessionTalks(None, ft.Day(None, myday=object()), None)
    live.attendance, live.talks = attendance(live.sid, talks), talks
    a_page()
    pages.publish(A)
    struck = fstrike.Struck(5.0, 65.0, lines=["t2"], cards=["c5", "c7"])

    async def waits(*args):                                         # the step, waiting for the page's lock ...
        await asyncio.Event().wait()

    async def stopped() -> None:
        async with live.lock:
            live.strike_memory(struck, dt.datetime.now().astimezone())
        await asyncio.sleep(0)
        for t in list(live.hub._tasks):                             # ... when the server stops
            t.cancel()
        await asyncio.gather(*list(live.hub._tasks), return_exceptions=True)
    real = pages.in_thread
    monkeypatch.setattr(pages, "in_thread", waits)
    asyncio.run(stopped())
    monkeypatch.setattr(pages, "in_thread", real)                   # the next start's own
    where = pages.page_dir(A)
    assert b"brass" in (where / "source.json").read_bytes(), "the control failed: the step ran before the stop"
    owed = b"".join(p.read_bytes() for p in where.iterdir() if p.name.startswith("strike_owed"))

    asyncio.run(pages.tick(server.Hub(None, None)))                 # the next start: the maker's first pass
    assert pages.read_state(A).get("down_reason") == "struck", "the next start left the struck page up"
    assert calls[-1][0] == "DELETE"
    assert files_hold(home / "personal", b"brass") == [] and files_hold(home / "personal", b"cousin") == []
    assert owed and b"brass" not in owed and b"cousin" not in owed, "the owed step keeps the struck words"
    assert pages.strikes_owed() == [] and not any(p.name.startswith("strike_owed") for p in where.iterdir())


class Killed(BaseException):
    """The process ended where it stood (a SIGTERM at a deploy kills the step's daemon thread)."""


def dying(monkeypatch, at: str) -> None:
    """The step's process ends at `at`: writing that form (`page.html`) or the state (`page.json`), or in the host
    call (`host`, its DELETE)."""
    if at == "host":
        real_call = pages._call

        def call(method, url, body, token, kind="", extra=None):
            if method == "DELETE":
                raise Killed()
            return real_call(method, url, body, token, kind, extra)
        monkeypatch.setattr(pages, "_call", call)
        return
    real_write = pages._write

    def write(path, text):
        if path.name == at:
            raise Killed()
        real_write(path, text)
    monkeypatch.setattr(pages, "_write", write)


@pytest.mark.parametrize("dies_at", ["page.html", "page.json", "host"])
def test_a_page_step_killed_part_way_is_done_whole_by_the_next_start(home, host, monkeypatch, dies_at):
    # (Astra on d566a2ef, item 1; on 2c635771) the step dies part way through the take-down (a form, the state, the
    # host call): its owed entry says the source held the struck lines (`take_down`), so the next start's pass does
    # it all again, whatever source.json holds, and leaves nothing up
    calls, _ = host
    att = attendance("s1")
    a_page()
    pages.publish(A)
    [(rid, lines, cards)] = [h for h in att.strike({"t2"}, {"c5", "c7"}) if h[0] == A]
    pages.strike_owed(rid, lines, cards)
    real_write, real_call = pages._write, pages._call
    dying(monkeypatch, dies_at)
    with pytest.raises(Killed):
        pages.strike_page(rid, lines, cards)
    monkeypatch.setattr(pages, "_write", real_write)
    monkeypatch.setattr(pages, "_call", real_call)
    assert pages.strikes_owed() == [A], "the control failed: nothing owed after the step died"

    pages.finish_owed()                                             # the next start: the maker's first pass
    assert pages.read_state(A).get("down_reason") == "struck", "the page stands after the next start"
    assert files_hold(home / "personal", b"brass") == [] and files_hold(home / "personal", b"cousin") == []
    assert calls[-1][0] == "DELETE", "its shared copy stays on the host"
    assert pages.strikes_owed() == []


def test_a_nightly_copy_while_the_step_waits_on_the_host_holds_no_struck_word(home, host, monkeypatch, tmp_path):
    # (Astra on 2c635771, item 2) the step dies in the host call (a SIGTERM at a deploy) and the nightly copy to Vela
    # runs before the next start: every form it copies is empty already (source.json first)
    from familiar import archive
    att = attendance("s1")
    a_page()
    pages.publish(A)
    [(rid, lines, cards)] = [h for h in att.strike({"t2"}, {"c5", "c7"}) if h[0] == A]
    pages.strike_owed(rid, lines, cards)
    dying(monkeypatch, "host")
    with pytest.raises(Killed):
        pages.strike_page(rid, lines, cards)
    into = tmp_path / "vela"
    into.mkdir()
    assert archive.clone(home, [pages.folder()], into) == {}
    assert (into / pages.folder().relative_to(home) / A / "page.html").exists(), "the control failed: nothing copied"
    assert files_hold(into, b"brass") == [] and files_hold(into, b"cousin") == [], "Vela's copy keeps struck words"


def test_a_recheck_while_the_step_runs_sends_no_struck_word(home, monkeypatch):
    # (Astra on 2c635771, item 1) a page made before the check, never shared: a `recheck` that lists it as made while
    # the strike's step runs reads its source after the step's decision, and finds none of the struck lines to send
    att = attendance("s1")
    a_page()
    [(rid, lines, cards)] = [h for h in att.strike({"t2"}, {"c5", "c7"}) if h[0] == A]
    monkeypatch.setenv("FAMILIAR_PAGES_CHECK", "on")
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "claude-opus-5-5")
    sent: list[str] = []
    monkeypatch.setattr(pages, "ask_check", lambda request: (sent.append(json.dumps(request)), (json.dumps(
        {"verdict": "named", "talk": None, "line": None, "why": "stub"}), {"input_tokens": 9, "output_tokens": 9}))[1])
    real_write, side, picked = pages._write, [], []

    def write(path, text):                                          # the step, as it writes the page down
        if path.name == "page.json" and not side:
            side.append(threading.Thread(target=lambda: picked.append(pages.recheck()), daemon=True))
            side[0].start()
            side[0].join(1.0)                                       # its read and its call come before the page's lock
        real_write(path, text)
    monkeypatch.setattr(pages, "_write", write)
    assert pages.strike_page(rid, lines, cards)["down_reason"] == "struck"
    side[0].join(5)
    assert not side[0].is_alive() and picked == [A], f"the control failed: the recheck took no page ({picked})"
    assert not any("brass" in r or "cousin" in r for r in sent), "a recheck sent the struck lines to the model"
