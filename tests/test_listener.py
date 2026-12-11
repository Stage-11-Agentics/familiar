import asyncio
import json

import pytest

from familiar import canon as fcanon
from familiar import listener as fl
from hearth import canon as hcanon

CANON = "---\ncanon: 1\nupdated: 2026-11-15\n---\n\n# I · the voice\n\nv.\n\n# II · the covenant\n\nc.\n\n" \
        "# III · the knowing\n\nk.\n"
CONFIG = fcanon.ListenerConfig(model="claude-test", effort="low", max_output_tokens=1000)


class Recorder:
    def __init__(self):
        self.backend = fl.FakeBackend()
        self.requests = []

    def call(self, request):
        self.requests.append(request)
        return self.backend.call(request)


def text(message):
    c = message["content"]
    return c if isinstance(c, str) else "".join(b.get("text", "") for b in c)


def run(tmp_path, turns):
    folder = fl.Folder(tmp_path)
    rec = Recorder()
    rec.model, rec.guarded = "fake", False
    engine = fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="g",
                       config=CONFIG, backend=rec)
    asyncio.run(fl.simulate(fl.SessionListener(engine), turns, folder, speed=10000))
    return engine, rec, folder


def test_triggers_append_only_and_fake_cards(tmp_path):
    turns = [{"start": 10.0 * i, "end": 10.0 * i + 9.0, "text": f"line {i}"} for i in range(30)]
    li, rec, _ = run(tmp_path, turns)
    rows = [json.loads(x) for x in (tmp_path / "requests.jsonl").read_text().splitlines()]
    assert len(rows) == li.requests >= 5
    assert {r["trigger"] for r in rows} <= {"pause", "interval"}
    # each request extends the previous one: the cache prefix holds
    for a, b in zip(rec.requests, rec.requests[1:], strict=False):
        assert len(b["messages"]) == len(a["messages"]) + 2
        assert [text(m) for m in a["messages"]] == [text(m) for m in b["messages"][: len(a["messages"])]]
    cards = [json.loads(x) for x in (tmp_path / "cards.jsonl").read_text().splitlines()]
    n = li.requests
    # a card on every third request; (Dec 5) the fake's line to say on every fourth that is not a third is a card too
    # (`would_say`), never a proposal: a reply is nothing or one card
    assert len(cards) == n // 3 + n // 4 - n // 12 and n // 4 - n // 12 > 0
    assert all(c["kind"] == "comment" for c in cards)
    said = [c["text"] for c in cards if c.get("would_say")]
    assert said == [f"fake proposal {k // 4}" for k in range(1, n + 1) if k % 4 == 0 and k % 3 != 0]
    assert (tmp_path / "proposals.jsonl").read_text() == ""
    for k, row in enumerate(rows, 1):
        assert bool(row["card_id"]) == (k % 3 == 0 or k % 4 == 0)
        assert row["proposal_id"] is None
    said = "\n".join(text(m) for m in rec.requests[-1]["messages"] if m["role"] == "user")
    assert all(f"line {i}" in said for i in range(29))


def test_parse_reply():
    assert fl.parse_reply("NOTHING") is None
    assert fl.parse_reply('{"kind": "question", "text": "Ask her why?"}') == ("question", "Ask her why?")
    assert fl.parse_reply('{"kind": "say", "text": "Shall we  go?"}') == ("say", "Shall we go?")
    assert fl.parse_reply('{"kind": "rant", "text": "x"}') is None
    assert fl.parse_reply('{"kind": "say", "text": ""}') is None
    assert fl.parse_reply(json.dumps({"kind": "fact", "text": "word " * 40})) is None
    assert fl.parse_reply(json.dumps({"kind": "say", "text": "word " * 40})) is None
    assert fl.parse_reply(json.dumps({"kind": "say", "text": "word " * 39})) is not None


def test_react_is_carried_in_the_next_turn_and_starts_nothing(tmp_path):
    rec = Recorder()
    rec.model, rec.guarded = "fake", False
    engine = fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="g",
                       config=CONFIG, backend=rec)
    li = fl.SessionListener(engine)

    async def go():
        assert await li.react("m3", "keep", "g2", 0.0) == []
        assert engine.due(0.0) is None and not rec.requests         # a react alone is no trigger
        await li.react("m4", "dismiss", None, 1.0)
        await li.heard({"text": "hello", "audio_start": 0.0, "audio_end": 50.0, "final": True}, 2.0)
        await li.finish()
        await li.heard({"text": "again", "audio_start": 50.0, "audio_end": 100.0, "final": True}, 3.0)
        await li.finish()

    asyncio.run(go())
    first, second = (text(r["messages"][-1]) for r in rec.requests)
    assert '<atin_reacted id="m3" verdict="keep" via="g2"/>' in first
    assert '<atin_reacted id="m4" verdict="dismiss"/>' in first
    assert "atin_reacted" not in second
    assert '"say"' in text(rec.requests[0]["messages"][0])        # the frame offers a line to say aloud


def test_failed_request_keeps_its_reacts():
    class Down(Recorder):
        def call(self, request):
            self.requests.append(request)
            if len(self.requests) == 1:
                return fl.Answer(False, reason="error: overloaded")
            return self.backend.call(request)

    rec = Down()
    rec.model, rec.guarded = "fake", False
    engine = fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="g",
                       config=CONFIG, backend=rec, rules=fl.Rules(retry_after=0.0))
    li = fl.SessionListener(engine)

    async def go():
        await li.react("m1", "keep", None, 0.0)
        await li.heard({"text": "one", "audio_start": 0.0, "audio_end": 50.0, "final": True}, 1.0)
        await li.finish()
        await li.heard({"text": "two", "audio_start": 50.0, "audio_end": 100.0, "final": True}, 2.0)
        await li.finish()

    asyncio.run(go())
    assert len(rec.requests) == 2 and 'atin_reacted id="m1"' in text(rec.requests[1]["messages"][-1])


def test_listen_refuses_company_outside_store_no_realm_and_any_canon(tmp_path, monkeypatch):
    from familiar.cli import main

    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": [{"start": 0, "end": 1, "text": "x"}]}))
    base = ["listen", str(ref), "--listener", "fake"]
    out = tmp_path / "out"
    assert main([*base, "--out", str(out), "--realm", "company"]) == 2
    assert main([*base, "--out", str(out)]) == 2
    with pytest.raises(SystemExit) as exc:                     # --canon is gone: every session is private
        main([*base, "--out", str(out), "--realm", "personal", "--canon", "public"])
    assert exc.value.code == 2
    assert not out.exists()


def test_failed_request_with_no_usage_writes_no_row(tmp_path):
    """An attempt that never reached the model (overload, AI out) bills nothing: no spend row, and the next
    request carries the same prefix and the chunk that failed."""

    class Flaky(Recorder):
        def call(self, request):
            if len(self.requests) == 1:                      # the second attempt fails with no usage
                self.requests.append(request)
                return fl.Answer(False, reason="error: overloaded")
            return super().call(request)

    folder = fl.Folder(tmp_path)
    rec = Flaky()
    rec.model, rec.guarded = "fake", False
    engine = fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="g",
                       config=CONFIG, backend=rec, rules=fl.Rules(retry_after=0.0))
    turns = [{"start": 10.0 * i, "end": 10.0 * i + 9.0, "text": f"line {i}"} for i in range(30)]
    asyncio.run(fl.simulate(fl.SessionListener(engine), turns, folder, speed=10000))
    rows = [json.loads(x) for x in (tmp_path / "requests.jsonl").read_text().splitlines()]
    assert rows and all(r["ok"] for r in rows)
    assert len(rows) == len(rec.requests) - 1
    retry, failed = rec.requests[2], rec.requests[1]
    assert len(retry["messages"]) == len(failed["messages"])
    lost = [w for w in text(failed["messages"][-1]).split("[") if w.strip() and w not in text(retry["messages"][-1])]
    assert not [w for w in lost if "line" in w]


def test_requests_keep_every_cache_breakpoint_for_an_hour(tmp_path):
    turns = [{"start": 10.0 * i, "end": 10.0 * i + 9.0, "text": f"line {i}"} for i in range(12)]
    _, rec, _ = run(tmp_path, turns)
    assert rec.requests
    for request in rec.requests:
        marks = [b["cache_control"] for b in request["system"] if "cache_control" in b]
        for m in request["messages"]:
            if isinstance(m["content"], list):
                marks += [b["cache_control"] for b in m["content"] if "cache_control" in b]
        assert marks and all(m == {"type": "ephemeral", "ttl": "1h"} for m in marks)


def test_key_file_defaults_to_familiar_key(monkeypatch, tmp_path):
    monkeypatch.delenv("FAMILIAR_KEY_FILE", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".gregorovich").mkdir()
    (tmp_path / ".gregorovich" / "familiar-key.env").write_text("export ANTHROPIC_API_KEY=sk-familiar\n")
    (tmp_path / ".gregorovich" / "hearth-key.env").write_text("export ANTHROPIC_API_KEY=sk-hearth\n")
    assert fl.load_key() == "sk-familiar"


def test_one_hour_cache_writes_are_priced_at_twice_input():
    from hearth import archive as harchive
    usage = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
             "cache_creation_input_tokens": 1_000_000}
    mark = {"type": "ephemeral", "ttl": "1h"}
    hour = {"system": [{"type": "text", "text": "s", "cache_control": mark}], "messages": []}
    five = {"system": [{"type": "text", "text": "s", "cache_control": {"type": "ephemeral"}}], "messages": []}
    model = "claude-fable-5-2"
    base = harchive.est_cost(model, {**usage, "cache_creation_input_tokens": 0, "input_tokens": 1_000_000})
    assert harchive.est_cost(model, fl.priced_usage(hour, usage)) == 2 * base
    assert harchive.est_cost(model, fl.priced_usage(five, usage)) == harchive.est_cost(model, usage)
    assert usage["cache_creation_input_tokens"] == 1_000_000  # the caller's usage is not changed


def test_haiku_is_priced_by_familiar_on_both_rate_cards():
    small = {"input_tokens": 1000, "output_tokens": 1000}
    assert fl.est_usd("claude-haiku-5-5", small) == pytest.approx((1000 * 0.10 + 1000 * 0.50) / 1e6)
    large = {**small, "cache_read_input_tokens": 100_000}
    assert fl.est_usd("claude-haiku-5-5", large) == pytest.approx((1000 * 0.50 + 1000 * 2.50 + 100_000 * 0.05) / 1e6)
    assert fl.est_usd("fake", small) == 0.0
    assert fl.est_usd("claude-opus-5-5", small) == pytest.approx((1000 * 4.0 + 1000 * 20.0) / 1e6)
