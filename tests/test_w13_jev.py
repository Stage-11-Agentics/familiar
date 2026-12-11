"""Wave 13: Jev, the optional external decision model (its client is not included in this release). The rule, the
state, the questions, the stub client and the configuration. No network, key or model."""
import json

import pytest

from familiar import jev

KEY = "test-key-not-real"
GOOD = {
    "moment": {"choice": "unsure_fact",
               "probabilities": {"nothing": 0.04, "unsure_fact": 0.57, "open_question": 0.39}},
    "worth_a_glance": 0.9, "mid_thought": 0.1, "covered": 0.05, "private": 0.02,
}
ENV = ("FAMILIAR_JEV", "FAMILIAR_JEV_MODEL", "FAMILIAR_JEV_KEY_FILE", "JEV_API_KEY",
       "FAMILIAR_JEV_OPEN_AT", "FAMILIAR_JEV_GLANCE_AT", "FAMILIAR_JEV_COVERED_AT", "FAMILIAR_JEV_MID_AT")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ENV:
        monkeypatch.delenv(name, raising=False)


def answers(nothing=0.04, glance=0.9, mid=0.1, covered=0.05, private=0.02, **others) -> dict:
    probs = others or {"unsure_fact": 1.0 - nothing}
    return {"moment": {"choice": "unsure_fact", "probabilities": {"nothing": nothing, **probs}},
            "worth_a_glance": glance, "mid_thought": mid, "covered": covered, "private": private}


STATE = jev.state([(0.0, 5.0, "who wrote that paper")], 0.0, 6.0, [], "gregorovich")
T = jev.Thresholds()


# --- the client: a stub in this release ------------------------------------------------------------------------

def test_the_stub_makes_no_call_and_says_why():
    j = jev.Jev(KEY)
    asked = j.ask(STATE, jev.questions())
    assert (asked.ok, asked.reason, asked.answers, asked.usd) == (False, jev.NOT_INCLUDED, {}, 0.0)
    look = j.look(STATE)
    assert (look.ok, look.reason, look.usd, look.moment) == (False, jev.NOT_INCLUDED, 0.0, {})
    j.set_out(True)
    assert j.ask(STATE, jev.questions()).reason == "ai_out" and j.look(STATE).reason == "ai_out"


class Answering(jev.Jev):
    """A client plugged in behind `ask`, answering from a script."""

    def __init__(self, reply: jev.Asked, **kw):
        super().__init__(KEY, **kw)
        self.reply, self.seen = reply, []

    def ask(self, state, questions, within=None):
        self.seen.append((state, questions))
        return self.reply


def test_a_look_turns_a_clients_answers_into_the_rule_and_carries_what_it_cost():
    j = Answering(jev.Asked(True, answers=GOOD, model="jev", usage={"input_tokens": 1000}, usd=0.0001,
                            latency_s=0.2))
    look = j.look(STATE)
    assert look.ok and look.open and look.kind == "fact" and look.choice == "unsure_fact"
    assert (look.model, look.usd, look.latency_s) == ("jev", 0.0001, 0.2)
    assert set(j.seen[0][1]) == {"moment", *jev.YES_NO}
    json.dumps(look.gate())
    assert look.moment == {"nothing": 0.04, "unsure_fact": 0.57, "open_question": 0.39}   # (F60) as Jev named them
    broken = Answering(jev.Asked(True, answers={"moment": {"choice": "nothing"}}, model="jev", usd=0.0001)).look(STATE)
    assert (broken.ok, broken.reason, broken.usd) == (False, "error", 0.0001)
    failed = Answering(jev.Asked(False, reason="auth", status=401, latency_s=0.1)).look(STATE)
    assert (failed.ok, failed.reason, failed.status, failed.usd) == (False, "auth", 401, 0.0)


def test_the_look_keeps_each_moment_choice_with_its_probability_to_three_places():
    """(F60) The phone's pending card shows Jev's probability for each moment: every choice the answer names."""
    probs = {"nothing": 0.031234, "unsure_fact": 0.61789, "open_question": 0.2, "invites_question": 0.0004,
             "worth_keeping": 0.1501, "asked_assistant": 0.000376}
    assert jev.read(answers(nothing=probs.pop("nothing"), **probs), T, True)["moment"] == {
        "nothing": 0.031, "unsure_fact": 0.618, "open_question": 0.2, "invites_question": 0.0, "worth_keeping": 0.15,
        "asked_assistant": 0.0}
    assert jev.Look(False, reason="late").moment == {}


# --- the rule --------------------------------------------------------------------------------------------------

def test_rule_opens():
    r = jev.read(answers(), T, True)
    assert r["open"] and r["hold"] is None and r["kind"] == "fact" and r["choice"] == "unsure_fact"


def test_rule_shut_on_low_p_open_or_low_glance_without_a_hold():
    low_open = jev.read(answers(nothing=0.5), T, True)
    assert not low_open["open"] and low_open["hold"] is None
    low_glance = jev.read(answers(glance=0.3), T, True)
    assert not low_glance["open"] and low_glance["hold"] is None


def test_rule_holds_for_covered_which_wins_over_mid_thought():
    r = jev.read(answers(covered=0.97), T, True)
    assert (r["open"], r["hold"]) == (False, "covered")
    r = jev.read(answers(covered=0.97, mid=0.9), T, True)
    assert r["hold"] == "covered"


def test_rule_holds_for_mid_thought_only_when_looking_at_every_line():
    r = jev.read(answers(mid=0.9), T, True)
    assert (r["open"], r["hold"]) == (False, "mid_thought")
    r = jev.read(answers(mid=0.9), T, False)
    assert (r["open"], r["hold"]) == (True, None)


def test_rule_no_hold_when_the_gate_would_not_have_opened_anyway():
    assert jev.read(answers(nothing=0.9, covered=0.99), T, True)["hold"] is None


def test_rule_sums_the_kinds_and_ignores_unknown_choices():
    r = jev.read(answers(nothing=0.04, unsure_fact=0.57, open_question=0.39), T, True)
    assert r["kind"] == "fact" and r["p_open"] == pytest.approx(0.96)
    r = jev.read(answers(nothing=0.1, unsure_fact=0.3, open_question=0.3, invites_question=0.35, mystery=0.25), T, True)
    assert r["kind"] == "fact"                                  # 0.6 of fact beats 0.35 of question
    assert r["p_open"] == pytest.approx(0.9)                    # the unknown choice still counts toward p_open
    only_unknown = jev.read(answers(nothing=0.2, mystery=0.8), T, True)
    assert only_unknown["kind"] is None and only_unknown["p_open"] == pytest.approx(0.8)


def test_rule_thresholds_are_the_given_ones():
    t = jev.Thresholds(open_at=0.99)
    assert not jev.read(answers(nothing=0.04), t, True)["open"]


@pytest.mark.parametrize("bad", [
    {}, {"moment": {"choice": "x"}}, {"moment": {"choice": "nothing", "probabilities": []}},
    {"moment": {"choice": 3, "probabilities": {}}},
    {"moment": {"choice": "nothing", "probabilities": {"nothing": "high"}}},
    {"moment": {"choice": "nothing", "probabilities": {"nothing": True}}},
])
def test_rule_rejects_malformed_moments(bad):
    with pytest.raises(ValueError):
        jev.read(bad, T, True)


def test_rule_rejects_a_missing_or_mistyped_yes_or_no():
    for name in jev.YES_NO:
        gone = answers()
        del gone[name]
        with pytest.raises(ValueError):
            jev.read(gone, T, True)
        typed = answers()
        typed[name] = "yes"
        with pytest.raises(ValueError):
            jev.read(typed, T, True)
        shaped = answers()
        shaped[name] = {"p": 0.5}
        with pytest.raises(ValueError):
            jev.read(shaped, T, True)


# --- the state -------------------------------------------------------------------------------------------------

def line(start, end, text="x"):
    return (float(start), float(end), text)


def test_state_recent_is_what_ended_after_since_and_by_until():
    lines = [line(0, 10, "one"), line(10, 20, " two "), line(20, 30, "three"), line(30, 40, "four")]
    s = jev.state(lines, 10.0, 30.0, [], "gregorovich")
    assert s["recent"] == "[00:10] two\n[00:20] three"
    assert s["earlier"] == "[00:00] one"
    assert set(s) == {"setting", "earlier", "recent", "cards_shown"}


def test_state_recent_never_reaches_back_past_the_window():
    lines = [line(i * 10, i * 10 + 9, f"l{i}") for i in range(20)]
    s = jev.state(lines, 0.0, 190.0, [], "gregorovich")
    assert jev.WINDOW_S == 45.0
    assert s["recent"].splitlines() == [f"[{jev.clock(i * 10)}] l{i}" for i in range(14, 19)]
    assert "l13" in s["earlier"] and "l14" not in s["earlier"]


def test_state_earlier_reaches_back_a_fixed_span_and_says_when_empty():
    lines = [line(0, 5, "old"), line(290, 300, "kept"), line(300, 310, "now")]
    s = jev.state(lines, 300.0, 310.0, [], "gregorovich")
    assert s["recent"] == "[05:00] now"
    assert s["earlier"] == "[04:50] kept"                       # 300 - 240 = 60: the line ending at 5 is out
    empty = jev.state([line(0, 5, "now")], 0.0, 5.0, [], "gregorovich")
    assert empty["earlier"] == "(nothing yet)" and empty["recent"] == "[00:00] now"


def test_state_skips_blank_lines_and_uses_a_clock_past_the_hour():
    lines = [line(3700, 3705, "   "), line(3710, 3720, "hello")]
    s = jev.state(lines, 3600.0, 3725.0, [], "gregorovich")
    assert s["recent"] == "[1:01:50] hello"


def test_state_keeps_the_last_three_cards():
    cards = ["a", "b", "c", "d", "e"]
    assert jev.state([], 0.0, 1.0, cards, "gregorovich")["cards_shown"] == ["c", "d", "e"]
    assert jev.state([], 0.0, 1.0, cards[:2], "gregorovich")["cards_shown"] == ["a", "b"]
    assert jev.state([], 0.0, 1.0, [], "gregorovich")["cards_shown"] == []


def test_setting_names_the_assistant():
    assert "called GregorOvich;" in jev.setting("gregorovich")
    assert "called Phosphor;" in jev.setting("phosphor")
    assert jev.setting("gregorovich").startswith("A conversation or a talk at a conference")


def test_questions_are_fresh_each_time():
    a = jev.questions()
    a["moment"]["options"].clear()
    assert len(jev.questions()["moment"]["options"]) == 6
    assert set(jev.questions()["moment"]["options"]) == {jev.NOTHING, *jev.KINDS}
    assert set(a) == {"moment", *jev.YES_NO} and all(q["question"] for q in a.values())


# --- configuration ---------------------------------------------------------------------------------------------

def test_thresholds_default_and_environment(monkeypatch):
    assert jev.thresholds() == jev.Thresholds(0.60, 0.60, 0.50, 0.50)
    monkeypatch.setenv("FAMILIAR_JEV_OPEN_AT", "0.8")
    monkeypatch.setenv("FAMILIAR_JEV_GLANCE_AT", "1")
    monkeypatch.setenv("FAMILIAR_JEV_COVERED_AT", "0.25")
    monkeypatch.setenv("FAMILIAR_JEV_MID_AT", "0.4")
    assert jev.thresholds() == jev.Thresholds(0.8, 1.0, 0.25, 0.4)


@pytest.mark.parametrize("var", ["FAMILIAR_JEV_OPEN_AT", "FAMILIAR_JEV_GLANCE_AT", "FAMILIAR_JEV_COVERED_AT",
                                 "FAMILIAR_JEV_MID_AT"])
@pytest.mark.parametrize("bad", ["0", "-0.1", "1.5", "high", "nan"])
def test_thresholds_reject_a_bad_value_naming_it(monkeypatch, var, bad):
    monkeypatch.setenv(var, bad)
    with pytest.raises(ValueError) as caught:
        jev.thresholds()
    assert var in str(caught.value) and repr(bad) in str(caught.value)


def test_load_key_from_a_file(tmp_path, monkeypatch):
    path = tmp_path / "jev-key.env"
    path.write_text("# a comment\nexport JEV_API_KEY='abc123'\n")
    monkeypatch.setenv("JEV_API_KEY", "from-env")
    assert jev.load_key(path) == "abc123"
    monkeypatch.setenv("FAMILIAR_JEV_KEY_FILE", str(path))
    assert jev.load_key() == "abc123"


def test_load_key_from_the_environment_else_none(tmp_path, monkeypatch):
    assert jev.load_key() is None
    monkeypatch.setenv("FAMILIAR_JEV_KEY_FILE", str(tmp_path / "missing.env"))
    assert jev.load_key() is None
    monkeypatch.setenv("JEV_API_KEY", "from-env")
    assert jev.load_key() == "from-env"
    empty = tmp_path / "empty.env"
    empty.write_text("nothing here\n")
    assert jev.load_key(empty) == "from-env"


def test_enabled_defaults_off(monkeypatch):
    assert jev.enabled() is False
    for value in ("on", "1", "TRUE", "True"):
        monkeypatch.setenv("FAMILIAR_JEV", value)
        assert jev.enabled() is True
    for value in ("", "off", "0", "no"):
        monkeypatch.setenv("FAMILIAR_JEV", value)
        assert jev.enabled() is False


def test_make_is_none_in_this_release_whatever_the_switch_and_key(monkeypatch):
    assert jev.make() is None
    monkeypatch.setenv("FAMILIAR_JEV", "on")
    monkeypatch.setenv("JEV_API_KEY", KEY)
    assert jev.enabled() and jev.load_key() == KEY and jev.make() is None
