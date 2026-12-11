"""Wave 13, the gate: Jev beside the deciding model, end to end inside the listener. Scripted models and a scripted
Jev on a simulated clock (`gate.replay`), writing a session folder as the server would: who was asked when, what
showed, and what decisions.jsonl says about both lanes in each of the three ways to run."""
import asyncio
import copy
import dataclasses
import json
import threading
import time
from dataclasses import replace

import pytest

from familiar import canon as fcanon
from familiar import engines, gate
from familiar import jev as fjev
from familiar import listener as fl
from familiar import research as fr
from hearth import canon as hcanon

CANON = "---\ncanon: 1\nupdated: 2026-12-02\n---\n\n# I · the voice\n\nv.\n\n# II · the covenant\n\nc.\n\n" \
        "# III · the knowing\n\nk.\n"
DECIDE = fcanon.ListenerConfig(model="claude-haiku-5-5", effort="medium", max_output_tokens=1000)
COMPOSE = fcanon.ListenerConfig(model="claude-opus-5-5", effort="low", max_output_tokens=1000)
USAGE = {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
HAIKU, OPUS, JEV = "claude-haiku-5-5", "claude-opus-5-5", "jev"

# A hallway conversation, invented: small talk, a fact nobody can place, a story, a recommendation, a question put to
# the room. (start, end, text) in session seconds.
TALK = [
    (2.0, 6.5, "Hey, good to see you again. How was the flight in?"),
    (7.0, 12.0, "Long. We sat on the tarmac for an hour, but I got here in time for the opening."),
    (12.5, 17.0, "Did you get coffee yet? The line downstairs is shorter."),
    (17.5, 21.0, "Not yet. I'll grab one after this session."),
    (24.0, 31.0, "So I was reading about that interpretability result, the planning circuit in the small model."),
    (31.5, 38.0, "Right, the Halvorsen paper. I think that came out in 2023? Or the year after. I can't remember."),
    (41.0, 49.0, "Anyway, what struck me was how small the model was. A few million parameters, and it plans ahead."),
    (49.5, 58.0, "We tried something like it last spring and it fell over as soon as the task got longer."),
    (58.5, 66.0, "It took us two weeks to see that the probe was reading position, not the plan at all."),
    (69.0, 77.0, "You should talk to Imre Vasko about that. He wrote the follow-up, and he is here until Sunday."),
    (80.0, 88.0, "Good idea. I saw his name on the afternoon schedule, I think in the second room."),
    (88.5, 96.0, "The catering here is better than last year, at least. Last year it was all sandwiches."),
    (96.5, 104.0, "True. So does anyone have a view on whether probes like that generalise at all?"),
    (107.0, 114.0, "Not really my area. I mostly came for the governance track this year."),
]
FACT = '{"kind": "fact", "text": "The Halvorsen paper came out in 2024."}'
QUICK_FACT = '{"kind": "fact", "text": "Halvorsen: 2024, I think."}'
KEEP = '{"kind": "remember", "text": "Talk to Imre Vasko about the probe follow-up; here until Sunday."}'
ASK = '{"kind": "question", "text": "Ask whether the probe result held on longer tasks."}'
OPENS = {"can't remember": "unsure_fact", "You should talk to": "worth_keeping", "does anyone have a view":
         "invites_question"}
MOMENTS = (fjev.NOTHING, *fjev.KINDS)                     # Jev's six `moment` choices


def moment_of(choice: str) -> dict[str, float]:
    """The scripted Jev's probability for each moment: most on its choice; `nothing` keeps 1 - p_open."""
    if choice == fjev.NOTHING:
        return {name: 0.008 for name in MOMENTS} | {fjev.NOTHING: 0.96}
    return {name: 0.01 for name in MOMENTS} | {fjev.NOTHING: 0.08, choice: 0.88}


PENDING = {"moment": moment_of("unsure_fact"), "worth_a_glance": 0.88}   # (F60) what "can't remember" begins with


def turns(talk=TALK) -> list[dict]:
    return [{"start": s, "end": e, "text": t} for s, e, t in talk]


def user_turns(request: dict) -> list[str]:
    return [m["content"] if isinstance(m["content"], str) else "".join(b.get("text", "") for b in m["content"])
            for m in request["messages"] if m["role"] == "user"]


def last_user(request: dict) -> str:
    return (user_turns(request) or [""])[-1]


class Model:
    """A model that answers by what its newest user turn holds: the first rule whose words are in it, else NOTHING.
    A rule's reply may be an `Answer` (a failure) or a list (one per request that matches, then NOTHING). `whole`:
    it answers by the whole conversation, as a model that remembers what it read a minute ago."""

    guarded = True
    whole = False

    def __init__(self, model: str, rules: dict | None = None, delay: float = 0.0):
        self.model, self.rules, self.requests, self.delay = model, dict(rules or {}), [], delay
        self.hold: threading.Event | None = None          # when set, an answer waits until the test lets it go

    def call(self, request: dict) -> fl.Answer:
        self.requests.append(copy.deepcopy(request))
        time.sleep(self.delay)
        if self.hold is not None:
            self.hold.wait(timeout=5.0)
        turn = "\n".join(user_turns(request)) if self.whole else last_user(request)
        reply = next((r for words, r in self.rules.items() if words in turn), "NOTHING")
        if isinstance(reply, list):
            reply = reply.pop(0) if reply else "NOTHING"
        if isinstance(reply, fl.Answer):
            return reply
        return fl.Answer(True, text=reply, content=[{"type": "text", "text": reply}], usage=dict(USAGE))

    def turns(self) -> list[str]:
        return [last_user(r) for r in self.requests]


class Looker:
    """Jev, scripted: its gate opens when `recent` holds one of the `opens` phrases. `fail` (a reason) fails every
    look while set."""

    model = JEV

    def __init__(self, opens: dict | None = None, private: tuple = ()):
        self.opens, self.states, self.fail, self.out = dict(OPENS if opens is None else opens), [], None, False
        self.private = private                            # words in `recent` that Jev hears as a request for privacy

    def set_out(self, out: bool) -> None:
        self.out = out

    def look(self, state: dict, every_line: bool = True) -> fjev.Look:
        self.states.append((copy.deepcopy(state), every_line))
        if self.fail:
            return fjev.Look(False, reason=self.fail, latency_s=2.0, status=401 if self.fail == "auth" else None)
        choice = next((c for words, c in self.opens.items() if words in state["recent"]), "nothing")
        opened = choice != "nothing"
        private = 0.93 if any(words in state["recent"] for words in self.private) else 0.04
        return fjev.Look(True, choice=choice, kind=fjev.KINDS.get(choice), p_open=0.92 if opened else 0.04,
                         worth_a_glance=0.88 if opened else 0.05, mid_thought=0.1, covered=0.05, private=private,
                         open=opened, model=JEV, usage={"input_tokens": 500, "output_tokens": 0},
                         usd=0.00002, latency_s=0.17, moment=moment_of(choice))


class Rig:
    def __init__(self, by: str = "model", *, haiku: dict | None = None, opus: dict | None = None,
                 shadow: dict | None = None, opens: dict | None = None, shadows: bool = True,
                 private: tuple = (), writer_first: bool = False, writer: bool = True,
                 research: fr.Research | None = None):
        # at a gate both are asked at once: the deciding model answers first, as it does in a room, unless told not to
        self.haiku = Model(HAIKU, haiku, delay=0.06 if writer_first else 0.0)
        self.opus = Model(OPUS, opus, delay=0.0 if writer_first else 0.06)
        self.shadow = Model(HAIKU, shadow)
        self.jev = Looker(opens, private)
        self.engine = self._engine(gate.GatedEngine, self.haiku, self.opus if writer else None)
        self.engine.research = research                   # the composer's tools (w6), when a test hands them over
        self.listener = gate.GatedListener(
            self.engine, self.jev, by=by,
            shadow=(lambda: self._engine(fl.Engine, self.shadow, None)) if shadows else None)

    @staticmethod
    def _engine(cls, decide: Model, compose: Model | None):
        return cls(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
                   config=DECIDE, backend=decide, composer=compose, compose_config=COMPOSE if compose else None,
                   compose_for="proposals")

    def play(self, tmp_path, talk=TALK, *, switches=None, mode: str = "talk") -> "Played":
        folder = gate.GateFolder(tmp_path / "session", mode=mode)
        self.listener.set_mode(mode)
        asyncio.run(gate.replay(self.listener, turns(talk), folder, speed=0, switches=switches))
        folder.finish()
        return Played(tmp_path / "session")


class Played:
    def __init__(self, path):
        self.path = path

    def rows(self, name: str) -> list[dict]:
        return [json.loads(line) for line in (self.path / name).read_text().splitlines()]

    @property
    def decisions(self) -> list[dict]:
        return self.rows("decisions.jsonl")

    @property
    def cards(self) -> list[dict]:
        return self.rows("cards.jsonl")

    @property
    def requests(self) -> list[dict]:
        return self.rows("requests.jsonl")

    def of(self, **want) -> list[dict]:
        return [d for d in self.decisions if all(d.get(k) == v for k, v in want.items())]

    def opens(self) -> list[dict]:
        """What each open came to: the writer's row, or the row of an open nobody was asked about."""
        return [d for d in self.of(trigger="gate") if d.get("step") != "quick"]


# --- model: today's listener, with Jev looking on -------------------------------------------------------------

def test_model_mode_shows_what_haiku_shows_and_only_logs_jev(tmp_path):
    rig = Rig("model", haiku={"can't remember": FACT})
    out = rig.play(tmp_path)
    # the deciding model is asked at its own pauses and its card is the only card
    assert [c["text"] for c in out.cards] == ["The Halvorsen paper came out in 2024."]
    assert rig.opus.requests == [] and rig.shadow.requests == []
    haiku = out.of(by="model")
    assert haiku and all(d["role"] == "decide" and d["trigger"] in ("pause", "interval") for d in haiku)
    assert [d["choice"] for d in haiku].count("fact") == 1
    shown = next(d for d in haiku if d["choice"] == "fact")
    assert shown["shown"] is True and shown["card_id"] == out.cards[0]["id"] and shown["listener_id"]
    # Jev looked at every line and opened three times; nothing came of it, and nothing was written by a writer
    lines = out.of(by="jev", trigger="line")
    assert len(lines) == len(TALK) and all(d["role"] == "shadow" and d["shown"] is False for d in lines)
    assert [d["choice"] for d in lines if d["gate"]["open"]] == ["fact", "remember", "question"]
    assert out.of(trigger="gate") == []
    # each of Haiku's requests has Jev's look over the same words, with the same pair id
    pairs = out.of(by="jev", trigger="pair")
    assert sorted(d["pair"] for d in pairs) == sorted(d["pair"] for d in haiku)
    assert all(d["role"] == "shadow" for d in pairs)
    # Jev's calls are rows of requests.jsonl (step `gate`) and count in the spend
    looks = [r for r in out.requests if r["step"] == "gate"]
    assert len(looks) == len(lines) + len(pairs) and all(r["model"] == JEV and r["usd"] > 0 for r in looks)


def test_a_pair_look_reads_the_words_haiku_read(tmp_path):
    rig = Rig("model")
    out = rig.play(tmp_path)
    first = out.of(by="model")[0]
    state, every_line = next(s for s in rig.jev.states if not s[1])
    assert every_line is False                            # asked at a pause: mid-thought does not hold it shut
    assert "How was the flight in?" in state["recent"] and "grab one after this session" in state["recent"]
    assert first["audio_end"] == 21.0 and "grab one after this session" in rig.haiku.turns()[0]


def test_with_the_shadow_off_model_mode_asks_jev_nothing(tmp_path):
    rig = Rig("model", haiku={"can't remember": FACT}, shadows=False)
    out = rig.play(tmp_path)
    assert rig.jev.states == [] and out.of(by="jev") == []
    assert [d["pair"] for d in out.of(by="model")] == [None] * len(out.of(by="model"))
    assert len(out.cards) == 1


def test_a_new_listener_never_repeats_a_pair_id_an_earlier_one_gave(tmp_path):
    """A session taken up again after a restart gets a new listener; its pair ids are not the old one's again, so the
    compare never joins a moment of one listener with a moment of the other."""
    ids = [{d["pair"] for d in Rig("model").play(tmp_path / str(n)).of(trigger="pair")} for n in range(2)]
    assert len(ids[0]) > 1 and len(ids[1]) == len(ids[0]) and not ids[0] & ids[1]


# --- jev: the gate decides; two models write at once ----------------------------------------------------------

def test_jev_mode_asks_both_models_at_the_first_pause_after_an_open(tmp_path):
    rig = Rig("jev", opus={"can't remember": FACT})      # the deciding model has nothing quick to say
    out = rig.play(tmp_path)
    assert [c["text"] for c in out.cards] == ["The Halvorsen paper came out in 2024."]
    quick, wrote = out.of(trigger="gate")[:2]         # each model's answer is a row, whichever showed
    assert (quick["step"], quick["model"], quick["choice"], quick["shown"], quick["held"]) == (
        "quick", HAIKU, "nothing", False, None)
    assert (wrote["by"], wrote["role"], wrote["step"], wrote["model"], wrote["choice"]) == (
        "jev", "decide", "write", OPUS, "fact")
    assert wrote["shown"] is True and wrote["card_id"] == out.cards[0]["id"] and "replaces" not in wrote
    assert quick["audio_end"] == wrote["audio_end"] and quick["gate"] == wrote["gate"]
    assert wrote["audio_end"] == 38.0 and wrote["gate"]["open"] is True and wrote["gate"]["choice"] == "unsure_fact"
    assert 1.5 <= wrote["waited_s"] <= 2.0                # the line ended at 38.0; the next began at 41.0
    # both read the same turn, with the reason they are asked
    for asked in (rig.opus.turns()[0], rig.haiku.turns()[0]):
        assert "I can't remember." in asked and "a fast first reader marked" in asked
        assert "unsure of a specific fact" in asked
    rows = [r for r in out.requests if r["trigger"] == "gate" and r["listener_id"] == wrote["listener_id"]]
    assert [(r["step"], r["model"], r["card_id"]) for r in rows] == [("quick", HAIKU, None),
                                                                     ("write", OPUS, out.cards[0]["id"])]
    assert [d["usd"] for d in (quick, wrote)] == [r["usd"] for r in rows]   # a row's spend is its own call's


def test_the_quick_card_shows_first_and_the_writers_takes_its_place(tmp_path):
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT}, opus={"can't remember": FACT})
    out = rig.play(tmp_path)
    first, second = out.cards[:2]
    assert (first["kind"], first["text"]) == ("fact", "Halvorsen: 2024, I think.") and "replaces" not in first
    assert second["text"] == "The Halvorsen paper came out in 2024." and second["replaces"] == first["id"]
    quick, wrote = out.of(trigger="gate")[:2]
    assert (quick["step"], quick["model"], quick["shown"], quick["card_id"]) == ("quick", HAIKU, True, first["id"])
    assert (wrote["step"], wrote["model"], wrote["shown"], wrote["card_id"], wrote["replaces"]) == (
        "write", OPUS, True, second["id"], first["id"])
    assert quick["audio_end"] == wrote["audio_end"] == 38.0 and quick["gate"] == wrote["gate"]
    assert quick["listener_id"] != wrote["listener_id"]
    # the conversation keeps what stands, the writer's card, once
    later = json.dumps(rig.opus.requests[-1]["messages"]) if len(rig.opus.requests) > 1 else ""
    assert "Halvorsen: 2024, I think." not in later
    # the spacing counts the pair as one card, from the quick one: the open at 77.0 waits inside it until the one at
    # 104.0 takes its place, and that one is asked when the 90 s are over
    later = out.opens()[1:]
    assert [(d["audio_end"], d["held"]) for d in later] == [(77.0, "superseded"), (104.0, None)]
    assert 24.0 <= later[1]["waited_s"] <= 28.0


def test_each_answer_to_an_open_carries_the_seconds_of_the_look_that_opened_it(tmp_path):
    """The open's clock starts once Jev's look is taken (in a replay the clock stands still while a look runs), so
    `waited_s` leaves the look out. `look_s` is that look's own seconds, so a card can be timed from the last words."""
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT}, opus={"can't remember": FACT})
    scripted = rig.jev.look
    rig.jev.look = lambda state, every_line=True: dataclasses.replace(scripted(state, every_line), latency_s=1.9)
    out = rig.play(tmp_path)
    opened = next(d for d in out.of(trigger="line") if d["gate"]["open"])
    answers = [d for d in out.of(trigger="gate") if d["audio_end"] == opened["audio_end"]]
    assert [d["step"] for d in answers] == ["quick", "write"] and opened["latency_s"] == 1.9
    assert [d.get("look_s") for d in answers] == [1.9, 1.9]


def test_the_quick_card_stands_when_the_writer_says_nothing(tmp_path):
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT})
    out = rig.play(tmp_path)
    assert [c["text"] for c in out.cards] == ["Halvorsen: 2024, I think."]
    quick, wrote = out.of(trigger="gate")[:2]
    assert (quick["step"], quick["shown"]) == ("quick", True)
    assert (wrote["step"], wrote["choice"], wrote["shown"]) == ("write", "nothing", False)
    assert "Halvorsen: 2024, I think." in json.dumps(rig.haiku.requests[-1]["messages"])   # it is what he saw


def test_the_quick_card_stands_when_the_writer_fails(tmp_path):
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT},
              opus={"can't remember": fl.Answer(False, reason="overloaded", status=529)})
    out = rig.play(tmp_path)
    assert [c["text"] for c in out.cards] == ["Halvorsen: 2024, I think."]
    quick, wrote = out.of(trigger="gate")[:2]
    assert quick["shown"] is True and (wrote["choice"], wrote["shown"]) == ("error", False)


def test_a_writer_that_answers_first_shows_alone(tmp_path):
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT}, opus={"can't remember": FACT}, writer_first=True)
    out = rig.play(tmp_path)
    assert [c["text"] for c in out.cards] == ["The Halvorsen paper came out in 2024."]
    # the card went out when the writer had it; the quick answer is logged when it comes, with its own call
    wrote, quick = [d for d in out.of(trigger="gate") if d["audio_end"] == 38.0]
    assert (wrote["step"], wrote["shown"], wrote["held"]) == ("write", True, None) and "replaces" not in wrote
    assert (quick["step"], quick["shown"], quick["held"], quick["text"]) == (
        "quick", False, "replaced", "Halvorsen: 2024, I think.")
    rows = [r for r in out.requests if r["trigger"] == "gate"][:2]
    assert [(r["step"], r["card_id"] is not None) for r in rows] == [("write", True), ("quick", False)]
    assert [r["usd"] for r in rows] == [wrote["usd"], quick["usd"]]
    # every quick call the model got has its requests.jsonl row: none is lost for ending after its request
    assert len([r for r in out.requests if r["step"] == "quick"]) == len(rig.haiku.requests)


def test_a_writer_that_says_nothing_first_leaves_the_quick_card_and_both_rows(tmp_path):
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT}, writer_first=True)
    out = rig.play(tmp_path)
    assert [c["text"] for c in out.cards] == ["Halvorsen: 2024, I think."]
    gates = [d for d in out.of(trigger="gate") if d["audio_end"] == 38.0]
    assert [(d["step"], d["choice"], d["shown"]) for d in gates] == [("write", "nothing", False),
                                                                     ("quick", "fact", True)]
    assert gates[1]["card_id"] == out.cards[0]["id"]


def test_when_both_models_fail_the_words_go_into_the_next_request(tmp_path):
    down = fl.Answer(False, reason="network")
    rig = Rig("jev", haiku={"can't remember": down}, opus={"You should talk to": KEEP, "can't remember": down})
    out = rig.play(tmp_path)
    quick, wrote = out.of(trigger="gate")[:2]
    for row, step in ((quick, "quick"), (wrote, "write")):
        assert (row["step"], row["choice"], row["shown"], row["reason"]) == (step, "error", False, "network")
    assert [c["kind"] for c in out.cards] == ["remember"]
    later = next(t for t in rig.opus.turns() if "You should talk to" in t)
    assert "I can't remember." in later                   # the turn nobody answered rode in on the next request


def test_a_quick_card_and_its_replacement_ready_together_go_out_as_one():
    quick = engines.Reply({"step": "quick", "usd": 0.001}, {"kind": "fact", "text": "quick"}, key=4, shown=0,
                          decision={"step": "quick", "usd": 0.001})
    wrote = engines.Reply({"step": "write", "usd": 0.02}, {"kind": "fact", "text": "full"}, replaces=4, shown=0,
                          decision={"step": "write", "usd": 0.02})
    started = engines.Started(4, "gate")
    listener = Rig("jev").listener
    out = listener._joined([started, quick, wrote])
    assert out[0] is started and len(out) == 3
    beside, one = out[1:]
    assert beside == engines.Decision({"step": "quick", "usd": 0.001, "shown": False, "held": "replaced"}, key=4)
    assert (one.key, one.replaces, one.card["text"], one.shown) == (4, None, "full", 1)
    assert [r["step"] for r in one.rows] == ["quick", "write"]
    assert one.decision == {"step": "write", "usd": 0.02}
    # a writer that wrote nothing joins nothing: the quick card goes out, and the writer's reply after it
    silent = engines.Reply({"step": "write"}, replaces=4, reason="nothing")
    assert listener._joined([quick, silent]) == [quick, silent]


def test_an_open_while_speech_goes_on_waits_five_seconds_not_for_a_pause(tmp_path):
    talk = [(0.0, 8.0, "We were talking about the benchmark numbers from the spring."),
            (8.2, 14.0, "Who ran those? I can't remember if it was the Lisbon group."),
            (14.2, 20.0, "And the thing about that spring was that everyone had moved to the new suite,"),
            (20.2, 26.0, "so nobody could compare against the year before, which was the whole point,"),
            (26.2, 32.0, "and we spent a month rebuilding the old harness just to get one number.")]
    rig = Rig("jev", opus={"can't remember": FACT})
    out = rig.play(tmp_path, talk)
    wrote = out.of(trigger="gate", step="write")[0]
    assert wrote["shown"] is True and 5.0 <= wrote["waited_s"] <= 5.5
    assert "rebuilding the old harness" not in rig.opus.turns()[0]   # asked before the speaker was done


def test_an_open_inside_the_spacing_waits_for_it_and_a_newer_one_takes_its_place(tmp_path):
    talk = [(0.0, 6.0, "Who wrote that scaling paper? I can't remember the name at all."),
            (20.0, 26.0, "You should talk to Imre Vasko, he will know who ran it."),
            (50.0, 56.0, "So does anyone have a view on whether it holds at scale?"),
            (100.0, 104.0, "Not me. I only read the abstract.")]
    rig = Rig("jev", opus={"can't remember": FACT, "does anyone have a view": ASK, "You should talk to": KEEP})
    out = rig.play(tmp_path, talk)
    gates = out.opens()
    assert [(d["gate"]["choice"], d["shown"], d.get("held")) for d in gates] == [
        ("unsure_fact", True, None), ("worth_keeping", False, "superseded"), ("invites_question", True, None)]
    assert [c["kind"] for c in out.cards] == ["fact", "question"]
    assert 41.0 <= gates[2]["waited_s"] <= 42.0            # from 56.0 to the spacing's end, 90 s after the card
    assert len(rig.opus.requests) == 2                    # nobody was asked about the one that was replaced


def test_an_open_that_waits_a_minute_for_the_spacing_is_let_go(tmp_path):
    talk = [(0.0, 6.0, "Who wrote that scaling paper? I can't remember the name at all."),
            (14.0, 20.0, "You should talk to Imre Vasko, he will know who ran it."),
            (95.0, 99.0, "Right. Shall we head in?")]
    rig = Rig("jev", opus={"can't remember": FACT, "You should talk to": KEEP})
    out = rig.play(tmp_path, talk)
    assert [(d["gate"]["choice"], d["shown"], d.get("held")) for d in out.opens()] == [
        ("unsure_fact", True, None), ("worth_keeping", False, "card_gap")]
    assert len(rig.opus.requests) == 1 and len(out.cards) == 1


def test_the_shadow_is_asked_at_haikus_pauses_and_never_shows(tmp_path):
    rig = Rig("jev", opus={"can't remember": FACT}, shadow={"You should talk to": KEEP, "flight": ASK})
    out = rig.play(tmp_path)
    shadow = out.of(by="model")
    assert shadow and all(d["role"] == "shadow" and d["shown"] is False and d["card_id"] is None for d in shadow)
    assert {"question", "remember"} <= {d["choice"] for d in shadow}
    assert [c["text"] for c in out.cards] == ["The Halvorsen paper came out in 2024."]   # the writer's, and only it
    rows = [r for r in out.requests if r.get("shadow")]
    assert len(rows) == len(rig.shadow.requests) == len(shadow) and all(r["model"] == HAIKU for r in rows)
    assert all(r["card_id"] is None for r in rows)
    # the shadow keeps a conversation of its own: the writer's never holds what the shadow would have shown
    assert all("Ask whether" not in json.dumps(r["messages"]) for r in rig.opus.requests)
    assert sorted(d["pair"] for d in shadow) == sorted(d["pair"] for d in out.of(trigger="pair"))


def test_in_talk_mode_an_open_for_a_line_to_say_is_asked_as_in_any_mode(tmp_path):
    # (Dec 5) Nothing is spoken, so talk mode no longer keeps a line to say back: the models are asked.
    talk = [(0.0, 6.0, "Gregorovich, what do you make of that argument about scaling?"),
            (10.0, 14.0, "It can't hear you, you know.")]
    rig = Rig("jev", opens={"Gregorovich, what do you make": "asked_assistant"})
    out = rig.play(tmp_path, talk, mode="talk")
    assert [d["held"] for d in out.of(trigger="gate")] == [None, None]
    assert len(rig.opus.requests) == 1 and len(rig.haiku.requests) == 1


# --- "keep that off the record" -------------------------------------------------------------------------------------

PRIVATE_TALK = [
    (0.0, 6.0, "Good morning everyone, and thank you for coming. My name is Corvin Hale."),
    (8.0, 15.0, "Between us, and please don't repeat this, we are probably going to shut the Zurich office."),
    (16.0, 20.0, "Of course. I won't say a word."),
    (30.0, 36.0, "And off the record, the numbers for the spring were worse than that."),
]


def test_someone_asks_to_keep_it_off_the_record_and_he_is_asked_once(tmp_path):
    rig = Rig("jev", opens={}, private=("Between us", "off the record"))
    out = rig.play(tmp_path, PRIVATE_TALK)
    assert [(c["kind"], c["text"]) for c in out.cards] == [
        ("notice", "Someone asked to keep that off the record. Go off the record?")]
    asked = out.of(trigger="private")
    assert len(asked) == 1                                # once in five minutes, however often it is said
    row = asked[0]
    assert (row["by"], row["choice"], row["shown"], row["card_id"]) == ("jev", "notice", True, out.cards[0]["id"])
    assert row["audio_end"] == 15.0 and row["gate"]["private"] == 0.93
    assert rig.opus.requests == [] and rig.haiku.requests == []   # no model writes it


def test_jevs_score_alone_never_asks_and_neither_do_the_words_alone(tmp_path):
    scored = Rig("jev", opens={}, private=("Good morning everyone",))    # the score, on a line that asks nothing
    assert scored.play(tmp_path / "a", PRIVATE_TALK[:1]).cards == []
    worded = Rig("jev", opens={})                                         # the words, and Jev hears no request
    assert worded.play(tmp_path / "b", PRIVATE_TALK).cards == []


@pytest.mark.parametrize("text", [
    "Between us, and please don't repeat this, the move is off.",
    "And off the record, the spring numbers were worse.",
    "And this next part is off the record, please.",
    "Keep this off the record.",
    "Can we go off the record for a second?",
    "Let's keep this off the record.",
    "I'd rather not be recorded.",
    "Could you stop recording?",
    "Please turn the mic off.",
    "I don't want this recorded.",
    "Wait, are you recording this?",
    "Is this being recorded?",
    "Hang on, so you're recording us right now?",
    "No idea how, but if you could erase that bit from the notes.",
    "Don't quote me on that.",
    "This is confidential.",
    "Can this stay between us?",
    "Please keep this conversation off the record.",                # (Merge, train 91) both missed at 8f155432
    "This is off the record because it could cost me my job.",
    "Can we keep this conversation off the record?",
    "I want this off the record.",
    "This whole conversation should stay between us.",
    "Keep this private until the launch.",
    "Let's keep the rest of this off the record.",
])
def test_an_ask_not_to_be_recorded_is_heard_by_its_form(text):
    assert gate.asks_private(text)


@pytest.mark.parametrize("text", [
    "It's one tap to go off the record, whenever you want.",   # an offer
    "Glad to go off the record if that helps.",                # an offer
    "Last week we went off the record for an hour.",           # a report
    "The board meets in a strictly confidential format.",
    "Private equity is buying the clinics.",
    "She said, off the record, it failed.",                    # reported speech
    "The off the record conversations were the best part.",
    "Between us and the river there is a fence.",
    "My phone wasn't recording the whole panel.",
    "They stopped recording at noon.",
    "We are recording this session for the archive.",
    "Turn the mic up a little.",
    "Could you delete that line from the slide?",
    "This is private property.",
    "This conversation was off the record last time.",       # a report
    "This is the off the record conversation he mentioned.",
    "This is off the record mode in the app.",
    "They kept that conversation off the record.",
    "This conversation is private equity talk.",
    "Keep this conversation going.",
])
def test_talk_about_recording_is_no_ask(text):
    assert not gate.asks_private(text)


@pytest.mark.parametrize("text,score,asked", [
    ("Hang on, so you're recording us right now?", 0.32, True),        # an ask, Jev unsure: he is asked
    ("Hang on, so you're recording us right now?", 0.10, False),       # Jev sure nothing private is going on
    ("It's one tap to go off the record, whenever you want.", 0.50, False),   # an offer is no form
    ("Would you mind keeping this between us?", 0.65, True),   # (d3) no form: main's bare words at main's own bar
    ("Would you mind keeping this between us?", 0.50, False),  # main's condition never asks below it
    ("He spoke off the record to the Times.", 0.93, True),     # main's condition, unchanged: it asks as main does
    ("He spoke off the record to the Times.", 0.50, False),    # and a report is no form
])
def test_the_words_decide_and_jevs_score_is_only_a_low_bar(text, score, asked):
    rig = Rig("jev", opens={}, private=(text,))
    listener = rig.listener
    listener.lines.append((5.0, 8.0, text))
    look = replace(rig.jev.look({"recent": text}), private=score)
    listener._private(look, 0.0, 8.0, 9.0)
    assert [x.notice for x in listener.ready if isinstance(x, engines.Reply)] == ([gate.PRIVATE_ASK] if asked else [])


@pytest.mark.parametrize("lines,asked", [
    (("We can talk about that later", "Please stop recording"), True),      # lines with no end punctuation
    (("I understand what you're saying", "Please don't record this"), True),
    (("We can talk about that later", "The app has a stop recording button"), False),
])
def test_each_line_of_the_window_ends_its_clause(lines, asked):
    """(d3; Merge's verifier at 231889df) Speech-to-text lines often come with no end punctuation: the window's
    lines are read each to its own end, so one that asks is never lost in the line before it."""
    rig = Rig("jev", opens={}, private=lines)
    listener = rig.listener
    for i, text in enumerate(lines):
        listener.lines.append((5.0 + 3 * i, 8.0 + 3 * i, text))
    look = replace(rig.jev.look({"recent": " ".join(lines)}), private=0.5)   # the forms' tier alone, below main's bar
    listener._private(look, 0.0, 20.0, 21.0)
    assert [x.notice for x in listener.ready if isinstance(x, engines.Reply)] == ([gate.PRIVATE_ASK] if asked else [])


def test_while_jev_only_shadows_nobody_is_asked(tmp_path):
    rig = Rig("model", opens={}, private=("Between us", "off the record"))
    out = rig.play(tmp_path, PRIVATE_TALK)
    assert out.cards == [] and out.of(trigger="private") == []
    assert max(d["gate"]["private"] for d in out.of(trigger="line")) == 0.93   # logged all the same


# --- when Jev fails --------------------------------------------------------------------------------------------

def test_when_jev_fails_haiku_decides_that_moment_and_the_row_says_so(tmp_path):
    rig = Rig("jev", haiku={"can't remember": FACT})
    rig.jev.fail = "late"
    out = rig.play(tmp_path)
    assert [c["text"] for c in out.cards] == ["The Halvorsen paper came out in 2024."]
    stood_in = out.of(by="model", role="decide")
    assert stood_in and all(d["fallback"] is True for d in stood_in)
    failed = out.of(by="jev", trigger="line")
    assert all(d["choice"] == "error" and d["reason"] == "late" and d["gate"] is None for d in failed)
    assert rig.shadow.requests == []                      # one Haiku at a time: the shadow rests while Haiku decides
    assert [r for r in out.requests if r["step"] == "gate"] == []   # nothing reached Jev: no row, no spend


def test_when_jev_comes_back_the_gate_decides_again(tmp_path):
    rig = Rig("jev", haiku={"can't remember": FACT}, opus={"does anyone have a view": ASK})
    rig.jev.fail = "network"
    original = rig.jev.look

    def look(state, every_line=True):
        if "You should talk to" in state["recent"]:
            rig.jev.fail = None                           # back from this line on
        return original(state, every_line)

    rig.jev.look = look
    out = rig.play(tmp_path)
    assert [c["kind"] for c in out.cards] == ["fact", "question"]
    assert out.of(by="model", role="decide", choice="fact")[0]["fallback"] is True
    assert out.of(trigger="gate", shown=True)[0]["model"] == OPUS


def test_a_refused_key_turns_jev_off_for_the_session(tmp_path):
    rig = Rig("jev", haiku={"can't remember": FACT})
    rig.jev.fail = "auth"
    out = rig.play(tmp_path)
    assert rig.listener.decide_state() == {"decide_by": "model", "jev": False}
    assert rig.listener.set_decide("both") == "model"     # it cannot be switched back on
    assert len(rig.jev.states) == 1                       # asked once, never again
    assert len(out.cards) == 1 and out.of(by="model", choice="fact")[0]["role"] == "decide"


# --- both ------------------------------------------------------------------------------------------------------

def test_both_live_either_may_show_and_the_spacing_is_one(tmp_path):
    rig = Rig("both", haiku={"flight": ASK}, opus={"does anyone have a view": [ASK]})
    rig.opus.whole = True                                 # Haiku has read the line by the time the gate may ask
    out = rig.play(tmp_path)
    # Haiku's card at its first pause (22.5 s); Jev's opens at 38 s and 77 s fall inside the spacing; the last waits
    assert out.cards[0]["kind"] == "question" and out.of(by="model", shown=True)[0]["trigger"] == "pause"
    assert all(d["role"] == "decide" and not d.get("fallback") for d in out.of(by="model"))
    assert all(d["role"] == "decide" for d in out.of(by="jev", trigger="line"))
    assert rig.shadow.requests == []                      # nothing shadows: both are live
    shown = [d for d in out.decisions if d.get("shown")]
    assert {d["by"] for d in shown} == {"model", "jev"} and len(out.cards) == len(shown) == 2
    at = sorted(d["audio_end"] + d.get("waited_s", 0.0) for d in shown)
    assert at[1] - at[0] >= 85.0                          # one spacing for the two lanes


def test_both_live_share_one_conversation(tmp_path):
    rig = Rig("both", opus={"can't remember": FACT})
    rig.play(tmp_path)
    # what the writer showed is in the conversation Haiku reads next, and Haiku's turns are in the writer's
    later = [r for r in rig.haiku.requests if "The Halvorsen paper came out in 2024." in json.dumps(r["messages"])]
    assert later, "the deciding model never saw the writer's card"
    assert "How was the flight in?" in json.dumps(rig.opus.requests[0]["messages"])


# --- the switch --------------------------------------------------------------------------------------------------

def test_a_session_switched_through_all_three_keeps_both_logged(tmp_path):
    rig = Rig("model", haiku={"flight": ASK}, opus={"You should talk to": [KEEP]},
              shadow={"You should talk to": KEEP}, opens={"You should talk to": "worth_keeping"})
    rig.opus.whole = True
    # Haiku's card at 22.5 s; Jev opens at 77 s, inside the spacing, and its card comes when the spacing ends (112.5 s)
    out = rig.play(tmp_path, switches=[(40.0, "jev"), (90.0, "both"), (113.0, "model")])
    events = [e["by"] for e in out.rows("events.jsonl") if e["kind"] == "decide"]
    assert events == ["jev", "both", "model"]
    by_time = [(d["audio_end"], d["by"], d["role"], d["trigger"]) for d in out.decisions]
    assert all(role == "shadow" for at, by, role, trig in by_time if by == "jev" and trig == "line" and at <= 38.0)
    assert all(role == "decide" for at, by, role, trig in by_time if by == "jev" and trig == "line" and 49 <= at <= 104)
    assert all(role == "shadow" for at, by, role, trig in by_time if by == "jev" and trig == "line" and at >= 114)
    assert any(by == "model" and role == "shadow" for _, by, role, _ in by_time)       # Haiku's shadow, 40 to 90 s
    assert any(by == "model" and role == "decide" and at <= 38.0 for at, by, role, _ in by_time)
    assert [c["kind"] for c in out.cards] == ["question", "remember"]
    assert out.of(trigger="gate", shown=True)[0]["gate"]["choice"] == "worth_keeping"
    assert rig.listener.shadow is None and rig.listener.retired == []
    # the main conversation lost nothing across the switches: every line is in the writer's last request, once
    said = json.dumps(rig.opus.requests[-1]["messages"]) + "".join(rig.haiku.turns()[-1:])
    assert all(text in said for _, _, text in TALK[:10])


def test_set_decide_repeated_changes_nothing():
    rig = Rig("jev")
    shadow = rig.listener.shadow
    assert shadow is not None
    for _ in range(3):
        assert rig.listener.set_decide("jev") == "jev"
    assert rig.listener.shadow is shadow and rig.listener.retired == []
    with pytest.raises(ValueError):
        rig.listener.set_decide("opus")


# --- a typed line, and off the record -------------------------------------------------------------------------------

def test_a_line_typed_as_the_gate_comes_due_is_answered_first_and_the_open_waits_again():
    rig = Rig("jev", opus={"can't remember": FACT}, haiku={"what year": '{"kind": "answer", "text": "2024."}'})
    listener, engine = rig.listener, rig.engine

    async def go() -> None:
        await listener.heard({"text": "Who wrote it? I can't remember.", "audio_start": 0.0, "audio_end": 5.0,
                              "final": True}, 5.0)
        await listener.settle()
        await listener.tick(5.2)                          # the open is taken; no pause yet
        assert engine.opened is not None and not engine.busy
        task = engine.poll(7.0)                           # the pause: the gate's request begins
        assert task is not None and engine.asking is not None
        engine.say("what year was it")                    # and he types before it has read its turn
        await task
        return engine.take()

    begun, answer = asyncio.run(go())
    assert engine.opened is not None and engine.asking is None   # it waits again: his line took the request
    assert rig.opus.requests == [] and len(rig.haiku.requests) == 1
    assert "what year was it" in rig.haiku.turns()[0] and "a fast first reader" not in rig.haiku.turns()[0]
    # (F60) the request began as the gate's, with Jev's moment for the pending card; it ends with his answer, which
    # the server never puts in that card's place (`typed`), and no quick card
    assert (begun.trigger, begun.jev) == ("gate", PENDING)
    assert (answer.key, answer.typed, answer.card["text"], answer.replaces, answer.quick) == (
        begun.key, ("what year was it",), "2024.", None, False)


def test_off_the_record_nothing_is_asked_and_what_ended_is_still_collected():
    rig = Rig("jev", opus={"can't remember": FACT})
    listener = rig.listener

    async def go() -> list:
        listener.set_out(True)
        assert rig.jev.out is True
        listener.lines.append((0.0, 5.0, "Who wrote it? I can't remember."))
        listener._look_at_line()
        assert listener.looking is None and rig.jev.states == []
        listener.set_out(False)
        out = await listener.heard({"text": "Who wrote it? I can't remember.", "audio_start": 0.0,
                                    "audio_end": 5.0, "final": True}, 5.0)
        await listener.settle()
        listener.set_out(True)                            # he goes off the record while the look's row waits
        return out + listener.collect()

    out = asyncio.run(go())
    rows = [d.row for d in out if isinstance(d, engines.Decision)]
    assert [(r["by"], r["trigger"], r["gate"]["open"]) for r in rows] == [("jev", "line", True)]
    assert rig.opus.requests == [] and not rig.engine.busy   # collected, and nobody asked


# --- found by review -------------------------------------------------------------------------------------------------

SAY_IT = '{"kind": "say", "text": "It was 2024."}'


def test_an_open_over_words_a_gate_request_already_read_asks_nobody(tmp_path):
    # speech runs on, so the first open is asked 5 s later, just as the next line lands; that line opens the gate
    # too, but both models have read it by then
    talk = [(0.0, 8.0, "Who wrote that scaling paper? I can't remember the name at all."),
            (8.2, 13.0, "And does anyone have a view on whether it holds at scale?"),
            (20.0, 24.0, "Not me. I only read the abstract.")]
    rig = Rig("jev")
    out = rig.play(tmp_path, talk)
    assert len(rig.opus.requests) == 1 and len(rig.haiku.requests) == 1
    assert "does anyone have a view" in rig.opus.turns()[0]
    assert sorted((d["audio_end"], d.get("step") or "", d["held"]) for d in out.of(trigger="gate")) == [
        (8.0, "quick", None), (8.0, "write", None), (13.0, "", "asked")]


def test_an_open_asks_nobody_once_a_card_came_of_its_words():
    rig = Rig("both")
    look = rig.jev.look({"recent": "I can't remember."})
    waiting = gate.Open(40.0, look, 38.0)
    rig.engine.opens(waiting)
    assert rig.engine.opened is waiting
    rig.engine.read_to = 38.0                             # a card came of them
    rig.engine.expire(41.0)
    assert rig.engine.opened is None and rig.engine.take_dropped() == [(waiting, "asked")]
    rig.engine.opens(gate.Open(42.0, look, 38.0))         # and one that comes after it never waits
    assert rig.engine.opened is None and [why for _, why in rig.engine.take_dropped()] == ["asked"]
    again = gate.Open(43.0, look, 38.0, again=True)       # put back for a typed line: it is still owed
    rig.engine.opened = again
    rig.engine.expire(44.0)
    assert rig.engine.opened is again


def drive(listener, lines: list[tuple[float, float, str]], *, until=None, step: float = 0.25, wait: float = 3.0):
    """The listener by hand on a real clock: each line heard at its end, then ticks `step` session seconds apart
    until nothing is under way (or `until(out)` says so). Returns everything it gave the server, in order."""
    async def go() -> list:
        out: list = []
        now = 0.0
        for start, end, text in lines:
            now = end
            out += await listener.heard({"text": text, "audio_start": start, "audio_end": end, "final": True}, now)
        t0 = time.monotonic()
        while time.monotonic() - t0 < wait:
            await asyncio.sleep(0.02)
            now += step
            out += await listener.tick(now)
            if until(out) if until is not None else (now > lines[-1][1] + 3.0 and not listener.working):
                break
        return out
    return asyncio.run(go())


def rows_of(out: list) -> list[dict]:
    return [x.row if isinstance(x, engines.Decision) else x.decision for x in out
            if isinstance(x, engines.Decision) or (isinstance(x, engines.Reply) and x.decision)]


def test_haikus_own_card_answers_the_open_that_came_of_the_same_words():
    # both live. Jev is slow over a line; the pause comes first, so Haiku's own request reads the line and makes a
    # card of it. The open that then arrives over the same words asks nobody.
    rig = Rig("both", haiku={"can't remember": QUICK_FACT})
    rig.haiku.delay = 0.5
    look = rig.jev.look
    rig.jev.look = lambda state, every_line=True: (time.sleep(0.25) if every_line else None) or look(state, every_line)
    rig.listener.set_mode("talk")
    line = "We read the scaling paper last spring and argued about it for a week. Who wrote it? I can't remember."
    out = drive(rig.listener, [(0.0, 16.0, line)], step=0.5)   # 16 s of speech: its end is a pause for Haiku
    rows = rows_of(out)
    assert [(r["trigger"], r["choice"], r.get("held")) for r in rows if r["trigger"] in ("pause", "gate")] == [
        ("pause", "fact", None), ("gate", "fact", "asked")]
    assert [x.card["text"] for x in out if isinstance(x, engines.Reply) and x.card] == ["Halvorsen: 2024, I think."]
    assert len(rig.haiku.requests) == 1 and rig.opus.requests == []


def test_a_line_to_say_in_talk_mode_is_shown_as_a_card_and_covers_what_it_read(tmp_path):
    # (Dec 5) It was closed unseen in talk mode; now the composed line is a card he reads, so Jev is told he saw it.
    say = '{"kind": "say", "text": "Ask them how long the delay was."}'
    rig = Rig("both", haiku={"flight": say}, opus={"flight": say}, opens={})
    out = rig.play(tmp_path)
    assert [(c["kind"], c["text"], c["would_say"]) for c in out.cards] == [
        ("comment", "Ask them how long the delay was.", True)]
    assert [(d["shown"], d["held"]) for d in out.of(by="model", choice="say")] == [(True, None)]
    assert rig.jev.states[-1][0]["cards_shown"] == ["Ask them how long the delay was."]
    assert rig.engine.read_to > 0.0


def test_a_failed_request_of_haikus_own_gives_back_no_words_a_gate_request_read():
    rig = Rig("both")
    engine = rig.engine
    engine.read_before, engine.read_to = 0.0, 50.0        # a gate request read to 50 and ended well
    engine._requeue(([], [], [], 0.0), 60.0, retry=True)   # then a pause request failed
    assert engine.read_to == 50.0
    engine.read_before, engine.read_to = 50.0, 70.0       # a gate request under way read on to 70, and fails
    engine.asking = gate.Open(70.0, rig.jev.look({"recent": "I can't remember."}), 70.0)
    engine._requeue(([], [], [], 0.0), 71.0, retry=True)
    assert engine.read_to == 50.0


def test_in_talk_mode_the_writers_line_to_say_is_a_card_that_takes_the_quick_cards_place(tmp_path):
    # (Dec 5) It used to be closed unseen in talk mode, leaving the quick card; now it is a card as any other.
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT}, opus={"can't remember": SAY_IT}, writer_first=True)
    out = rig.play(tmp_path)
    assert [c["text"] for c in out.cards] == ["It was 2024."]       # the writer was first: no quick card shows
    rows = {d["step"]: d for d in out.of(trigger="gate") if d["audio_end"] == 38.0}
    assert (rows["quick"]["shown"], rows["quick"]["held"]) == (False, "replaced")
    assert (rows["write"]["choice"], rows["write"]["shown"], rows["write"]["held"]) == ("say", True, None)


def test_when_both_models_decline_the_words_are_dropped_not_sent_again(tmp_path):
    no = fl.Answer(False, reason="refusal")
    rig = Rig("jev", haiku={"can't remember": no}, opus={"You should talk to": KEEP, "can't remember": no})
    out = rig.play(tmp_path)
    quick, wrote = out.of(trigger="gate")[:2]
    assert (quick["choice"], quick["reason"], wrote["choice"], wrote["reason"]) == (
        "error", "refusal", "error", "refusal")
    later = next(t for t in rig.opus.turns() if "You should talk to" in t)
    assert "I can't remember." not in later
    assert [c["kind"] for c in out.cards] == ["remember"]


def test_at_the_end_the_last_look_is_recorded_and_nobody_is_asked():
    rig = Rig("jev", opus={"between us": FACT}, opens={"between us": "worth_keeping"}, private=("between us",))
    listener = rig.listener

    async def go() -> list:
        out = await listener.heard({"text": "Strictly between us, and please don't repeat this, it fell through.",
                                    "audio_start": 0.0, "audio_end": 5.0, "final": True}, 5.0)
        return out + await listener.finish()              # the session stops while Jev is still looking

    out = asyncio.run(go())
    rows = [d.row for d in out if isinstance(d, engines.Decision)]
    assert [(r["trigger"], r.get("held")) for r in rows] == [("line", None), ("gate", "stopped")]
    assert not [r for r in out if isinstance(r, engines.Reply)]   # no notice as the session stops, and no request
    assert rig.opus.requests == [] and rig.haiku.requests == []


def test_a_look_that_never_comes_back_counts_as_late(monkeypatch):
    monkeypatch.setattr(gate, "LOOK_WITHIN_S", 0.05)
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT})
    rig.jev.look = lambda state, every_line=True: time.sleep(0.4) or fjev.Look(False, reason="error")
    listener = rig.listener

    async def go() -> list:
        out = await listener.heard({"text": "Who wrote it? I can't remember.", "audio_start": 0.0,
                                    "audio_end": 5.0, "final": True}, 5.0)
        await listener.settle()
        return out + listener.collect()

    rows = [d.row for d in asyncio.run(go()) if isinstance(d, engines.Decision)]
    assert [(r["trigger"], r["choice"], r["reason"]) for r in rows] == [("line", "error", "late")]
    assert listener.down is True and rig.engine.own is True   # the deciding model decides this moment


def test_the_quick_card_is_asked_for_at_low_effort_and_the_models_own_requests_keep_theirs(monkeypatch, tmp_path):
    rig = Rig("both", haiku={"can't remember": QUICK_FACT}, opus={"can't remember": FACT})
    out = rig.play(tmp_path)                              # both live: one engine asks at its own pauses and at gates
    quick = len([r for r in out.requests if r["step"] == "quick"])
    own = len([r for r in out.requests if r["step"] == "decide"])
    efforts = [r["output_config"]["effort"] for r in rig.haiku.requests]
    assert quick >= 1 and own >= 3
    assert (efforts.count("low"), efforts.count("medium")) == (quick, own)
    monkeypatch.setenv("FAMILIAR_JEV_QUICK_EFFORT", "medium")
    assert Rig("jev").engine.quick_config.effort == "medium"
    monkeypatch.setenv("FAMILIAR_JEV_QUICK_EFFORT", "fastest")
    with pytest.raises(ValueError, match="FAMILIAR_JEV_QUICK_EFFORT"):
        Rig("jev")


def test_a_replay_never_writes_over_a_folder_that_holds_something(monkeypatch, tmp_path, capsys):
    import argparse
    monkeypatch.setattr(gate.fjev, "make", lambda: Looker())
    kept = tmp_path / "session"
    kept.mkdir()
    (kept / "transcript.jsonl").write_text('{"text": "his own words"}\n')
    args = argparse.Namespace(replay=kept, session_dir=kept, by="jev", switch=None, speed=0.0, realm="personal",
                              mode="talk")
    assert gate.cmd_replay(args) == 1
    assert "is not empty" in capsys.readouterr().err
    assert (kept / "transcript.jsonl").read_text() == '{"text": "his own words"}\n'


def pair_of_replies(key: int = 4) -> tuple[engines.Reply, engines.Reply]:
    quick = engines.Reply({"step": "quick"}, {"kind": "fact", "text": "quick"}, key=key, shown=0,
                          decision={"step": "quick"})
    wrote = engines.Reply({"step": "write"}, {"kind": "fact", "text": "full"}, replaces=key, shown=0,
                          decision={"step": "write"})
    return quick, wrote


def test_a_held_replacement_leaves_the_quick_card_as_the_one_he_saw():
    rig = Rig("jev")
    listener = rig.listener
    listener.cards = ["an earlier card he saw"]
    quick, wrote = pair_of_replies()
    rig.engine.outbox.append(quick)                       # the quick card goes out, and is shown
    assert [x.card["text"] for x in listener.collect()] == ["quick"]
    rig.engine.outbox.append(wrote)                       # then the writer's, in its place
    assert [x.replaces for x in listener.collect()] == [4]
    assert listener.cards == ["an earlier card he saw", "full"]
    listener.not_shown("off_record")                      # the server held the writer's card: the quick one is up
    assert listener.cards == ["an earlier card he saw", "quick"]


def test_a_quick_card_and_its_replacement_held_as_one_leave_nothing_he_did_not_see():
    rig = Rig("jev")
    listener = rig.listener
    listener.cards = ["an earlier card he saw"]
    rig.engine.outbox += pair_of_replies()                # both ready in one step: one card, the writer's
    out = [x for x in listener.collect() if isinstance(x, engines.Reply)]
    assert [(x.card["text"], x.key, x.replaces) for x in out] == [("full", 4, None)]
    listener.not_shown("off_record")                      # the server held it: he saw neither
    assert listener.cards == ["an earlier card he saw"]


def test_a_quick_card_and_its_replacement_pending_at_the_stop_leave_as_one():
    rig = Rig("jev")
    rig.engine.outbox += pair_of_replies()
    out = asyncio.run(rig.listener.finish())
    assert [(x.card["text"], x.replaces) for x in out if isinstance(x, engines.Reply)] == [("full", None)]
    assert [x.row["held"] for x in out if isinstance(x, engines.Decision)] == ["replaced"]


def test_the_writers_card_never_waits_for_a_slow_quick_answer():
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT}, opus={"can't remember": FACT}, writer_first=True)
    rig.haiku.delay = 0.6
    rig.listener.set_mode("talk")
    seen: list[bool] = []

    def card_is_out(out: list) -> bool:
        if not seen and any(isinstance(x, engines.Reply) and x.card for x in out):
            seen.append(bool(rig.engine.trailing))        # the quick call is still out as the card leaves
        return bool(seen) and not rig.listener.working
    out = drive(rig.listener, [(0.0, 5.0, "Who wrote it? I can't remember.")], until=card_is_out)
    assert seen == [True]
    reply = next(x for x in out if isinstance(x, engines.Reply) and x.card)
    assert reply.card["text"] == "The Halvorsen paper came out in 2024." and [r["step"] for r in reply.rows] == [
        "write"]
    later = [x for x in out[out.index(reply) + 1:] if isinstance(x, engines.Decision) and x.row.get("step") == "quick"]
    assert [(x.row["choice"], x.row["held"], x.row["shown"], x.key) for x in later] == [
        ("fact", "replaced", False, reply.key)]
    assert [c["step"] for c in later[0].calls] == ["quick"] and later[0].row["usd"] == later[0].calls[0]["usd"]


def test_a_quick_answer_slower_than_its_bound_is_let_go(monkeypatch, tmp_path):
    monkeypatch.setattr(gate, "QUICK_WITHIN_S", 0.05)
    monkeypatch.setattr(fl, "WAIT_PAST_S", 0.05)
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT})
    rig.haiku.delay = 0.6                                 # the writer says NOTHING at once; the quick card is too slow
    t0 = time.monotonic()
    out = rig.play(tmp_path, TALK[:7])
    quick, wrote = sorted(out.of(trigger="gate"), key=lambda d: d["step"])
    assert (quick["choice"], quick["reason"], wrote["choice"]) == ("error", "late", "nothing")
    assert out.cards == [] and time.monotonic() - t0 < 5.0


def test_a_look_let_go_at_its_bound_holds_the_next_ones_back_until_its_call_ends(monkeypatch):
    monkeypatch.setattr(gate, "LOOK_WITHIN_S", 0.05)
    rig = Rig("jev")
    calls: list[float] = []
    rig.jev.look = lambda state, every_line=True: calls.append(time.monotonic()) or time.sleep(0.5) or fjev.Look(
        False, reason="error")
    listener = rig.listener

    async def go() -> list:
        out = await listener.heard({"text": "One.", "audio_start": 0.0, "audio_end": 1.0, "final": True}, 1.0)
        await listener.settle()                           # let go at its bound: the call is still out
        out += await listener.heard({"text": "Two.", "audio_start": 1.0, "audio_end": 2.0, "final": True}, 2.0)
        await listener.settle()
        out += listener.collect()
        stuck = len(listener.stuck)
        await asyncio.sleep(0.6)                          # the call ended: Jev is asked again
        out += await listener.heard({"text": "Three.", "audio_start": 2.0, "audio_end": 3.0, "final": True}, 3.0)
        await listener.settle()
        return [stuck, *out, *listener.collect()]

    stuck, *out = asyncio.run(go())
    rows = [x.row for x in out if isinstance(x, engines.Decision)]
    assert [(r["audio_end"], r["reason"]) for r in rows] == [(1.0, "late"), (2.0, "late"), (3.0, "late")]
    assert stuck == 1 and len(calls) == 2                 # the second line started no call of its own


# --- found by the merge reviews (Astra, Fable; Dec 3) ----------------------------------------------------------------

FAILS = {"network": fl.Answer(False, reason="network", status=503),
         "overloaded": fl.Answer(False, reason="overloaded", status=529),
         "off_record": fl.Answer(False, reason="ai_out")}


def standing(out: list) -> list[dict]:
    """The cards that stand: a writer's card that takes a quick card's place is the same moment's."""
    return [x.card for x in out if isinstance(x, engines.Reply) and x.card and x.replaces is None]


@pytest.mark.parametrize("writer", [True, False])
@pytest.mark.parametrize("why", list(FAILS))
def test_a_gate_request_that_failed_is_asked_again_with_no_new_words_and_no_typed_line(writer, why):
    # Jev decides, so the deciding model's own pauses ask nobody: the open itself must come due again
    rig = Rig("jev", writer=writer, haiku={"can't remember": [FAILS[why], QUICK_FACT if writer else FACT]},
              opus={"can't remember": [FAILS[why], FACT]})
    listener = rig.listener
    listener.set_mode("talk")

    async def ended() -> None:
        assert rig.engine.task is not None
        await asyncio.wait_for(rig.engine.task, 3.0)

    async def go() -> list:
        out = []
        for line in TALK[:6]:
            out += await hear(listener, *line)
            await listener.settle()
        now = TALK[5][1] + 2.0
        out += await listener.tick(now)                   # a pause: the gate asks, and the calls fail
        await ended()
        asked = len(rig.haiku.requests) + len(rig.opus.requests)
        if why == "off_record":                           # he is off the record: nothing is asked meanwhile
            listener.set_out(True)
            out += listener.collect() + listener.collect()
            assert len(rig.haiku.requests) + len(rig.opus.requests) == asked
            listener.set_out(False)
        else:                                             # not before the retry deadline
            out += await listener.tick(now + 1.0)
            assert rig.engine.task.done() and len(rig.haiku.requests) + len(rig.opus.requests) == asked
            now += rig.engine.rules.retry_after
        out += await listener.tick(now + 1.5)
        await ended()
        return out + await listener.finish()

    out = asyncio.run(go())
    assert [c["text"] for c in standing(out)] == ["The Halvorsen paper came out in 2024."]
    assert (len(rig.haiku.requests), len(rig.opus.requests)) == ((2, 2) if writer else (2, 0))
    starts = [x.trigger for x in out if isinstance(x, engines.Started)]
    assert starts == ["gate", "gate"]


@pytest.mark.parametrize("how", ["switched", "refused"])
def test_a_gate_request_that_fails_once_the_model_decides_alone_is_not_asked_again(how):
    # the request is under way when he switches to the deciding model (or Jev refuses the key); then the calls fail
    rig = Rig("jev", haiku={"can't remember": [FAILS["network"]]}, opus={"can't remember": [FAILS["network"], FACT]})
    rig.haiku.delay = rig.opus.delay = 0.3
    listener = rig.listener
    listener.set_mode("talk")

    async def go() -> list:
        out = []
        for line in TALK[:6]:
            out += await hear(listener, *line)
            await listener.settle()
        now = TALK[5][1] + 2.0
        out += await listener.tick(now)                   # a pause: the gate asks
        assert rig.engine.task is not None and not rig.engine.task.done()
        if how == "switched":
            assert listener.set_decide("model") == "model"
        else:
            listener._refused()
        await asyncio.wait_for(rig.engine.task, 3.0)
        out += await listener.tick(now + 0.1)
        assert rig.engine.opened is None                  # nothing of Jev's waits while the model decides alone
        now += rig.engine.rules.retry_after + 1.5
        out += await listener.tick(now)                   # the words are the deciding model's to read, at its pause
        if rig.engine.task is not None:
            await asyncio.wait_for(rig.engine.task, 3.0)
        out += await listener.tick(now + 0.1)
        return out + await listener.finish()

    out = asyncio.run(go())
    assert [x.trigger for x in out if isinstance(x, engines.Started)] == ["gate", "pause"]
    assert len(rig.opus.requests) == 1 and not [x for x in out if isinstance(x, engines.Reply) and x.card]
    let_go = [r for r in rows_of(out) if r["trigger"] == "gate" and not r.get("step")]
    assert [r["held"] for r in let_go] == ["switched"]


def test_the_wait_before_a_failed_gate_request_is_asked_again_counts_from_the_failure(monkeypatch):
    # a slow API: both calls are given up at their bounds, well after the request began
    monkeypatch.setattr(gate, "QUICK_WITHIN_S", 0.1)
    monkeypatch.setattr(gate, "WRITE_WITHIN_S", 0.2)
    rig = Rig("jev", haiku={"can't remember": [QUICK_FACT, QUICK_FACT]}, opus={"can't remember": [FACT, FACT]})
    rig.haiku.delay = rig.opus.delay = 1.5                # past either bound and the grace after it
    rig.engine.rules = replace(rig.engine.rules, retry_after=0.5)
    listener = rig.listener
    listener.set_mode("talk")

    async def go() -> tuple[float, list]:
        out = []
        for line in TALK[:6]:
            out += await hear(listener, *line)
            await listener.settle()
        now = TALK[5][1] + 2.0
        out += await listener.tick(now)
        assert rig.engine.asking is not None
        asked = rig.engine.asking.began                   # the engine's own stamp for when it asked
        await asyncio.wait_for(rig.engine.task, 5.0)
        took = time.monotonic() - asked
        # The wait counts from the failure, which the engine stamps no earlier than the write bound after the ask and
        # no later than the task's end as seen here: never from the request (that would make retry_at now + 0.5).
        # Until Dec 3 this compared with the test's own wall clock to 0.1 s, and a loaded gate missed it by 0.02 s.
        failed = rig.engine.retry_at - rig.engine.rules.retry_after
        assert now + gate.WRITE_WITHIN_S <= failed <= now + took, (rig.engine.retry_at, now, took)
        after = await listener.tick(failed)               # the first step after the failure
        assert not [x for x in after if isinstance(x, engines.Started)] and not rig.engine.busy
        await asyncio.sleep(0.6)                          # the calls left behind end before the loop closes
        return took, out + after + await listener.finish()

    took, out = asyncio.run(go())
    assert took > 1.0 and [x.trigger for x in out if isinstance(x, engines.Started)] == ["gate"]


def test_a_researched_card_ready_with_the_quick_card_goes_out_with_every_call_of_the_writers(tmp_path):
    # the quick card and the writer's (which read a dossier first: two calls) are taken in one step, as one reply
    rig = Rig("jev", opens={"published lately": "asked_assistant"}, research=dossier_folder(tmp_path),
              haiku={"published lately": QUICK_FACT}, opus={"published lately": [reads_dossier(), said(FACT)]})
    rig.opus.whole = True
    listener = rig.listener
    listener.set_mode("casual")

    async def go() -> list:
        out = await hear(listener, *ASKED)
        await listener.settle()
        now = ASKED[1] + 2.0
        out += await listener.tick(now)                   # a pause: the gate asks both
        await asyncio.wait_for(rig.engine.task, 3.0)      # no step meanwhile: both replies wait
        out += await listener.tick(now + 0.1)
        return out + await listener.finish()

    out = asyncio.run(go())
    (reply,) = [x for x in out if isinstance(x, engines.Reply)]
    assert reply.card["text"] == "The Halvorsen paper came out in 2024." and reply.replaces is None
    assert [(r["step"], [t["tool"] for t in r["tools"]]) for r in reply.rows] == [
        ("quick", []), ("write", ["read_dossier"]), ("write", [])]
    assert reply.shown == 2 and len(rig.opus.requests) == 2
    assert reply.decision["usd"] == round(sum(r["usd"] for r in reply.rows[1:]), 6)
    assert round(rig.engine.usd, 6) == round(sum(r["usd"] for r in reply.rows), 6)


def test_going_off_the_record_under_the_writer_after_a_quick_card_is_held_not_an_error():
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT}, opus={"can't remember": FAILS["off_record"]})
    out = [x for x in drive(rig.listener, TALK[:7]) if isinstance(x, engines.Reply)]
    quick, writer = out
    assert quick.card["text"] == "Halvorsen: 2024, I think." and writer.replaces == quick.key
    assert (writer.card, writer.held, writer.error) == (None, "off_record", None)
    assert (writer.decision["step"], writer.decision["held"], writer.decision["choice"]) == (
        "write", "off_record", "nothing")


ASKED = (2.0, 6.0, "GregorOvich, what has Marlow Prentice published lately?")
LINE = '{"kind": "say", "text": "the composed line"}'


def dossier_folder(tmp_path) -> fr.Research:
    folder = tmp_path / "dossiers"
    folder.mkdir()
    (folder / "marlow-prentice.md").write_text(
        "---\nname: Marlow Prentice\nslug: marlow-prentice\n---\n\n## Who\nTides.\n")
    return fr.Research(search="web_search_20260209", dossiers=fr.load_dossiers(folder), deadline=15.0)


def reads_dossier() -> fl.Answer:
    content = [{"type": "tool_use", "id": "toolu_1", "name": "read_dossier", "input": {"slug": "marlow-prentice"}}]
    return fl.Answer(True, text="", content=content, usage=dict(USAGE), stop="tool_use")


def searched() -> fl.Answer:
    content = [{"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "prentice"}},
               {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1",
                "content": [{"type": "web_search_result", "url": "https://a", "title": "a"}]},
               {"type": "text", "text": LINE}]
    return fl.Answer(True, text=LINE, content=content, usage={**USAGE, "web_search_requests": 1}, stop="end_turn")


def said(text: str) -> fl.Answer:
    return fl.Answer(True, text=text, content=[{"type": "text", "text": text}], usage=dict(USAGE), stop="end_turn")


@pytest.mark.parametrize("by", ["jev", "both"])
@pytest.mark.parametrize("tool", ["dossier", "search"])
@pytest.mark.parametrize("writer_first", [False, True])
def test_the_writer_at_a_gate_may_research_as_the_composer_does(tmp_path, by, tool, writer_first):
    # casual conversation: someone asks the assistant something it must look up. The quick model may call no tool;
    # the writer, the composer, reads the dossier (run here, then asked again) or searches, and its line is offered
    answers = [reads_dossier(), said(LINE)] if tool == "dossier" else [searched()]
    rig = Rig(by, opens={"published lately": "asked_assistant"}, opus={"published lately": answers},
              writer_first=writer_first, research=dossier_folder(tmp_path))
    rig.opus.whole = True                                 # its second call's newest turn is the dossier's text
    rig.listener.set_mode("casual")
    out = drive(rig.listener, [ASKED])
    (reply,) = [x for x in out if isinstance(x, engines.Reply)]
    assert reply.proposal == {"text": "the composed line"} and reply.card is None and reply.held is None
    quick, first = rig.haiku.requests[0], rig.opus.requests[0]
    assert quick["tool_choice"] == {"type": "none"} and quick["messages"][-1]["content"] == fr.DECIDE_NOTE
    # the same turn, free to look; (w22 D1) the writer's copy says how long its card may run
    turn, = quick["messages"][0]["content"]
    noted = {**quick["messages"][0], "content": [{**turn, "text": f"{turn['text']}\n\n{fcanon.WRITER_NOTE}"}]}
    assert "tool_choice" not in first and first["messages"] == [noted, *quick["messages"][1:-1]]
    assert all(r["extra_headers"] == {"anthropic-beta": fr.BETA} for r in rig.haiku.requests + rig.opus.requests)
    steps = [(r["step"], [t["tool"] for t in r["tools"]]) for r in reply.rows]
    if tool == "dossier":
        result = rig.opus.requests[1]["messages"][-1]["content"][0]
        assert result["type"] == "tool_result" and "## Who" in result["content"]
        assert steps == [("quick", []), ("write", ["read_dossier"]), ("write", [])]
    else:
        assert steps == [("quick", []), ("write", ["web_search"])] and reply.rows[-1]["web_search_requests"] == 1
    assert len(rig.opus.requests) == len(steps) - 1 and reply.shown == len(reply.rows) - 1
    wrote = [r for r in reply.rows if r["step"] == "write"]
    row = reply.decision
    assert (row["step"], row["choice"], row["text"]) == ("write", "say", "the composed line")
    assert row["usd"] == round(sum(r["usd"] for r in wrote), 6)
    assert row["latency_s"] == round(sum(r["latency_s"] for r in wrote), 2)
    assert round(rig.engine.usd, 6) == round(sum(r["usd"] for r in reply.rows), 6)
    # a researched reply is kept as its line alone: no dossier and no search result rides the later requests
    assert rig.engine.messages[-1] == {"role": "assistant", "content": [{"type": "text", "text": LINE}]}
    kept = json.dumps(rig.engine.messages)
    assert "## Who" not in kept and "web_search_result" not in kept


def test_a_writer_whose_research_runs_out_of_time_is_stopped_at_the_research_deadline(tmp_path):
    research = replace(dossier_folder(tmp_path), deadline=2.5)
    rig = Rig("jev", opens={"published lately": "asked_assistant"}, research=research,
              opus={"published lately": [reads_dossier(), said(LINE)]})
    rig.opus.whole, rig.opus.delay = True, 1.0            # one call in, less than a call's time is left
    rig.listener.set_mode("casual")
    began = time.monotonic()
    out = drive(rig.listener, [ASKED], wait=6.0)
    (reply,) = [x for x in out if isinstance(x, engines.Reply)]
    assert time.monotonic() - began < 2.5 + 1.0
    assert len(rig.opus.requests) == 1 and reply.proposal is None and reply.card is None
    assert (reply.decision["step"], reply.decision["choice"], reply.decision["reason"]) == ("write", "error", "late")
    assert "tool_use" not in json.dumps(rig.engine.messages)   # no half-done research rides on


def test_in_talk_mode_the_writer_at_a_gate_looks_nothing_up(tmp_path):
    rig = Rig("jev", opus={"can't remember": FACT}, haiku={"can't remember": QUICK_FACT},
              research=dossier_folder(tmp_path))
    rig.listener.set_mode("talk")
    drive(rig.listener, TALK[:7])
    wrote = rig.opus.requests[0]
    assert wrote["tool_choice"] == {"type": "none"} and wrote["messages"][-1]["content"] == fr.DECIDE_NOTE


@pytest.mark.parametrize("obliged", [True, False])
def test_he_is_not_asked_to_go_off_the_record_about_words_he_already_went_off_the_record_at(obliged):
    # someone asks; he taps Off the record at once. The words said just before the pause are transcribed at the cut
    # and handed to the listener when he is back: Jev reads them then, and he has already done what they ask
    asked, later = (0.5, 4.0, "And this next part is off the record, please."), (9.0, 12.0, "Off the record again.")
    rig = Rig("jev", opens={}, private=("off the record", "Off the record"))
    listener = rig.listener

    async def go() -> list:
        if obliged:
            listener.paused_at(asked[1])                  # the server: he went off the record at this second
        out = await hear(listener, *asked)
        await listener.settle()
        first = [x.notice for x in out + listener.collect() if isinstance(x, engines.Reply) and x.notice]
        assert first == ([] if obliged else [gate.PRIVATE_ASK])
        listener.asked_private = None                     # well past the spacing between two asks
        out = await hear(listener, *later)                # said after he came back: this one is new to him
        await listener.settle()
        return out + listener.collect() + await listener.finish()

    assert [x.notice for x in asyncio.run(go()) if isinstance(x, engines.Reply) and x.notice] == [gate.PRIVATE_ASK]


@pytest.mark.parametrize("taken", ["while_off", "once_back"])
def test_a_look_that_ends_once_he_is_off_the_record_asks_nothing_and_starts_nothing(taken):
    # Jev's look at "off the record, please" is under way when he taps Off. Its result is taken while he is off, or
    # only once he is back; the listener alone knows he obliged (nobody tells it the second he paused at)
    asked, later = (0.5, 4.0, "And this next part is off the record, please."), (9.0, 12.0, "Off the record again.")
    rig = Rig("jev", opens={}, private=("off the record", "Off the record"))
    listener = rig.listener

    async def go() -> tuple[list, list]:
        out = await hear(listener, *asked)
        listener.set_out(True)
        await listener.settle()
        if taken == "while_off":
            out += listener.collect()
        listener.set_out(False)
        out += await listener.tick(asked[1] + 5.0)
        back = await hear(listener, *later)               # said after he came back: this one is new to him
        await listener.settle()
        return out, back + listener.collect() + await listener.finish()

    out, back = asyncio.run(go())
    assert not [x for x in out if isinstance(x, engines.Started)]
    assert not [x for x in out if isinstance(x, engines.Reply)] and not rows_of(out)[0].get("held")
    assert [x.notice for x in back if isinstance(x, engines.Reply) and x.notice] == [gate.PRIVATE_ASK]


def test_whatever_a_look_read_no_ask_starts_while_he_is_off_the_record():
    # the server hands the listener no line while he is off; the listener keeps the rule without counting on that
    rig = Rig("jev", opens={}, private=("off the record",))
    listener = rig.listener
    listener.set_out(True)
    listener.lines.append((5.0, 8.0, "Keep this off the record."))
    look = rig.jev.look({"recent": "Keep this off the record."})
    listener._private(look, 0.0, 8.0, 9.0)
    assert listener.ready == [] and listener.asked_private is None
    listener.set_out(False)
    listener._private(look, 0.0, 8.0, 9.0)
    assert [type(x) for x in listener.ready] == [engines.Started, engines.Reply]


@pytest.mark.parametrize("was", ["model", "both"])
def test_a_switch_to_jev_whose_shadow_cannot_be_built_leaves_the_listener_as_it_was(was):
    rig = Rig(was)

    def broken():
        raise fcanon.Refused("canon_refused", "the canon cannot be read")

    rig.listener.make_shadow = broken
    with pytest.raises(fcanon.Refused):
        rig.listener.set_decide("jev")
    assert rig.listener.decide_state() == {"decide_by": was, "jev": True}
    assert rig.engine.own and rig.listener.shadow is None


# --- with his words to the app (w12) -------------------------------------------------------------------------------

def test_a_line_his_words_to_the_app_claimed_reaches_neither_jev_nor_the_shadow_nor_a_gates_conversation(tmp_path):
    claimed = (41.0, TALK[6][2])                          # heard, then claimed by "app question"
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT}, opus={"can't remember": FACT})
    listener = rig.listener
    listener.set_mode("talk")

    async def go() -> None:
        for start, end, text in TALK[:7]:
            await listener.heard({"text": text, "audio_start": start, "audio_end": end, "final": True}, end)
        await listener.settle()
        listener.forget([claimed])
        await listener.finish()

    asyncio.run(go())
    assert claimed[1] not in [text for _, _, text in listener.lines] and len(listener.lines) == 6
    assert claimed[1] not in json.dumps(rig.engine.messages) and all(
        claimed[1] not in text for _, text in listener.shadow.lines)
    # and one claimed while a gate's request runs is out of the conversation the request leaves behind
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT}, opus={"can't remember": FACT})
    rig.engine.forgotten = [(31.5, TALK[5][2])]
    rig.play(tmp_path)
    assert TALK[5][2] not in json.dumps(rig.engine.messages) and fl.FORGOTTEN in json.dumps(rig.engine.messages)


@pytest.mark.parametrize("waiting", [True, False])
def test_an_open_that_came_of_a_line_his_words_to_the_app_then_claimed_asks_nobody(waiting):
    # "... I can't remember." opens Jev's gate; his next words ("app question") claim the line: before the look is
    # taken (the open is let go as it is made) or after (the open that waits is let go)
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT}, opus={"can't remember": FACT})
    listener = rig.listener
    listener.set_mode("talk")

    async def go() -> list:
        out = []
        for start, end, text in TALK[:6]:
            out += await listener.heard({"text": text, "audio_start": start, "audio_end": end, "final": True}, end)
            await listener.settle()                       # one look at a time: each line's ends before the next line
        if waiting:
            out += listener.collect()
            assert rig.engine.opened is not None
        listener.forget([(TALK[5][0], TALK[5][2])])
        assert rig.engine.opened is None
        return out + await listener.finish()

    rows = rows_of(asyncio.run(go()))
    assert [(r["trigger"], r["choice"], r["held"], r["shown"]) for r in rows if r["trigger"] == "gate"] == [
        ("gate", "fact", "claimed", False)]
    assert rig.haiku.requests == [] and rig.opus.requests == []


def test_a_quick_call_that_has_ended_is_no_work_under_way_before_its_callback_has_run():
    # the replay waits while the listener is working, without sleeping: a call that had ended, counted as under way
    # until a callback of its own ran, held the loop for good (a gate run on Atlas, Dec 3: one worker at 99% CPU)
    rig = Rig("jev")

    async def go() -> None:
        ended = asyncio.ensure_future(asyncio.sleep(0))
        await ended
        rig.engine.trailing.add(ended)                    # as it is between its end and its done-callback
        assert not rig.listener.working
        await asyncio.wait_for(rig.listener.rest(), 1.0)

    asyncio.run(go())


APP_LINE = (38.4, 40.4, "How do I end a session?")       # his, to the app: "app question" follows and claims it


def hear(listener, start: float, end: float, text: str):
    return listener.heard({"text": text, "audio_start": start, "audio_end": end, "final": True}, end)


@pytest.mark.parametrize("taken", [True, False])
def test_the_open_a_claimed_one_replaced_is_still_asked_whichever_came_first_the_claim_or_the_open(taken):
    # a line of the room's opens the gate; his question to the app opens it again before a pause; his next words
    # claim that question. The room's moment is still asked about, and his question reaches no model
    rig = Rig("jev", haiku={"can't remember": QUICK_FACT}, opus={"can't remember": FACT},
              opens={**OPENS, "end a session": "invites_question"})
    listener = rig.listener
    listener.set_mode("talk")

    async def go() -> list:
        out = []
        for line in (*TALK[:6], APP_LINE):
            out += await hear(listener, *line)
            await listener.settle()
        if taken:                                         # the second open replaced the first, then the claim came
            out += listener.collect()
            assert rig.engine.opened.audio_end == APP_LINE[1]
        listener.forget([(APP_LINE[0], APP_LINE[2])])
        out += await listener.tick(APP_LINE[1] + 2.0)     # a pause: the gate asks
        assert rig.engine.task is not None
        await asyncio.wait_for(rig.engine.task, 3.0)
        return out + await listener.finish()

    rows = [r for r in rows_of(asyncio.run(go())) if r["trigger"] == "gate"]
    assert sorted(r["step"] for r in rows if r.get("step")) == ["quick", "write"]
    assert {r["audio_end"] for r in rows if r.get("step")} == {TALK[5][1]}
    assert sorted(r["held"] for r in rows if not r.get("step")) == (["claimed", "superseded"] if taken else ["claimed"])
    assert listener.opened_at == TALK[5][1]               # Jev looks on from the room's open, not from his question
    asked = rig.haiku.turns() + rig.opus.turns()
    assert len(asked) == 2 and all("can't remember" in t and APP_LINE[2] not in t for t in asked)


def test_a_claimed_line_does_not_send_jev_back_over_the_line_before_it():
    rig = Rig("jev")
    listener = rig.listener
    look = rig.jev.look

    def slow(state, every_line=True):
        time.sleep(0.15)
        return look(state, every_line)

    async def go() -> int:
        for line in TALK[:5]:
            await hear(listener, *line)
            await listener.settle()
        rig.jev.look = slow
        before = len(rig.jev.states)
        await hear(listener, *TALK[5])                    # a look at this line is under way
        await hear(listener, *APP_LINE)                   # the next look is for this one
        listener.forget([(APP_LINE[0], APP_LINE[2])])
        await listener.settle()
        listener.collect()
        await listener.settle()
        await listener.finish()
        return len(rig.jev.states) - before

    assert asyncio.run(go()) == 1


def test_a_request_that_read_none_of_the_rooms_lines_leaves_the_words_jevs_pair_look_reads_where_they_were():
    rig = Rig("both")
    listener = rig.listener

    async def go() -> None:
        for line in TALK[:3]:
            await hear(listener, *line)
            await listener.settle()
        listener.since[id(rig.engine)] = TALK[0][1]       # the deciding model's last request read up to here
        listener._through(rig.engine, [engines.Started(41, "help")])     # an app question
        listener._through(rig.engine, [engines.Started(42, "say"),       # a typed line given up, nothing asked
                                       engines.Reply(None, key=42, error="late", typed=("who?",), reason="late")])
        assert listener.since[id(rig.engine)] == TALK[0][1]
        listener._through(rig.engine, [engines.Started(43, "pause")])    # its own request reads on
        assert listener.since[id(rig.engine)] == TALK[2][1]
        await listener.finish()

    asyncio.run(go())


def test_the_apps_answer_about_itself_is_not_a_card_jev_is_told_he_saw():
    rig = Rig("jev")
    listener = rig.listener
    listener.cards = ["a card about the room"]
    rig.engine.outbox.append(engines.Reply({"step": "help"}, {"kind": "help", "text": "Say app question."}, key=3,
                                           shown=0, typed=("how do I ask?",)))
    out = listener.collect()
    assert [x.card["kind"] for x in out if isinstance(x, engines.Reply)] == ["help"]
    assert listener.cards == ["a card about the room"]


# --- off unless switched on ---------------------------------------------------------------------------------------

def test_without_jev_the_server_gets_todays_listener(monkeypatch, tmp_path):
    monkeypatch.delenv("FAMILIAR_JEV", raising=False)
    monkeypatch.setattr(fl, "live_backends", lambda config: (Model(HAIKU), Model(OPUS), COMPOSE))
    info = engines.SessionInfo("s1", "personal", "gregorovich", "private", "mic", 16000, tmp_path)
    plain = fl.make_listener(info)
    assert type(plain) is fl.SessionListener and type(plain.engine) is fl.Engine
    monkeypatch.setenv("FAMILIAR_JEV", "on")
    monkeypatch.setenv("FAMILIAR_JEV_KEY_FILE", str(tmp_path / "none.env"))
    monkeypatch.delenv("JEV_API_KEY", raising=False)
    assert type(fl.make_listener(info)) is fl.SessionListener    # on, but no key: still today's
    monkeypatch.setenv("JEV_API_KEY", "test-key-not-a-real-one-000000")
    assert type(fl.make_listener(info)) is fl.SessionListener    # on and keyed: its client is not in this release


def test_with_a_jev_client_the_server_gets_the_gated_listener(monkeypatch, tmp_path):
    """Jev's client is not included in this release (`jev.make` is None); one plugged in gets the gated listener."""
    monkeypatch.setattr(fjev, "make", lambda: Looker())
    monkeypatch.setenv("FAMILIAR_DECIDE_BY", "jev")
    monkeypatch.setattr(fl, "live_backends", lambda config: (Model(HAIKU), Model(OPUS), COMPOSE))
    info = engines.SessionInfo("s1", "personal", "gregorovich", "private", "mic", 16000, tmp_path)
    gated = fl.make_listener(info)
    assert isinstance(gated, gate.GatedListener) and isinstance(gated.engine, gate.GatedEngine)
    assert gated.decide_state() == {"decide_by": "jev", "jev": True}
    assert gated.engine.writer.model == OPUS and gated.shadow is not None
    assert gated.shadow.composer is None and gated.shadow.research is None
    monkeypatch.setenv("FAMILIAR_SHADOW", "off")
    assert fl.make_listener(info).shadow is None
    monkeypatch.setenv("FAMILIAR_DECIDE_BY", "opus")
    with pytest.raises(ValueError, match="FAMILIAR_DECIDE_BY"):
        fl.make_listener(info)


# --- F60: a gate request's pending card (Jev's moment), and the quick card marked as a stand-in ----------------------

def played(rig: Rig, tmp_path, mode: str, talk=TALK) -> list:
    """`Rig.play`, keeping everything the listener gave the server: the starts too, which the folder passes over."""
    folder = gate.GateFolder(tmp_path / "session", mode=mode)
    items: list = []
    write = folder.replies
    folder.replies = lambda got: (items.extend(got), write(got))[1]
    rig.listener.set_mode(mode)
    asyncio.run(gate.replay(rig.listener, turns(talk), folder, speed=0))
    folder.finish()
    return items


@pytest.mark.parametrize("mode", ["casual", "talk"])
def test_a_gate_request_begins_with_jevs_moment_in_either_mode_and_no_other_request_does(tmp_path, mode):
    rig = Rig("both", opus={"can't remember": FACT})     # the deciding model's own pauses, and Jev's gate
    starts = [x for x in played(rig, tmp_path, mode) if isinstance(x, engines.Started)]
    assert {"pause", "gate"} <= {s.trigger for s in starts}
    gates = [s for s in starts if s.trigger == "gate"]
    # the look that opened it: all six moments, and the glance; talk mode too (the phone's Spoken lines NEVER)
    assert gates[0].jev == PENDING and set(gates[0].jev["moment"]) == set(MOMENTS)
    assert all(s.jev is not None for s in gates)
    assert all(s.jev is None for s in starts if s.trigger != "gate")   # pause, interval: Haiku's own


QUICK_TEXT, FACT_TEXT = json.loads(QUICK_FACT)["text"], json.loads(FACT)["text"]
ENDINGS = {   # how a gate request may end: each reply as (its card's text, quick, whether it carries the key)
    "the quick card, then the writer's": (dict(haiku={"can't remember": QUICK_FACT}, opus={"can't remember": FACT}),
                                          [(QUICK_TEXT, True, True), (FACT_TEXT, False, False)]),
    "the quick card, then the writer says nothing": (dict(haiku={"can't remember": QUICK_FACT}),
                                                     [(QUICK_TEXT, True, True), (None, False, False)]),
    "the writer's card first": (dict(haiku={"can't remember": QUICK_FACT}, opus={"can't remember": FACT},
                                     writer_first=True), [(FACT_TEXT, False, True)]),
    "the writer says nothing first: the quick card is the answer": (
        dict(haiku={"can't remember": QUICK_FACT}, writer_first=True), [(QUICK_TEXT, False, True)]),
    "neither writes": ({}, [(None, False, True)]),
    "both fail, then neither writes": (dict(haiku={"can't remember": [FAILS["network"]]},
                                            opus={"can't remember": [FAILS["network"]]}),
                                       [(None, False, True), (None, False, True)]),
}


@pytest.mark.parametrize("ending", list(ENDINGS))
def test_every_gate_request_ends_with_one_reply_of_its_key_and_only_an_early_quick_card_is_quick(ending):
    """The server's `done` for a request is made of the reply with its key, after any card of that reply: so each gate
    request's `thinking` (and the pending card under its id) ends with exactly one `done` of the same id. A reply with
    no key is the writer's after an early quick card: a request of its own, begun and ended at once."""
    kwargs, want = ENDINGS[ending]
    rig = Rig("jev", **kwargs)
    rig.listener.set_mode("casual")
    # Two instant fakes race on their threads: if the writer finished before the listener's tick took the quick card,
    # both are taken in one step and go out as the writer's alone (`_joined`), which is the "writer's card first"
    # ending. Where the ending is the quick card first, the writer waits until that card has been handed out.
    if ending == "the quick card, then the writer's":
        rig.opus.hold = threading.Event()

    def ended(out: list) -> bool:
        if rig.opus.hold is not None and any(isinstance(x, engines.Reply) and x.quick for x in out):
            rig.opus.hold.set()
        return len([x for x in out if isinstance(x, engines.Reply)]) >= len(want) and not rig.listener.working
    out = drive(rig.listener, TALK[:7], until=ended)
    starts = [x for x in out if isinstance(x, engines.Started)]
    replies = [x for x in out if isinstance(x, engines.Reply)]
    assert [(r.card["text"] if r.card else None, r.quick, r.key is not None) for r in replies] == want
    assert starts and all((s.trigger, s.jev) == ("gate", PENDING) for s in starts)
    for s in starts:
        (end,) = [r for r in replies if r.key == s.key]
        assert out.index(s) < out.index(end)
    assert all(r.replaces in {s.key for s in starts} for r in replies if r.key is None)
