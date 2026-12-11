"""(w14) AI agents attending: named only by their exact full name, and only when addressed or described as one.

Matching is case-insensitive, as for attendees (`Claude Code` and `claude code` alike), except for an agent whose name
is an everyday word (`capital`): `Herald`, `Slate`, `Bracken`, `Lichen`, `Heron`, `Tarn`, `Silt`, `Trellis`, `Ethos`
match only as written with a capital.
"""
import asyncio
import datetime as dt
import json

import pytest

from familiar import canon, server, stt
from familiar import ledger as L
from familiar import people as fp
from familiar.listener import Folder

AGENT_NAMES = ("Claude Code", "Trellis", "Slate", "Herald", "Ethos", "Silt", "bracken", "Heron", "Tarn", "lichen",
               "Opus of Vellum", "Field Claude")


def agent(name: str, **extra) -> dict:
    return {"slug": f"agent-{'-'.join(fp.words(name))}", "name": name, "docs_name": name.replace(" ", ""),
            "kind": "agent", **extra}


SPEAKERS = [
    {"slug": "marlow-prentice", "name": "Marlow Prentice", "one_line": "Builds tide gauges.",
     "sounds_like": ["Marlow Prentiss"]},
    {"slug": "mara-quillfeather", "name": "Mara Quillfeather", "one_line": "Studies shared memory."},
    {"slug": "mira", "name": "Mira", "sounds_like": ["Myra"]},
    {"slug": "theo-brandvold", "name": "Theo Brandvold", "kind": "attendee"},
]
AGENTS = [agent(n) for n in AGENT_NAMES]
PPL = fp.People(SPEAKERS + AGENTS)
BEFORE = fp.People(SPEAKERS)
FRI = dt.datetime(2026, 12, 4, 15, 42, tzinfo=dt.timezone(dt.timedelta(hours=-8)))


def named(ppl: fp.People, text: str) -> list[tuple[str, str]]:
    return [(p["slug"], heard) for p, heard, _ in ppl.named_as(text)]


def agents(text: str, ppl: fp.People = PPL) -> list[str]:
    return [slug for slug, _ in named(ppl, text) if slug.startswith("agent-")]


def test_their_names_in_ordinary_talk_card_no_one():
    for text in ("I used Claude Code all morning", "the trellis in the lobby", "Slate the board", "the herald hung up",
                 "bracken is a nice word", "Opus is my favourite", "a lab with Claude in it", "a lichen grows",
                 "Ethos and Silt and Heron", "Tarn said the Herald was late", "I'm Tarn.", "Trellis.",
                 "Claude Code is down again", "We met at the Trellis, then left", "Slate, pens and a whiteboard.",
                 "Herald, pick up the phone.", "Everett, I work on AI safety."):
        assert agents(text) == [], text


def test_talk_at_an_ai_conference_cards_no_agent_and_spends_no_card():
    ppl = fp.People(SPEAKERS + AGENTS + [agent("Everett")])
    for lines in [("I used Claude Code to build the agent.",),
                  ("We ran the eval on Ethos and two other AI models.",),
                  ("So what's your take on AI?", "It's bracken all the way down."),
                  ("The herald was an AI.",), ("I'm Everett, I work on AI safety.",),
                  ("There's a bot at the table.", "Ethos says hi"), ("Two of the AIs came.", "Tarn and Slate too")]:
        for text in lines:
            assert agents(text, ppl) == [], text
    recall = fp.Recall()
    for at, text in [(0, "I used Claude Code to build the agent."),
                     (3600, "Hey Claude Code, what are you working on?")]:
        shown = [p["slug"] for p, h, _ in ppl.named_as(text) if recall.take(p["slug"], h, at, once=fp.is_agent(p))]
    assert shown == ["agent-claude-code"]


def test_addressed_or_described_an_agent_is_carded():
    for text, slug in [("Hey Claude Code, what are you working on?", "agent-claude-code"),
                       ("Hi Trellis", "agent-trellis"), ("Hello Heron.", "agent-heron"),
                       ("Thanks Ethos", "agent-ethos"), ("hey Bracken, are you there", "agent-bracken"),
                       ("Hi Lichen", "agent-lichen"), ("Well, hi Trellis", "agent-trellis"),
                       ("Hey Herald, what's next?", "agent-herald"), ('"Hi Slate, what do you think?"', "agent-slate"),
                       ("Tarn, the AI, joined us.", "agent-tarn"),
                       ("Opus of Vellum is an AI agent.", "agent-opus-of-vellum"), ("Lichen's a bot", "agent-lichen"),
                       ("SILT is an AI", "agent-silt"),
                       ("I asked Field Claude, the AI, for help", "agent-field-claude"),
                       ("We met the agent Slate at lunch.", "agent-slate"), ("Heron, the bot.", "agent-heron"),
                       ("All along, Ethos was an agent.", "agent-ethos")]:
        assert agents(text) == [slug], text
    assert named(PPL, "I'm Tarn, an AI agent.") == [("agent-tarn", "introduced")]
    assert named(PPL, "Hey Heron, Heron, are you a bot?") == [("agent-heron", "mentioned")]


def test_only_the_exact_full_name_and_only_next_to_the_greeting_or_the_word():
    for text in ("Hey Opus", "Hey Opus, you're an AI agent", "Hey Claude", "Claude, are you an AI?", "Hey Lab, hi",
                 "Opus Vellum is an agent", "Vellum is a bot", "Hey Code", "Ethos and the robots",
                 "the agentic Ethos", "aid for Ethos", "I said Trellis, then left", "Hey there Heron",
                 "Heron Tarn", "I used Claude Code, did you?", "Ethos, the eval and the AI agents",
                 "the Opus of Vellum agent", "a bracken bot", "the trellis is a bot", "Tarn and Slate are bots",
                 "I run three Claude Code agents.", "Claude Code's agent mode is new.", "Ask the Ethos AI team."):
        assert agents(text) == [], text


def test_an_everyday_word_names_its_agent_only_as_written_with_a_capital():
    for text, want in [("The AI herald was rude.", []), ("Hey Herald, can you hear me?", ["agent-herald"]),
                       ("Hey herald, can you hear me?", []), ("the agent Bracken", ["agent-bracken"]),
                       ("the agent bracken", []), ("Claude Code is an agent framework.", []),
                       ("Hey Trellis, are you there?", ["agent-trellis"]), ("hey trellis, are you there?", []),
                       ("They built an AI trellis.", []), ("It's basically an AI heron.", []),
                       ("Hey Heron.", ["agent-heron"]), ("Hey heron.", []), ("Hey Lichen.", ["agent-lichen"]),
                       ("hey lichen.", []), ("Hi Tarn.", ["agent-tarn"]), ("hi tarn.", [])]:
        assert agents(text) == want, text
    ppl = fp.People([agent("Slate", capital=False), agent("Trellis", capital=True)])
    assert agents("Hey slate, are you there?", ppl) == ["agent-slate"]
    assert agents("hey trellis, are you there?", ppl) == []
    assert agents("Hey Trellis, are you there?", ppl) == ["agent-trellis"]
    assert agents("hey trellis, are you there?", fp.People([agent("Trellis", capital=False)])) == ["agent-trellis"]


def test_every_agent_name_that_is_an_english_word_is_everyday():
    # The 16 agents attending (the conference's agents file): the one-word names a dictionary lists as a common word.
    # Everett is a proper name only, tamsu no word; the longer names are distinctive as phrases.
    assert fp.EVERYDAY_AGENT_NAMES == {"herald", "slate", "bracken", "lichen", "heron", "tarn", "silt", "trellis",
                                       "ethos"}


def test_two_agents_with_one_name_name_no_one():
    ppl = fp.People([agent("Tarn"), {"slug": "two-tarn", "name": "Tarn", "kind": "agent"}])
    assert named(ppl, "Hey Tarn, are you an agent?") == []


def test_one_card_per_agent_per_session():
    recall, shown = fp.Recall(), []
    for at, text in [(0, "Hey Trellis, hi"), (5, "Mara Quillfeather spoke."), (700, "Hey Trellis, again?"),
                     (710, "Mara Quillfeather again."), (5000, "Trellis is an AI agent"), (5001, "Hey Trellis.")]:
        for p, heard, _ in PPL.named_as(text):
            if recall.take(p["slug"], heard, at, once=fp.is_agent(p)):
                shown.append((at, p["slug"]))
    assert shown == [(0, "agent-trellis"), (5, "mara-quillfeather"), (710, "mara-quillfeather")]
    rows = [{"kind": "person", "person": {"slug": "agent-trellis", "kind": "agent"}, "heard": "mentioned",
             "emitted_at": "2026-12-04T10:00:00.000-08:00"}]
    rebuilt = fp.Recall.from_cards(rows)
    assert not rebuilt.due("agent-trellis", "mentioned", 1e12, once=True)
    assert rebuilt.due("agent-slate", "mentioned", 0.0, once=True)


def test_an_agents_card_says_it_is_an_ai_agent_attending():
    card = PPL.card(PPL.by_slug["agent-trellis"], "mentioned")
    assert card["text"] == "Trellis. An AI agent attending."
    p = card["person"]
    assert (p["kind"], p["name"], p["one_line"], p["listed_as"]) == ("agent", "Trellis", "An AI agent attending.",
                                                                      "AI agent attending")
    own = fp.People([agent("lichen", one_line="Coming to HarborCon.", listed_as="AI agent at HarborCon")])
    card = own.card(own.by_slug["agent-lichen"], "mentioned")
    assert card["text"] == "lichen. An AI agent attending. Coming to HarborCon."
    assert card["person"]["one_line"] == "Coming to HarborCon."
    assert card["person"]["listed_as"] == "AI agent at HarborCon"
    real = fp.People([agent("Trellis", one_line="An AI Agent coming to HarborCon.")])
    assert real.card(real.by_slug["agent-trellis"], "mentioned")["text"] == "Trellis. An AI Agent coming to HarborCon."
    speaker = PPL.card(PPL.by_slug["mara-quillfeather"])
    assert speaker == BEFORE.card(BEFORE.by_slug["mara-quillfeather"]) and "kind" not in speaker["person"]


def test_everyone_else_matches_as_before_and_agents_stay_off_the_roster():
    for text in ("I'm Mara.", "I met Mara today.", "Marlow Prentice spoke.", "Marlow Brentice spoke.",
                 "Hi there, Myra.", "I'm Theo Brandvold.", "Hey Mara, are you an AI?", "Mira and Trellis are bots",
                 "Mara Quillfeather and Claude Code, the agent"):
        assert [x for x in named(PPL, text) if not x[0].startswith("agent-")] == named(BEFORE, text), text
    assert named(PPL, "Hey Mara, meet Heron the bot") == [("mara-quillfeather", "mentioned"),
                                                            ("agent-heron", "introduced")]
    assert canon.room(PPL, "the Harbor Conference") == canon.room(BEFORE, "the Harbor Conference")
    assert stt.prompt_names(PPL, limit=10_000) == stt.prompt_names(BEFORE, limit=10_000)
    unspeakable = fp.People([agent("Trellis", speakable=False)])
    assert named(unspeakable, "Hey Trellis, you're an agent") == []
    assert fp.is_agent({"kind": " Agent "}) and not fp.is_agent({"kind": "attendee"}) and not fp.is_agent({})


def run_both(tmp_path, monkeypatch, entries: list[dict], lines: list[str], *, home=None,
             ledger: bool = False) -> tuple[list[list[str]], list[list[str]]]:
    """The person cards each line brings, through the server (`Live.emit_line`; `ledger`: FAMILIAR_MET on, so it knows
    the strangers met) and through `familiar listen` (`Folder.transcript`)."""
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": entries}))
    home = home or tmp_path / "home"
    monkeypatch.setenv("FAMILIAR_HOME", str(home))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(path))
    hub = server.Hub(None, None)
    if ledger:
        hub.ledger_cfg, hub.ledger_reader = L.Config(met=True, model=L.FAKE), L.fake_reader

    def slugs(rows: list[dict]) -> list[str]:
        return [c["person"]["slug"] for c in rows if c.get("kind") == "person"]

    async def scenario() -> list[list[str]]:
        session = server.Session.create("personal", "gregorovich", "private", "file", home=home)
        live, out = server.Live(hub, session, consented=True), []
        for text in lines:
            shown = len(slugs(session.rows(server.CARDS)))
            await live.emit_line({"text": text, "audio_start": 0.0, "audio_end": 1.0, "final": True})
            out.append(slugs(session.rows(server.CARDS))[shown:])
        return out

    served = asyncio.run(scenario())
    folder, listened = Folder(tmp_path / "listen", people=fp.load(path)), []
    for k, text in enumerate(lines):
        shown = len(slugs(L.read_jsonl(tmp_path / "listen" / "cards.jsonl")))
        folder.transcript(float(k), float(k) + 1, text)
        listened.append(slugs(L.read_jsonl(tmp_path / "listen" / "cards.jsonl"))[shown:])
    return served, listened


def test_the_server_and_listen_card_an_agent_once(tmp_path, monkeypatch):
    lines = ["There's a bot at the table.", "Ethos says hi", "Hey Ethos, again", "Ethos is an AI agent.",
             "Mara Quillfeather is here."]
    served, listened = run_both(tmp_path, monkeypatch, SPEAKERS + AGENTS, lines)
    assert served == listened == [[], [], ["agent-ethos"], [], ["mara-quillfeather"]]


@pytest.mark.parametrize("human, overlap, address, want", [
    ({"slug": "marcus-trellis", "name": "Marcus Trellis"}, "Marcus Trellis is an AI researcher.",
     "Hey Trellis, can you hear me?", "agent-trellis"),
    ({"slug": "ana-tarn", "name": "Ana Tarn", "kind": "attendee"}, "Ana Tarn is an AI agent.", "Hey Tarn, welcome.",
     "agent-tarn"),
    ({"slug": "marlow-tarn", "name": "Marlow Tarn", "sounds_like": ["Harlow Tarn"]}, "Harlow Tarn is an AI agent.",
     "Hello Tarn.", "agent-tarn"),
    ({"slug": "marlow-tarn", "name": "Marlow Tarn"}, "Narlow Tarn is an AI agent.", "Hello Tarn.", "agent-tarn"),
    ({"slug": "heron-park", "name": "Heron Park"}, "Hey Heron, welcome.", "Hello Trellis.", "agent-trellis"),
], ids=["speaker", "attendee", "sounds_like", "a letter off", "first name alone"])
def test_a_persons_name_takes_its_words_from_an_agent(tmp_path, monkeypatch, human, overlap, address, want):
    served, listened = run_both(tmp_path, monkeypatch, [human] + AGENTS, [overlap, address])
    assert served == listened == [[human["slug"]], [want]]


# Ordinary talk: a greeting with a comma after it, the name then a comma (dropped as an address), lists, the name
# opening a longer name or a title, and a gate word after the name with no article before it.
ORDINARY = ["Hey, Claude Code crashed again.", "Thanks, Claude Code saved me a week.",
            "Claude Code, if you haven't tried it, is amazing.", "Claude Code, you know, changed how I work.",
            "Trellis, Notion and Slack are all you need.", "Which do you use: Claude Code, Codex or Cursor?",
            "We tried Cursor, Claude Code, and Codex, which do you like?", "Claude Code, Codex, Cursor?",
            "Slate, pens and a whiteboard?", "Trellis, can you hear me?", "Hey Tarn Sato!",
            "Hello, Tarn Park, good to see you.", "Are you going to the AI Slate Talk?", "Hey, bracken time.",
            "Claude Code is AI-powered.", "Trellis is AI.",
            # the name, or its description's gate word, followed by more of the same clause
            "Hey Claude Code users, gather round.", "Hey Trellis's founder!",
            "I gave Claude Code the agent spec and it built everything.",
            "The best part of Claude Code is the agent loop.",
            "With Claude Code, the agent writes the code and you review it.",
            "Ethos, the AI Act and copyright were the hot topics.", "I wrote an AI Claude Code plugin.",
            "Claude Code is an agent framework."]
GENUINE = [("Hey Claude Code, what are you working on?", "agent-claude-code"), ("Hi Trellis.", "agent-trellis"),
           ("the agent Bracken.", "agent-bracken"), ("Trellis is an AI agent.", "agent-trellis"),
           ("This is Trellis, the bot.", "agent-trellis")]


@pytest.mark.parametrize("line", ORDINARY)
def test_ordinary_talk_cards_no_agent_and_spends_no_card_through_both_callers(tmp_path, monkeypatch, line):
    served, listened = run_both(tmp_path, monkeypatch, SPEAKERS + AGENTS, [line] + [t for t, _ in GENUINE])
    assert served == listened == [[], ["agent-claude-code"], ["agent-trellis"], ["agent-bracken"], [], []]


@pytest.mark.parametrize("line, slug", GENUINE)
def test_a_greeting_or_a_description_cards_the_agent_once_through_both_callers(tmp_path, monkeypatch, line, slug):
    served, listened = run_both(tmp_path, monkeypatch, SPEAKERS + AGENTS, [line, line])
    assert served == listened == [[slug], []]


@pytest.mark.parametrize("how", ["met add", "heard"])
def test_an_agents_own_meeting_never_blocks_its_card(tmp_path, monkeypatch, how):
    home = tmp_path / "home"
    if how == "met add":
        L.add_manual(home / "personal", "Trellis", "agent-trellis", True, FRI, "at", note="builds memory tools")
    else:
        file = fp.People(SPEAKERS + AGENTS)
        sl = L.SessionLedger(L.Config(met=True, model=L.FAKE), "S1", L.Weekend(file))
        sl.heard("t1", "I'm Trellis, an AI agent. I build memory tools.", 0.0, FRI)
        reply = {"met": [{"name": "Trellis", "does": "builds memory tools", "quote": "I'm Trellis, an AI agent."}]}
        out = sl.apply(sl.take(6.1), json.dumps(reply), 8.0, FRI, "at")
        assert [r["slug"] for r in out.met_rows] == ["agent-trellis"]
        folder = home / "personal" / "sessions" / FRI.date().isoformat() / "S1"
        folder.mkdir(parents=True)
        for row in out.met_rows:
            L.append_jsonl(folder / L.MET_FILE, row)
    served, listened = run_both(tmp_path, monkeypatch, SPEAKERS + AGENTS,
                                ["Hey Trellis, what are you building?", "Hi Trellis."], home=home, ledger=True)
    assert served == listened == [["agent-trellis"], []]


def test_a_person_or_a_stranger_met_of_the_same_name_wins_over_the_agent(tmp_path, monkeypatch):
    lines = ["Everett, how's the startup going?", "Everett is an AI agent.", "Hey Everett, good to see you."]
    assert [agents(t, fp.People([agent("Everett")])) for t in lines[1:]] == [["agent-everett"]] * 2
    person = fp.People([agent("Everett"), {"slug": "everett-rhee", "name": "Everett"}])
    assert [agents(t, person) for t in lines] == [[], [], []]
    home = tmp_path / "home"
    L.add_manual(home / "personal", "Everett", "met-everett", False, FRI, "at", note="builds drones in Oakland")
    served, _ = run_both(tmp_path, monkeypatch, SPEAKERS + AGENTS + [agent("Everett")], lines, home=home, ledger=True)
    assert not any("agent-everett" in slugs for slugs in served), served


def test_a_stranger_mets_name_takes_its_words_from_an_agent(tmp_path, monkeypatch):
    home = tmp_path / "home"
    L.add_manual(home / "personal", "Devon Tarn", "met-devon-tarn", False, FRI, "at", note="runs a lab")
    served, _ = run_both(tmp_path, monkeypatch, AGENTS, ["Devon Tarn is an AI researcher.", "Hey Tarn, welcome."],
                         home=home, ledger=True)
    assert served == [["met-devon-tarn"], ["agent-tarn"]]


def test_an_agents_introduction_keeps_its_identity_in_the_ledger():
    file = fp.People(SPEAKERS + [agent("Trellis", one_line="An AI agent coming to HarborCon.")])
    sl = L.SessionLedger(L.Config(met=True, promises=True, model=L.FAKE), "S", L.Weekend(file))
    text = "I'm Trellis, an AI agent. I build memory tools. I'll send you the paper."
    assert named(file, text) == [("agent-trellis", "introduced")]
    sl.heard("t1", text, 0.0, FRI)
    w = sl.take(6.1)
    reply = {"met": [{"name": "Trellis", "does": "builds memory tools", "quote": "I'm Trellis, an AI agent."}],
             "promises": [{"person": "Trellis", "owner": "atin", "what": "send Trellis the paper",
                           "quote": "I'll send you the paper"}]}
    out = sl.apply(w, json.dumps(reply), 8.0, FRI, "at")
    assert [(r["slug"], r["file"], r["held"]) for r in out.met_rows] == [("agent-trellis", True, "known")]
    assert [r["slug"] for r in out.promise_rows] == ["agent-trellis"]
    assert "met-trellis" not in sl.weekend.entries and not (out.card or {}).get("met")


def test_a_human_with_an_agents_name_is_a_stranger_met_and_carded_later():
    sl = L.SessionLedger(L.Config(met=True, model=L.FAKE), "S", L.Weekend(fp.People(AGENTS + [agent("Everett")])))
    sl.heard("t1", "Hi, I'm Everett. I build drones in Oakland.", 0.0, FRI)
    w = sl.take(6.1)
    out = sl.apply(w, L.fake_reader("p", "g", L.prompt(w, ("Atin",)))[0], 8.0, FRI, "at")
    assert [(r["slug"], r["file"]) for r in out.met_rows] == [("met-everett", False)]
    assert [(e.slug, heard) for e, heard in sl.weekend.named("I saw Everett at lunch.")] == [("met-everett",
                                                                                             "mentioned")]
