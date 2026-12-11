import json
from argparse import Namespace

from familiar import digest as D
from familiar.listener import Answer

CANON = ("---\ncanon: 1\nupdated: 2026-11-15\n---\n\n# I · the voice\n\nv\n\n"
         "# II · the covenant\n\nc\n\n# III · the knowing\n\nSECRET-KNOWING\n")
DAY = "2026-11-14"


class Fake:
    model = "fake"

    def __init__(self, text):
        self.text = text
        self.requests = []

    def call(self, request):
        self.requests.append(request)
        return Answer(True, text=self.text, content=[{"type": "text", "text": self.text}], usage={})


def session(home, realm, sid, hour, lines):
    d = home / realm / "sessions" / DAY / sid
    d.mkdir(parents=True)
    at = f"{DAY}T{hour:02d}:00:00.000-08:00"
    (d / "session.json").write_text(json.dumps({"session_id": sid, "realm": realm, "input": "file",
                                                "started_at": at, "stopped_at": at}))
    with open(d / "transcript.jsonl", "w") as f:
        for i, text in enumerate(lines):
            f.write(json.dumps({"id": f"t{i}", "text": text, "final": True,
                                "emitted_at": f"{DAY}T{hour:02d}:00:{i:02d}.000-08:00"}) + "\n")
    return d


def env(monkeypatch, tmp_path):
    canon = tmp_path / "canon.md"
    canon.write_text(CANON)
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FAMILIAR_CANON_PRIVATE", str(canon))
    monkeypatch.setenv("FAMILIAR_MODEL", "claude-fable-5-2")
    return tmp_path / "home"


def test_parse_sections_is_lenient_and_ordered():
    text = "intro\n## Follow-ups\n- call Sam\n## what was said:\n- a talk\n## Other\n- x\n"
    s = D.parse_sections(text)
    assert s == {"Follow-ups": "- call Sam", "What was said": "- a talk"}


def test_digest_per_realm(monkeypatch, tmp_path):
    home = env(monkeypatch, tmp_path)
    session(home, "personal", "b", 14, ["second talk"])
    session(home, "personal", "a", 10, ["first talk", "more"])
    session(home, "company", "c", 11, ["client words"])
    fake = Fake("## What was said\n- talks\n## People met\n- Sam (a guess)\n## Follow-ups\n- write Sam\n")
    assert D.digest_main(Namespace(day=DAY), backend=fake) == 0
    personal = (home / "personal" / "digests" / f"{DAY}.md").read_text()
    heads = [personal.find(f"## {s}") for s in D.SECTIONS]
    assert -1 not in heads and heads == sorted(heads)
    assert D.EMPTY in personal                                     # the missing section is filled, not dropped
    users = [r["messages"][-1]["content"][-1]["text"] for r in fake.requests]
    assert users[0].index("first talk") < users[0].index("second talk")
    systems = [r["system"][0]["text"] for r in fake.requests]
    assert systems == [CANON, CANON]                               # one canon in both realms
    assert "client words" in users[1] and "client words" not in users[0]
    assert len(D.read_jsonl(home / "company" / "digests" / "requests.jsonl")) == 1


def test_no_sessions_is_not_an_error(monkeypatch, tmp_path):
    env(monkeypatch, tmp_path)
    assert D.digest_main(Namespace(day=DAY), backend=Fake("")) == 0


def test_a_card_a_later_card_took_the_place_of_is_not_a_card_of_the_day(tmp_path):
    """(w13) The writer's card replaces the quick card of the same moment: the day keeps the one that stood."""
    d = session(tmp_path, "personal", "s", 10, ["Who wrote that paper, and when?"])
    cards = [{"id": "c1", "kind": "fact", "text": "Halvorsen: 2024, I think."},
             {"id": "c2", "kind": "fact", "text": "The Halvorsen paper came out in 2024.", "replaces": "c1"},
             {"id": "c3", "kind": "comment", "text": "A card of its own."}]
    (d / "cards.jsonl").write_text("".join(json.dumps({**c, "emitted_at": f"{DAY}T10:00:1{i}.000-08:00"}) + "\n"
                                           for i, c in enumerate(cards)))
    assert [r for r in D.session_rows(d) if "(your card" in r] == [
        "[10:00:11] (your card, fact) The Halvorsen paper came out in 2024.",
        "[10:00:12] (your card, comment) A card of its own."]


def test_thin_keeps_within_budget():
    rows = [f"line {i:04d}" for i in range(1000)]
    out = D.thin(rows, 2000)
    assert sum(len(r) + 1 for r in out) < 2600 and out[-1] == rows[-1] and "omitted" in out[20]


def test_shares_give_short_sessions_all_and_the_long_the_rest():
    assert D.shares([45_000, 1_000, 1_000, 1_000], 10_000) == [7_000, 1_000, 1_000, 1_000]
    assert D.shares([6_000, 100, 6_000], 10_000) == [4_950, 100, 4_950]
    assert D.shares([100, 200], 10_000) == [100, 200] and D.shares([], 10_000) == []


def test_the_budget_goes_by_size_not_evenly(monkeypatch, tmp_path):
    """One long session beside three short ones: the short ones keep every line, the long one gets the rest of the
    budget (an even split left it a quarter and cut most of its lines while the request was far under the budget)."""
    home = env(monkeypatch, tmp_path)
    monkeypatch.setattr(D, "BUDGET_CHARS", 20_000)
    long = session(home, "personal", "long", 9, [f"long line {i:04d} " + "word " * 8 for i in range(1000)])
    shorts = [session(home, "personal", f"s{h}", h, [f"short {h} line {i:02d} " + "word " * 8 for i in range(30)])
              for h in (10, 11, 12)]
    size = {d.name: sum(len(r) + 1 for r in D.session_rows(d)) for d in (long, *shorts)}
    parts = D.sessions_block([long, *shorts]).split("</session>")
    for p in parts[1:4]:
        assert "omitted" not in p and p.count("short ") == 30
    rest = 20_000 - sum(size[d.name] for d in shorts)
    kept = sum(len(r) + 1 for r in parts[0].splitlines() if "long line " in r)
    assert 0.8 * rest <= kept <= 1.1 * rest, (kept, rest)
