"""Talk pages (w14): what a page is made from, the checks that stop a page, the page itself, the maker's timing and
ceiling, the host client, and the card on a live session. No network beyond 127.0.0.1, no model."""
import asyncio
import datetime as dt
import html
import http.server
import json
import re
import threading
import unicodedata

import pytest
from aiohttp.test_utils import TestClient, TestServer

from familiar import pages, server

Z = dt.timezone(dt.timedelta(hours=-8))
START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": 16000}
SPEECH = ("Models keep their character across long contexts when the training rewards a stable second answer "
          "and not a polished first one so we measured how often the second answer changes")


def at(h, m, s=0):
    return (dt.datetime(2026, 12, 5, h, m, tzinfo=Z) + dt.timedelta(seconds=s)).isoformat()


def record(**over):
    lines = [{"start": at(16, 30, 20 + i * 30), "end": at(16, 30, 45 + i * 30), "who": "stage", "text": SPEECH}
             for i in range(10)]
    lines.append({"start": at(16, 36, 0), "end": at(16, 36, 10), "who": "room",
                  "text": "What happens if you train on the second answer only?"})
    rec = {"id": "2026-12-05-1630-stage-1",
           "talk": {"title": "The Second Answer", "track": "Memory", "stage": "Stage 1",
                    "starts_at": at(16, 30), "ends_at": at(17, 0),
                    "speakers": [{"slug": "ada", "name": "Ada", "links": [
                        {"kind": "site", "url": "https://ada.example/", "label": "Site"},
                        {"kind": "x", "url": "https://x.com/ada", "label": "X"},
                        {"kind": "x", "url": "https://x.com/ada", "label": "X again"}]}]},
           "arrived_at": at(16, 30, 10), "left_at": at(16, 40), "finished": True, "kept": None, "chatham": False,
           "lines": lines, "gaps": [{"start": at(16, 37), "end": at(16, 39), "why": "ai_free"}],
           "talk_cards": [{"id": "c1", "at": at(16, 35), "question": "Ask about the second answer.",
                           "lines": [{"agent": "gregorovich", "text": "Does a stable answer mean a true one?"}]}]}
    rec.update(over)
    return rec


def good_doc():
    return {"five_lines": ["One.", "Two.", "Three.", "Four.", "Five."],
            "shape": [{"start": "00:00", "end": "05:00", "label": "The talk", "kind": "talk"},
                      {"start": "05:00", "end": "06:50", "label": "Questions", "kind": "qa"},
                      {"start": "06:50", "end": "08:50", "label": "Not recorded", "kind": "gap"},
                      {"start": "08:50", "end": "09:50", "label": "The end", "kind": "talk"}],
            "claims": [{"at": "00:30", "head": "A stable second answer.", "body": "It was measured."}],
            "words": [{"term": "second answer", "means": "the answer after a challenge", "at": "00:40"}],
            "lines": [{"text": "the training rewards a stable second answer", "at": "00:10"}],
            "room": [{"about": "Training on the second answer", "asked": "What happens if you train on the second "
                      "answer only?", "answer": "She did not know yet.", "at": "05:50"}],
            "open_questions": [{"by": "GregorOvich", "text": "Does a stable answer mean a true one?"}],
            "one_move_away": {"by": "Phosphor", "text": "Measure the third answer."},
            "mentioned": [{"name": "Ada's site", "what": "where the data is", "url": "https://ada.example/",
                           "at": "01:00"},
                          {"name": "A paper", "what": "cited", "url": "https://evil.example/", "at": "01:10"}],
            "check": [{"at": "02:00", "heard": "Anthropic", "why": "could not confirm"}]}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    monkeypatch.setenv("FAMILIAR_EVENT", "the Harbor Conference")
    for name in ("FAMILIAR_PAGES", "FAMILIAR_PAGES_HOST", "FAMILIAR_PAGES_MODEL", "FAMILIAR_PEOPLE", "FAMILIAR_CLOCK"):
        monkeypatch.delenv(name, raising=False)
    pages._SENT.clear()
    return tmp_path


def test_source_is_the_stage_only_and_clipped_to_when_he_was_there():
    src = pages.Source(record(arrived_at=at(16, 25), lines=[
        {"start": at(16, 27), "who": "stage", "text": "before the talk began"},
        {"start": at(16, 31), "who": "stage", "text": "in the talk"}]))
    assert src.t0 == dt.datetime.fromisoformat(at(16, 30)).timestamp()        # never before the talk began
    assert [ln["text"] for ln in src.lines] == ["in the talk"]
    assert src.total == 600 and src.heard() == "4:30–4:40 PM" and src.when() == "Sat Dec 5, 4:30–5:00 PM"
    assert src.gaps == [{"start": 420.0, "end": 540.0, "why": "ai_free"}]
    assert [ln["url"] for ln in src.speakers[0]["links"]] == ["https://ada.example/", "https://x.com/ada"]
    assert src.quotable == "stage"
    assert pages.Source(record(lines=[{"start": at(16, 31), "who": "unknown", "text": "x"}])).quotable == "unknown"
    cards = record(talk_cards=[{"at": at(15, 0), "question": "From the talk before", "lines": []},
                               {"at": at(16, 35), "question": "From this one", "lines": []},
                               {"question": "No time at all", "lines": []}])
    assert [c["question"] for c in pages.Source(cards).talk_cards] == ["From this one"]


def test_a_line_as_heard_is_whole_words_from_one_run_of_the_speaker():
    src = pages.Source(record(lines=[
        {"start": at(16, 31), "who": "stage", "text": "also the answer is not settled " + SPEECH},
        {"start": at(16, 32), "who": "room", "text": "so the answer is no"},
        {"start": at(16, 33), "who": "stage", "text": "we measured it twice"}]))

    def stopped(text):
        return any("a line is not found word for word" in p
                   for p in pages.problems(pages.tidy({**good_doc(), "lines": [{"text": text, "at": "01:00"}]}, src),
                                           src))
    assert not stopped("the answer is not settled")
    assert stopped("so the answer is no")                            # inside "also" and "not": the room's words
    assert stopped("a stable second answer and not a polished first one so we measured how often the second "
                   "answer changes we measured it")                  # stitched across the room's line


def test_a_good_page_passes_and_each_rule_stops_one():
    src = pages.Source(record())
    assert pages.problems(pages.tidy(good_doc(), src), src) == []
    tidy = pages.tidy(good_doc(), src)
    assert tidy["mentioned"][1]["url"] is None                       # a link it was not given is dropped
    cases = {
        "five_lines must be exactly five": lambda d: d.update(five_lines=d["five_lines"][:4]),
        "is not found word for word in the speaker's lines": lambda d: d["lines"].append(
            {"text": "What happens if you train on the second answer only?", "at": "05:50"}),   # the room's words
        "question as asked is not found": lambda d: d["room"][0].update(asked="Who are you?"),
        "falls inside a stretch that was not heard": lambda d: d["claims"].append(
            {"at": "07:30", "head": "x", "body": "y"}),
        "hole or an overlap": lambda d: d["shape"][1].update(start="05:30"),
        "is not a gap in shape": lambda d: d["shape"][2].update(kind="talk"),
        "subject is quoted": lambda d: d["room"][0].update(about='"what if"'),
        "limit 22": lambda d: d["five_lines"].__setitem__(0, "word " * 23),
        "after the end": lambda d: d["words"][0].update(at="12:00"),
    }
    for expected, spoil in cases.items():
        doc = good_doc()
        spoil(doc)
        found = pages.problems(pages.tidy(doc, src), src)
        assert any(expected in p for p in found), (expected, found)


def test_the_page_is_one_file_that_asks_no_other_site(home):
    src = pages.Source(record())
    doc = pages.tidy(good_doc(), src)
    state = {"token": "A" * 22, "written": "Sat Dec 5, 5:02 PM"}
    shared, private = pages.render(doc, src, state, private=False), pages.render(doc, src, state, private=True)
    for page in (shared, private):
        assert "<script" not in page and 'rel="stylesheet"' not in page
        assert 'content="noindex, nofollow, noarchive"' in page and 'content="no-referrer"' in page
        assert '<meta property="og:title" content="A talk page">' in page
        srcs = re.findall(r'(?:src|href)="([^"#]+)"', page) + re.findall(r'url\("([^")]+)"\)', page)
        outside = [u for u in srcs if not u.startswith("data:") and u != "A" * 22 + ".txt"]
        assert set(outside) == {"https://ada.example/", "https://x.com/ada"}, outside   # only the speaker's links
        assert "Not yet seen by the speaker" in page and "Ada" in page and "The Second Answer" in page
        assert "4:30 PM" in page and "Sat Dec 5, 4:30–5:00 PM" in page
    assert "What this page was unsure of" in private and "What this page was unsure of" not in shared
    assert "Anthropic" in private and "Anthropic" not in shared
    assert private.count('id="unsure-1"') == 1 and "unsure-1" not in shared   # where the phone opens his copy
    marked = pages.render({**doc, "check": [{"at": "00:30", "heard": "second answer", "why": "?"}]}, src, state,
                          private=True)
    assert '<mark class="um" id="unsure-1">' in marked and 'href="https://ada.example/"' in marked
    assert len(shared.encode()) < 80_000
    seen = pages.render(doc, src, {**state, "seen": "Sun Dec 6", "changes": 1}, private=False)
    assert "Seen by the speaker" in seen and "1 change made at their word" in seen
    text = pages.plain(doc, src, state)
    assert text.startswith("# The Second Answer") and "Anthropic" not in text and "Not yet seen" in text


def test_make_writes_a_page_or_says_why_not(home):
    state = pages.make(record(), model_name="fake")
    assert state["state"] == "made" and len(state["token"]) == 22, state
    where = pages.page_dir(state["id"])
    assert {p.name for p in where.iterdir()} >= {"page.json", "doc.json", "source.json", "private.html", "page.html",
                                                 "page.txt"}
    rows = [json.loads(x) for x in (pages.folder() / "requests.jsonl").read_text().splitlines()]
    assert rows[0]["trigger"] == "page" and rows[0]["ok"] is True
    short = pages.make(record(id="2026-12-05-1700-stage-1", lines=record()["lines"][:1]), model_name="fake")
    assert short["state"] == "skipped" and short["reason"] == "too_little_heard"


def test_due_waits_for_the_talk_to_end_on_the_clock_and_skips_not_his(home, monkeypatch):
    folder = home / "personal" / "attended"
    folder.mkdir(parents=True)
    (folder / "a.json").write_text(json.dumps(record(id="a")))
    (folder / "b.json").write_text(json.dumps(record(id="b", kept=False)))
    (folder / "c.json").write_text(json.dumps(record(id="c", finished=False)))
    monkeypatch.setenv("FAMILIAR_CLOCK", at(16, 59))
    assert pages.due() == []
    monkeypatch.setenv("FAMILIAR_CLOCK", at(17, 0, 1))
    assert [r["id"] for r in pages.due()] == ["a"]
    pages.make(record(id="a"), model_name="fake")
    assert pages.due() == []                                         # made once


def test_the_ceiling_holds_and_a_bad_record_or_reply_is_asked_about_once(home, monkeypatch):
    folder = home / "personal" / "attended"
    folder.mkdir(parents=True)
    monkeypatch.setenv("FAMILIAR_PAGES", "quiet")
    monkeypatch.setenv("FAMILIAR_PAGES_PER_HOUR", "2")
    monkeypatch.setenv("FAMILIAR_CLOCK", at(17, 1))
    calls = []

    def ask(request):                                                # claims as plain strings: page_words would crash
        calls.append(request)
        return json.dumps({**good_doc(), "claims": ["a string"]}), {"input_tokens": 10, "output_tokens": 10}
    monkeypatch.setattr(pages, "ask", ask)
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "claude-opus-5-5")
    (folder / "bad.json").write_text(json.dumps(record(id="bad", talk={"title": "No start", "ends_at": at(17, 0)})))
    (folder / "good.json").write_text(json.dumps(record(id="good")))
    rows = pages.folder() / "requests.jsonl"
    pages.folder().mkdir(parents=True)
    rows.write_text(json.dumps({"at": pages.now_local(), "model": "x"}) + "\n")   # one call this hour: 1 + 2 > 2
    asyncio.run(pages.tick(None))
    assert pages.read_state("bad") is None and pages.read_state("good") is None and calls == []
    rows.write_text("")
    asyncio.run(pages.tick(None))
    assert pages.read_state("bad")["state"] == "failed"              # and the good record after it still made
    good = pages.read_state("good")
    assert good["state"] == "failed" and len(calls) == 2 and "claims" in json.dumps(good["problems"])
    assert len(rows.read_text().splitlines()) == 2                   # both calls counted
    asyncio.run(pages.tick(None))
    assert len(calls) == 2                                           # never asked again

    def broken(request):
        calls.append(request)
        raise TimeoutError("the stream dropped")
    monkeypatch.setattr(pages, "ask", broken)
    monkeypatch.setenv("FAMILIAR_PAGES_PER_HOUR", "60")
    (folder / "late.json").write_text(json.dumps(record(id="late")))
    rows.write_text("")
    asyncio.run(pages.tick(None))
    late = pages.read_state("late")
    assert late["state"] == "waiting" and late["tries"] == 1 and len(calls) == 3   # one attempt, no second call
    assert len(rows.read_text().splitlines()) == 1                   # and it is counted
    asyncio.run(pages.tick(None))
    assert len(calls) == 3                                           # not before RETRY_S
    monkeypatch.setattr(pages, "RETRY_S", 0.0)
    asyncio.run(pages.tick(None))
    asyncio.run(pages.tick(None))
    asyncio.run(pages.tick(None))
    late = pages.read_state("late")
    assert late["state"] == "failed" and late["tries"] == 3 and len(calls) == 5     # TRIES in all, each counted
    assert len(rows.read_text().splitlines()) == 3 and late["token"] == pages.read_state("late")["token"]
    monkeypatch.setattr(pages, "ask", ask)
    stale = {**late, "id": "stale", "state": "composing", "began_at": "2026-01-01T00:00:00-08:00", "tries": 0}
    (folder / "stale.json").write_text(json.dumps(record(id="stale")))
    pages.write_state(stale)
    asyncio.run(pages.tick(None))                                    # a server stopped mid-request: once more
    assert pages.read_state("stale")["restarted"] is True and len(calls) == 7
    asyncio.run(pages.tick(None))
    assert len(calls) == 7


def test_the_client_makes_one_attempt(monkeypatch):
    seen = {}

    class Stream:
        def __enter__(self):
            raise ConnectionError("529")

        def __exit__(self, *a):
            return False

    class Api:
        def with_options(self, **kw):
            seen.update(kw)
            return self

        messages = type("M", (), {"stream": staticmethod(lambda **kw: Stream())})()
    import hearth.client
    monkeypatch.setattr(hearth.client, "make_client", lambda key: Api())
    monkeypatch.setattr("familiar.listener.load_key", lambda: "k")
    with pytest.raises(ConnectionError):
        pages.ask({"model": "claude-opus-5-5"})
    assert seen["max_retries"] == 0                                  # no hidden retries outside the ledger


def test_sweep_takes_down_an_unseen_page_after_14_days_and_one_marked_not_his(home):
    folder = home / "personal" / "attended"
    folder.mkdir(parents=True)
    pages.make(record(id="a"), model_name="fake")
    pages.make(record(id="b"), model_name="fake")
    pages.mark_seen("b", 0)
    end = dt.datetime.fromisoformat(at(17, 0)).timestamp()
    assert pages.sweep(now=end + 13 * 86400) == []
    assert pages.sweep(now=end + 14 * 86400) == ["a"]                # never shared: nothing to ask the host
    assert pages.read_state("a")["state"] == "down" and pages.read_state("b")["state"] == "made"
    (folder / "b.json").write_text(json.dumps(record(id="b", kept=False)))
    assert pages.sweep(now=end) == ["b"]


class Host:
    """A stand-in for the Worker's admin API: keeps what is put, answers 409 for a token taken down."""

    def __init__(self):
        self.objects, self.gone, self.auth, self.refuse_txt, self.expiry = {}, set(), [], False, []

    def __enter__(self):
        host = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def answer(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_PUT(self):
                host.auth.append(self.headers.get("Authorization"))
                host.expiry.append(self.headers.get("X-Expires-At"))
                body = self.rfile.read(int(self.headers["Content-Length"]))
                token = self.path.split("/")[-1].removesuffix(".txt")
                if token in host.gone:
                    return self.answer(409, {"ok": False, "error": "gone"})
                if host.refuse_txt and self.path.endswith(".txt"):
                    return self.answer(500, {"ok": False, "error": "broken"})
                host.objects[self.path] = body
                self.answer(200, {"ok": True})

            def do_DELETE(self):
                token = self.path.split("/")[-1]
                host.gone.add(token)
                host.objects = {k: v for k, v in host.objects.items() if token not in k}
                self.answer(200, {"ok": True})

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}"


def test_share_puts_the_shared_copy_and_down_is_for_good(home, monkeypatch):
    key = home / "pages.env"
    key.write_text("PAGES_ADMIN_TOKEN=check-secret\n")
    monkeypatch.setenv("FAMILIAR_PAGES_KEY_FILE", str(key))
    state = pages.make(record(), model_name="fake")
    rid = state["id"]
    with pytest.raises(pages.HostError, match="no_host"):
        pages.publish(rid)
    with Host() as host:
        monkeypatch.setenv("FAMILIAR_PAGES_HOST", host.url)
        state = pages.publish(rid)
        token = state["token"]
        assert state["url"] == f"{host.url}/t/{token}"
        assert set(host.objects) == {f"/admin/t/{token}", f"/admin/t/{token}.txt"}
        assert b"What this page was unsure of" not in host.objects[f"/admin/t/{token}"]
        assert host.auth == ["Bearer check-secret"] * 2
        ends = dt.datetime.fromisoformat(at(17, 0)).timestamp()
        assert host.expiry == [str(int(ends + 14 * 86400))] * 2      # the host takes it down at the sweep's moment
        state = pages.mark_seen(rid, 2)                              # re-rendered and put again
        assert b"2 changes made at their word" in host.objects[f"/admin/t/{token}"]
        assert host.expiry[2:] == [None, None]                       # seen: no expiry, which clears it
        state = pages.take_down(rid, "asked")
        assert host.objects == {} and state["state"] == "down"
        with pytest.raises(pages.HostError, match="gone"):
            pages.publish(rid)
        # Half shared (the text refused): a takedown still reaches the host.
        other = pages.make(record(id="half"), model_name="fake")
        host.refuse_txt = True
        with pytest.raises(pages.HostError):
            pages.publish("half")
        assert f"/admin/t/{other['token']}" in host.objects and pages.read_state("half").get("shared_at") is None
        pages.take_down("half", "asked")
        assert other["token"] in host.gone and f"/admin/t/{other['token']}" not in host.objects
    failed = {**pages.read_state("half"), "id": "nope", "state": "failed"}
    pages.write_state(failed)
    with pytest.raises(pages.HostError, match="not_made"):
        pages.mark_seen("nope", 1)


def test_a_bad_setting_is_refused(monkeypatch):
    for name, value in (("FAMILIAR_PAGES", "maybe"), ("FAMILIAR_PAGES_PER_HOUR", "-1"),
                        ("FAMILIAR_PAGES_PER_HOUR", "1"), ("FAMILIAR_PAGES_HOST", "pages.example.org/t"),
                        ("FAMILIAR_PAGES_HOST", "http://pages.example.org")):
        monkeypatch.setenv(name, value)
        with pytest.raises(ValueError):
            pages.check()
        monkeypatch.delenv(name)
    pages.check()


def test_the_server_makes_the_page_and_cards_the_live_session(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_PAGES", "on")
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "fake")
    monkeypatch.setenv("FAMILIAR_CLOCK", at(17, 1))
    (home / "personal" / "attended").mkdir(parents=True)
    (home / "personal" / "attended" / "r.json").write_text(json.dumps(record(id="r")))

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            while (await asyncio.wait_for(ws.receive_json(), 5)).get("type") != "started":
                pass
            await pages.tick(hub)
            while True:
                msg = await asyncio.wait_for(ws.receive_json(), 5)
                if msg.get("type") == "card":
                    break
            assert msg["kind"] == "page" and msg["page"]["id"] == "r" and msg["page"]["url"] is None
            assert "The Second Answer" in msg["text"] and len(msg["text"].split()) < 40
            listed = await (await client.get("/pages")).json()
            assert [p["id"] for p in listed["pages"]] == ["r"]
            page = await client.get(msg["page"]["read_url"])
            assert page.status == 200 and "What this page was unsure of" in await page.text()   # his copy
            assert (await client.get(msg["page"]["read_url"] + ".txt")).status == 200
            assert (await client.get("/pages/" + "B" * 22)).status == 404
            refused = await client.post("/pages/r/share", json={})
            assert refused.status == 409 and (await refused.json())["reason"] == "no_host"
            await pages.tick(hub)                                    # carded once
            await ws.close()

    asyncio.run(scenario())
    cards = [json.loads(x) for p in (home / "personal" / "sessions").glob("*/*/cards.jsonl")
             for x in p.read_text().splitlines()]
    assert [c["kind"] for c in cards] == ["page"]


def test_off_means_no_routes(home):
    async def scenario():
        async with TestClient(TestServer(server.build_app(server.Hub(None, None)))) as client:
            assert (await client.get("/pages")).status == 404
    asyncio.run(scenario())


def test_a_chatham_house_talk_names_no_one_in_any_form(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "claude-opus-5-5")
    sent = []

    def ask(request):                                                # names the speaker first, then not
        sent.append(request)
        doc = good_doc()
        if len(sent) == 1:
            doc["claims"][0]["body"] = "Ada measured it."
        return json.dumps(doc), {}
    monkeypatch.setattr(pages, "ask", ask)
    talk = {**record()["talk"], "title": "A conversation with Ada", "track": "Ada Specimen's track"}
    named = record(id="ch", chatham=True, talk=talk)
    named["lines"][0]["text"] = "Hello, I am Ada Specimen. " + SPEECH
    named["talk_cards"][0]["question"] = "Ask Ada about the second answer."
    unmarked = {k: v for k, v in record(id="cu", talk=talk).items() if k != "chatham"}   # no field: fails closed
    for rec in (named, unmarked):
        state = pages.make(rec)
        assert state["state"] == "made" and state["speakers"] == [] and state["chatham"] is True, state
        where = pages.page_dir(rec["id"])
        forms = {p.name: p.read_text() for p in where.iterdir() if p.is_file()}
        forms["the API"] = json.dumps(pages.public(pages.read_state(rec["id"])))
        forms["the card"] = pages.card_text(pages.read_state(rec["id"]))
        forms["requests.jsonl"] = (pages.folder() / "requests.jsonl").read_text()
        for name, body in forms.items():
            assert "Ada" not in body and "ada.example" not in body and "x.com/ada" not in body, name
        for name in ("private.html", "page.html", "page.txt"):
            assert "Chatham House: no names" in forms[name]
        assert "A conversation with (name withheld)" in forms["page.html"]
        first = json.dumps(sent[0])
        assert "ada.example" not in first and "Chatham House" in first and "conversation with Ada" not in first
        assert "claims[0].body" in sent[1]["messages"][-1]["content"]   # where to fix it, not whom
        assert "Ada" not in json.dumps(sent[1])                         # and never its reply back
        sent.clear()
    plain = pages.make(record(id="open"), model_name="fake")             # chatham: false names its speaker
    assert "Ada" in (pages.page_dir("open") / "page.html").read_text() and "chatham" not in plain


def test_a_stretch_left_out_never_reaches_the_request_or_the_quotes(home):
    rec = record(gaps=[{"start": at(16, 31), "end": at(16, 32), "why": "left_out"}])
    rec["lines"].insert(0, {"start": at(16, 31, 10), "end": at(16, 31, 20), "who": "stage",
                            "text": "the zebrafish result stays in this room"})
    rec["talk_cards"].append({"at": at(16, 31, 30), "question": "Ask about the zebrafish result.", "lines": []})
    src = pages.Source(rec)
    asked = json.dumps(pages.build_request(src, "claude-opus-5-5", "high", None))
    assert "zebrafish" not in asked
    bad = pages.problems(pages.tidy({**good_doc(), "lines": [{"text": "the zebrafish result stays in this room",
                                                              "at": "00:10"}]}, src), src)
    assert any("a line is not found word for word" in p for p in bad)


def test_a_question_as_asked_is_one_speaker(home):
    src = pages.Source(record(lines=[
        {"start": at(16, 31), "who": "stage", "text": SPEECH + " What happens if you train on"},
        {"start": at(16, 32), "who": "room", "text": "the second answer only?"},
        {"start": at(16, 33), "who": "stage", "text": SPEECH}]))
    doc = {**good_doc(), "room": [{"about": "Training", "asked": "What happens if you train on the second answer only?",
                                   "answer": "Not yet.", "at": "02:00"}]}
    assert any("question as asked is not found" in p for p in pages.problems(pages.tidy(doc, src), src))


def test_a_page_taken_down_while_it_is_composed_stays_down(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "claude-opus-5-5")
    hold, entered = threading.Event(), threading.Event()

    def ask(request):
        entered.set()
        hold.wait(5)
        return json.dumps(good_doc()), {}
    monkeypatch.setattr(pages, "ask", ask)
    out = {}
    worker = threading.Thread(target=lambda: out.update(state=pages.make(record(id="held"))))
    worker.start()
    assert entered.wait(5)
    pages.take_down("held", "asked")
    hold.set()
    worker.join(5)
    assert out["state"]["state"] == "down" and pages.read_state("held")["state"] == "down"
    assert not (pages.page_dir("held") / "page.html").exists()


async def _started(ws):
    while True:
        m = await asyncio.wait_for(ws.receive_json(), 5)
        if m.get("type") == "started":
            return m["session_id"]


async def _drain(ws, seconds=1.0):
    got = []
    try:
        while True:
            got.append(await asyncio.wait_for(ws.receive_json(), seconds))
    except asyncio.TimeoutError:
        return got


async def _carded(slug="r", seconds=3.0):
    """The page's `carded_at` once the server has written it (it lands just after `rendered`; under a loaded gate a
    fixed 0.3 s was too short), or None after `seconds`."""
    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    while (carded := pages.read_state(slug).get("carded_at")) is None and loop.time() < end:
        await asyncio.sleep(0.05)
    return carded


def test_a_page_card_reaches_a_phone_that_was_away(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_PAGES", "on")
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "fake")
    monkeypatch.setenv("FAMILIAR_CLOCK", at(17, 1))
    (home / "personal" / "attended").mkdir(parents=True)
    (home / "personal" / "attended" / "r.json").write_text(json.dumps(record(id="r")))

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = await _started(ws)
            await ws.close()                                         # the link drops between rooms
            await asyncio.sleep(0.3)
            await pages.tick(hub)                                    # the page is made; no phone to card
            assert pages.read_state("r")["state"] == "made" and not pages.read_state("r").get("carded_at")
            ws = await client.ws_connect("/ws")                      # the phone is back
            await ws.send_json({"type": "resume", "session_id": sid})
            got = await _drain(ws)
            await pages.tick(hub)
            await pages.tick(hub)
            got += await _drain(ws)
            cards = [m for m in got if m.get("type") == "card" and m.get("kind") == "page"]
            assert len(cards) == 1, [m.get("type") for m in got]
            assert not pages.read_state("r").get("carded_at")        # sent, not yet drawn
            await ws.close()                                         # away again before drawing it
            await asyncio.sleep(0.3)
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "resume", "session_id": sid})
            again = [m for m in await _drain(ws) if m.get("type") == "card"]
            assert [m["id"] for m in again] == [cards[0]["id"]]       # the same card again, by its id
            await ws.send_json({"type": "rendered", "id": cards[0]["id"]})
            assert await _carded()
            await ws.close()
            ws = await client.ws_connect("/ws")
            await ws.send_json({"type": "resume", "session_id": sid})
            assert not [m for m in await _drain(ws) if m.get("type") == "card"]   # drawn: never again
            await ws.close()

    asyncio.run(scenario())


def test_a_page_card_waits_out_a_stopping_session_and_never_goes_to_a_company_one(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_PAGES", "on")
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "fake")
    monkeypatch.setenv("FAMILIAR_CLOCK", at(16, 59))                 # the talk has not ended yet
    (home / "personal" / "attended").mkdir(parents=True)
    (home / "personal" / "attended" / "r.json").write_text(json.dumps(record(id="r")))

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            work = await client.ws_connect("/ws")
            await work.send_json({**START, "realm": "company"})
            await _started(work)
            mine = await client.ws_connect("/ws")
            await mine.send_json(START)
            sid = await _started(mine)
            hub.live[sid].stopping = True                            # he tapped End; the session drains
            monkeypatch.setenv("FAMILIAR_CLOCK", at(17, 1))
            await pages.tick(hub)                                    # made, with nowhere to card it
            assert pages.read_state("r")["state"] == "made"
            for ws in (work, mine):
                assert not [m for m in await _drain(ws, 0.5) if m.get("type") == "card"]
            assert not pages.read_state("r").get("card_id")
            await work.close()
            await mine.close()
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)                                # the next session gets it, once
            await _started(ws)
            got = await _drain(ws)
            await pages.tick(hub)
            got += await _drain(ws, 0.5)
            assert len([m for m in got if m.get("type") == "card" and m.get("kind") == "page"]) == 1
            await ws.close()

    asyncio.run(scenario())
    company = [json.loads(x) for p in (home / "company" / "sessions").glob("*/*/cards.jsonl")
               for x in p.read_text().splitlines()]
    assert not [c for c in company if c.get("kind") == "page"]


def test_a_rating_on_a_page_card_is_not_the_listeners(home, monkeypatch, tmp_path):
    from familiar import digest
    monkeypatch.setenv("FAMILIAR_PAGES", "on")
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "fake")
    monkeypatch.setenv("FAMILIAR_CLOCK", at(17, 1))
    (home / "personal" / "attended").mkdir(parents=True)
    (home / "personal" / "attended" / "r.json").write_text(json.dumps(record(id="r")))

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = await _started(ws)
            live = hub.live[sid]
            live.listener = object()                                 # as if a listener ran: watch its queue
            await pages.tick(hub)
            card = next(m for m in await _drain(ws) if m.get("type") == "card")
            await ws.send_json({"type": "react", "target_id": card["id"], "verdict": "up", "via": "tap"})
            await _drain(ws, 0.5)
            queued = []
            while not live.lis_q.empty():
                queued.append(live.lis_q.get_nowait())
            assert not [q for q in queued if q[0] == "react"], queued
            live.listener = None
            await ws.close()
            return live.session.path

    path = asyncio.run(scenario())
    assert not [r for r in digest.session_rows(path) if "(your card, page)" in r]


# The Merge Captain's verification of 9dcdcc3 (reviews/pages-9dcdcc3): its probes, each the safe outcome.

def _forms(rid):
    where = pages.page_dir(rid)
    forms = {p.name: p.read_text() for p in where.iterdir() if p.is_file()}
    st = pages.read_state(rid)
    forms["the API"] = json.dumps(pages.public(st))
    forms["the card"] = pages.card_text(st)
    forms["requests.jsonl"] = (pages.folder() / "requests.jsonl").read_text()
    return st, forms


@pytest.mark.parametrize("name,heard,title", [
    ("Fei-Fei Li", "Fei Fei Li", "Spatial intelligence, with Fei-Fei Li"),   # the transcript drops the hyphen
    ("Bo Li", "Li", "Li on interpretability"),                                # a two-letter surname alone
    ("Ada Lovelace", "ADA LOVELACE", "ADA LOVELACE ON ENGINES"),              # in capitals
])
def test_every_part_of_a_chatham_name_is_withheld(home, monkeypatch, name, heard, title):
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "claude-opus-5-5")
    sent = []

    def ask(request):                                                # the model repeats what it was told
        sent.append(request)
        doc = good_doc()
        doc["claims"][0]["body"] = f"{heard} measured it."
        return json.dumps(doc), {}
    monkeypatch.setattr(pages, "ask", ask)
    talk = {**record()["talk"], "title": title, "speakers": [{"slug": "x", "name": name, "links": []}]}
    rec = record(id="ch", chatham=True, talk=talk)
    rec["lines"][0]["text"] = f"Hello, I am {heard}. {heard.split()[0].upper()} again. " + SPEECH
    pages.make(rec)
    named = re.compile(r"(?<!\w)(" + "|".join(re.escape(x) for x in re.split(r"[\s-]+", name)) + r")(?!\w)", re.I)
    for request in sent:                                             # all we send; the model's own reply goes back
        ours = {**request, "messages": [m for m in request["messages"] if m["role"] != "assistant"]}
        assert not named.search(json.dumps(ours)), "the request to the model names the speaker"
    st, forms = _forms("ch")
    assert st["state"] == "failed"                                   # it named the speaker both times
    assert not [k for k, v in forms.items() if named.search(v)]


def test_a_failed_chatham_page_quotes_none_of_its_reply(home, monkeypatch):
    """The model names the speaker in a line it invents (from its own knowledge): both tries fail, and the problem
    lines kept in page.json, the API and requests.jsonl quote nothing of it."""
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "claude-opus-5-5")

    def ask(request):
        doc = good_doc()
        doc["lines"] = [{"text": "Ada said the training rewards a stable answer", "at": "00:10"}]
        return json.dumps(doc), {}
    monkeypatch.setattr(pages, "ask", ask)
    pages.make(record(id="ch2", chatham=True))
    st, forms = _forms("ch2")
    assert st["state"] == "failed" and st["problems"]
    assert not [k for k, v in forms.items() if "Ada" in v]


@pytest.mark.parametrize("end", [None, "2026-12-05T16:32:00", "soon"])
def test_a_stretch_left_out_with_an_unreadable_end_is_still_left_out(home, end):
    rec = record(chatham=False, gaps=[{"start": at(16, 31), "end": end, "why": "left_out"}])
    rec["lines"].insert(0, {"start": at(16, 31, 10), "end": at(16, 31, 20), "who": "stage",
                            "text": "the zebrafish result stays in this room"})
    asked = json.dumps(pages.build_request(pages.Source(rec), "claude-opus-5-5", "high", None))
    assert "zebrafish" not in asked


def _on(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_PAGES", "on")
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "fake")
    monkeypatch.setenv("FAMILIAR_CLOCK", at(17, 1))
    (home / "personal" / "attended").mkdir(parents=True)
    (home / "personal" / "attended" / "r.json").write_text(json.dumps(record(id="r", chatham=False)))


def test_a_company_card_with_the_same_id_does_not_card_the_page(home, monkeypatch):
    """Personal session A gets the page card (c1); the phone never draws it; he ends A. In a company session B the
    first card is also c1, and the phone draws it. The page is still owed, and the next personal session gets it."""
    _on(home, monkeypatch)

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            a = await client.ws_connect("/ws")
            await a.send_json(START)
            await _started(a)
            await pages.tick(hub)
            page_card = next(m for m in await _drain(a, 0.5) if m.get("type") == "card")
            await a.send_json({"type": "stop"})
            await _drain(a, 0.5)
            await a.close()
            b = await client.ws_connect("/ws")
            await b.send_json({**START, "realm": "company"})
            live_b = hub.live[await _started(b)]
            work = {"type": "card", "id": live_b.new_id("c"), "kind": "comment", "text": "a work card",
                    "emitted_at": pages.now_local()}
            live_b.session.append(server.CARDS, work)
            live_b.reactable.add(work["id"])
            await live_b.publish(work)
            assert work["id"] == page_card["id"]                     # the same id, another session
            await b.send_json({"type": "rendered", "id": work["id"]})
            await asyncio.sleep(0.3)
            carded = pages.read_state("r").get("carded_at")
            await b.close()
            c = await client.ws_connect("/ws")
            await c.send_json(START)
            await _started(c)
            got = [m for m in await _drain(c, 0.5) if m.get("type") == "card" and m.get("kind") == "page"]
            await c.close()
            return carded, got

    carded, got = asyncio.run(scenario())
    assert not carded
    assert len(got) == 1


def test_a_page_card_survives_a_restart(home, monkeypatch):
    """The card was sent in A; the server stops before the phone draws it; a new server, the phone resumes A: the same
    card again, and its render cards the page."""
    _on(home, monkeypatch)

    async def scenario():
        hub1 = server.Hub(None, None)
        s1 = TestClient(TestServer(server.build_app(hub1)))
        await s1.start_server()
        a = await s1.ws_connect("/ws")
        await a.send_json(START)
        sid = await _started(a)
        await pages.tick(hub1)
        first = [m for m in await _drain(a, 0.5) if m.get("type") == "card"]
        await a.close()
        pages._SENT.clear()                                          # the process is gone
        hub2 = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub2))) as s2:
            ws = await s2.ws_connect("/ws")
            await ws.send_json({"type": "resume", "session_id": sid})
            got = [m for m in await _drain(ws, 1.0) if m.get("type") == "card"]
            if got:
                await ws.send_json({"type": "rendered", "id": got[0]["id"]})
            carded = await _carded()
            await ws.close()
        hub1.live.clear()
        await s1.close()
        return first, got, carded

    first, got, carded = asyncio.run(scenario())
    assert [m["id"] for m in got] == [first[0]["id"]] and carded


def test_two_offers_at_once_send_one_card(home, monkeypatch):
    """The maker's pass and a phone's start (or resume) offer at the same moment."""
    _on(home, monkeypatch)

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = await _started(ws)
            monkeypatch.setenv("FAMILIAR_PAGES", "quiet")
            await pages.tick(hub)                                    # made, no card
            monkeypatch.setenv("FAMILIAR_PAGES", "on")
            await asyncio.gather(pages.offer(hub), pages.offer(hub, hub.live[sid], again=True))
            got = [m for m in await _drain(ws, 0.5) if m.get("type") == "card" and m.get("kind") == "page"]
            await ws.close()
            return got

    got = asyncio.run(scenario())
    assert len({m["id"] for m in got}) == 1


def test_a_takedown_just_before_composing_stays_down(home, monkeypatch):
    """A `waiting` page is picked up by the maker; the takedown lands before make() writes `composing`."""
    monkeypatch.setenv("FAMILIAR_PAGES", "quiet")
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "claude-opus-5-5")
    monkeypatch.setenv("FAMILIAR_CLOCK", at(17, 1))
    monkeypatch.setattr(pages, "RETRY_S", 0.0)
    (home / "personal" / "attended").mkdir(parents=True)
    (home / "personal" / "attended" / "w.json").write_text(json.dumps(record(id="w", chatham=False)))
    pages.write_state({"id": "w", "state": "waiting", "tries": 1, "token": "T" * 22, "title": "x", "speakers": [],
                       "failed_at": "2026-01-01T00:00:00-08:00"})
    monkeypatch.setattr(pages, "ask", lambda request: (json.dumps(good_doc()), {}))
    real = pages.load_people

    def people_then_down():
        pages.take_down("w", "asked")                                # the phone's DOWN arrives now
        return real()
    monkeypatch.setattr(pages, "load_people", people_then_down)
    asyncio.run(pages.tick(None))
    assert pages.read_state("w")["state"] == "down"
    assert not (pages.page_dir("w") / "page.html").exists()


# The Merge Captain's verification of c0f7016 (reviews/pages-c0f7016): one normaliser for every form of a name.

def _chatham_run(monkeypatch, name, heard, *, line=None, title="Robots", person=None):
    """A Chatham talk whose speaker is `name`; the room says `heard` and the model repeats it in a claim."""
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "claude-opus-5-5")
    if person:
        monkeypatch.setattr(pages, "load_people", lambda: {"x": person})
    sent = []

    def ask(request):
        sent.append(request)
        doc = {**good_doc(), "mentioned": []}
        doc["claims"][0]["body"] = f"{heard} measured it."
        return json.dumps(doc, ensure_ascii=False), {}
    monkeypatch.setattr(pages, "ask", ask)
    talk = {**record()["talk"], "title": title, "speakers": [{"slug": "x", "name": name, "links": []}]}
    rec = record(id="ch", chatham=True, talk=talk)
    rec["lines"][0]["text"] = (line or f"Hello, I am {heard}.") + " " + SPEECH
    pages.make(rec)
    st, forms = _forms("ch")
    forms["the request"] = "\n".join(json.dumps(r, ensure_ascii=False) for r in sent)
    return st, forms


def _whole(*words):
    return re.compile(r"(?<!\w)(" + "|".join(re.escape(w) for w in words) + r")(?!\w)", re.I)


@pytest.mark.parametrize("name,heard,named", [
    ("José Hernández", "Jose Hernandez", ("Jose", "Hernandez")),             # the ear drops the accents
    ("Jose Hernandez", "José Hernández", ("José", "Hernández")),             # the programme without them
    (unicodedata.normalize("NFD", "José Hernández"), "José", ("José",)),      # the programme in NFD
    ("Zoë Kravitz", "Zoe", ("Zoe",)),
    ("Conan O'Brien", "O’Brien", ("O’Brien", "O'Brien", "Brien")),           # a curly apostrophe
    ("Ann McDonald", "Mcdonald", ("McDonald",)),                             # the ear's own capitals
    ("Ada DeVries", "Devries", ("DeVries",)),
    ("Fei-Fei Li", "Feifei", ("Feifei",)),                                   # the hyphen dropped, no space
    ("Fei-Fei Li", "Fei-fei", ("fei",)),
    ("Ada Lovelace, PhD", "Lovelace", ("Lovelace",)),                        # credentials after a comma
    ('Robert "Bob" Smith', "Bob", ("Bob",)),                                 # a nickname in quotes
    ("Halvard Ystad (Hal)", "Hal", ("Hal",)),                         # an aside in brackets
    ("Ada Lovelace", "ada.lovelace@example.com", ("lovelace",)),             # inside an address
    ("Ada Lovelace", "github.com/adalovelace", ("adalovelace",)),            # parts run together
])
def test_no_form_of_a_chatham_name_reaches_the_model_or_a_page(home, monkeypatch, name, heard, named):
    st, forms = _chatham_run(monkeypatch, name, heard)
    pattern = re.compile("|".join(re.escape(w) for w in named), re.I)
    assert not [k for k, v in forms.items() if pattern.search(v)], st


def test_a_sounds_like_spelling_of_a_chatham_speaker_is_withheld(home, monkeypatch):
    person = {"slug": "x", "name": "Bastian Castellane", "sounds_like": ["Bastien", "Bastion Kastelane"],
              "docs_name": "bastian"}
    st, forms = _chatham_run(monkeypatch, "Bastian Castellane", "Bastien", person=person,
                             line="Thanks Bastien, and hello Bastion Kastelane.")
    assert not [k for k, v in forms.items() if _whole("Bastien", "Kastelane", "Bastian").search(v)]


def test_a_chatham_name_in_the_title_track_and_stage_still_makes_a_page(home, monkeypatch):
    monkeypatch.setenv("FAMILIAR_PAGES_MODEL", "claude-opus-5-5")
    sent = []
    monkeypatch.setattr(pages, "ask", lambda r: (sent.append(r), (json.dumps({**good_doc(), "mentioned": []}), {}))[1])
    talk = {**record()["talk"], "title": "A Fireside with Grace Hopper", "track": "HOPPER TRACK",
            "stage": "the Grace Room", "speakers": [{"slug": "x", "name": "Grace Hopper",
                                                      "links": [{"url": "https://hopper.example/"}]}]}
    pages.make(record(id="ch", chatham=True, talk=talk))
    st, forms = _forms("ch")
    forms["the request"] = json.dumps(sent)
    assert st["state"] == "made"
    assert not [k for k, v in forms.items() if _whole("Grace", "Hopper").search(v) or "hopper.example" in v]


def test_a_common_word_in_a_chatham_name_fails_closed(home, monkeypatch):
    """Accepted by the Merge Captain (privacy first): "Will" of Will Price is withheld everywhere, so a page whose
    own words use it is not made. Nothing names him either way."""
    st, forms = _chatham_run(monkeypatch, "Will Price", "Will a stable answer hold? The speaker",
                             line="Will it hold? Priceless, and prices rose.")
    assert st["state"] == "failed"
    assert not [k for k, v in forms.items() if _whole("Will", "Price", "prices").search(v)]   # plurals too
    assert "Priceless" in forms["the request"]                       # a longer word is not the name


def test_a_viewers_render_does_not_card_the_page(home, monkeypatch):
    """The web panel watching his session draws every card and says `rendered`: only the phone's counts."""
    _on(home, monkeypatch)

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = await _started(ws)
            panel = await client.ws_connect("/ws")
            await panel.send_json({"type": "watch", "session_id": sid})
            await _drain(panel, 0.3)
            await pages.tick(hub)
            seen = [m for m in await _drain(panel, 0.5) if m.get("type") == "card"]
            assert seen
            await panel.send_json({"type": "rendered", "id": seen[0]["id"]})
            await asyncio.sleep(0.3)
            by_panel = pages.read_state("r").get("carded_at")
            await ws.send_json({"type": "rendered", "id": seen[0]["id"]})
            by_phone = await _carded()
            await panel.close()
            await ws.close()
            return by_panel, by_phone

    by_panel, by_phone = asyncio.run(scenario())
    assert not by_panel and by_phone


def test_a_takedown_just_before_the_card_sends_no_card(home, monkeypatch):
    """The phone's DOWN lands between the offer reading the pages and writing the card."""
    _on(home, monkeypatch)

    async def scenario():
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            await _started(ws)
            monkeypatch.setenv("FAMILIAR_PAGES", "quiet")
            await pages.tick(hub)
            monkeypatch.setenv("FAMILIAR_PAGES", "on")
            real = pages._sent

            def down_then_sent(*args):
                pages.take_down("r", "asked")
                return real(*args)
            monkeypatch.setattr(pages, "_sent", down_then_sent)
            await pages.offer(hub)
            got = [m for m in await _drain(ws, 0.5) if m.get("type") == "card" and m.get("kind") == "page"]
            await ws.close()
            return got

    assert not asyncio.run(scenario())
    assert pages.read_state("r")["state"] == "down"


# The Merge Captain's verification of c274cda (reviews/pages-c274cda): the normaliser against letters NFKD leaves
# whole, a one-word name the ear splits, and invisible characters. What a reader sees: invisibles gone.

def _reader(text):
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


@pytest.mark.parametrize("name,heard,named", [
    ("Søren Kierkegaard", "Soren", r"Soren"),                          # ø does not decompose
    ("Soren Kierkegaard", "Søren", r"Søren"),
    ("Łukasz Kaiser", "Lukasz", r"Lukasz"),                            # nor ł
    ("Ævar Arnfjörð", "Aevar", r"Aevar"),                              # nor æ
    ("Ilham Əliyev", "Aliyev", r"Aliyev"),                             # nor ə, read as the ear writes it
    ("Conan O'Brien", "OʼBrien", r"Brien"),                            # U+02BC, a letter to isalpha()
    ("Conan OʼBrien", "O'Brien", r"Brien"),                            # the programme with U+02BC
    ("Leilani Kaʻiulani", "Kaiulani", r"Kaiulani"),                    # the okina, dropped by the ear
    ("Ada Lovelace", "the\u200bLovelace", r"Lovelace"),                 # an invisible joins her to a word
    ("Ada Lovelace", "Thanks\u2060Lovelace", r"Lovelace"),
    ("Ada DeVries", "De Vries", r"De\W*Vries"),                         # a one-word name, split by the ear
    ("Ada McTavish", "Mc Tavish", r"Mc\W*Tavish"),
    ("Yann LeCun", "Le Cun", r"Le\W*Cun"),
    ("Ada Lovelace", "Love\u00adlace", r"Lovelace"),                   # a soft hyphen
    ("Ada Lovelace", "Love\u200blace", r"Lovelace"),                   # a zero-width space
    ("Ada Lovelace", "Love\u2060lace", r"Lovelace"),                   # a word joiner
    ("Ada Lovelace", "Love\u200dlace", r"Lovelace"),                   # a zero-width joiner
    ("Ada Lovelace", "ＬＯＶＥＬＡＣＥ", r"ＬＯＶＥＬＡＣＥ"),                    # full width
    ("Ada Lovelace", "Lovelаce", r"Lovel.ce"),                          # a Cyrillic а
    ("Ada Lovelace", "Lονelace", r"L..elace"),                          # Greek ο and ν
    ("Ada Lovelace", "the Lovelaces", r"Lovelaces"),                   # a plural
    ("Ada McTavish", "Mc&nbsp;Tavish", r"Mc(\W|&nbsp;)*Tavish"),                     # an entity, heard and written
    ("Ada DeVries", "De <i>Vries</i>", r"De\W*(<i>)?Vries"),             # markup the page shows as written
])
def test_the_normaliser_reads_a_name_as_a_reader_would(home, monkeypatch, name, heard, named):
    st, forms = _chatham_run(monkeypatch, name, heard)
    pattern = re.compile(rf"(?<![^\W\d_]){named}(?![^\W\d_])", re.I)
    readable = {k: html.unescape(_reader(v)) if k.endswith(".html") else _reader(v) for k, v in forms.items()}
    assert not [k for k, v in readable.items() if pattern.search(v)], st


def test_in_a_is_never_ina(home, monkeypatch):
    """Joined words are words of two letters or more: a speaker named Ina leaves "in a" alone."""
    talk = {**record()["talk"], "speakers": [{"slug": "x", "name": "Ina Varrowby"}]}
    src = pages.Source(record(chatham=True, talk=talk))
    assert src.withhold("Write it in a notebook, Ina; IN A NOTEBOOK.") == \
        "Write it in a notebook, (name withheld); IN A NOTEBOOK."
    talk = {**record()["talk"], "speakers": [{"slug": "x", "name": "Asif Tellmarch"}]}
    src = pages.Source(record(chatham=True, talk=talk))
    assert src.withhold("We tried it as. If it holds, fine.") == "We tried it as. If it holds, fine."   # a stop
    assert src.withhold("As Asif said, as if.") == "As (name withheld) said, (name withheld)."  # fails closed


def test_a_name_folds_the_same_in_any_case():
    """The Merge Captain's probe of 617e1d9: a Chatham "Иван Петров" heard as "ИВАН ПЕТРОВ" (and back) is the name;
    every letter the fold makes plain folds the same as a capital."""
    for name, heard in (("Иван Петров", "ИВАН ПЕТРОВ"), ("ИВАН ПЕТРОВ", "Иван Петров"), ("Søren", "SØREN"),
                        ("Łukasz", "ŁUKASZ"), ("Ævar", "ævar")):
        talk = {**record()["talk"], "speakers": [{"slug": "x", "name": name}]}
        src = pages.Source(record(chatham=True, talk=talk))
        assert src.leaks(f"Thanks, {heard}.") and "withheld" in src.withhold(f"Thanks, {heard}.")
    for low in "øłđðþæœħŧƒəавекмнһорстухіјѕԁԛԝӏαβεζηικνορτυχ":
        assert pages.fold(low.upper()) == pages.fold(low), low
