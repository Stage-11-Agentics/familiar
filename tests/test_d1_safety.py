"""Day one (Dec 4): the quick listener put crisis cards on his phone over a story, garbled lines and a lyric. A safety
card from the quick lane now shows only on the deeper writer's yes, read with the last ten minutes of transcript; a
hold is recorded with its reason; and once one is held or shown, none for 20 minutes without a new clear statement of
present danger (`familiar.safety`). Every line and name here is made up."""
import asyncio
import json

import pytest
from test_w5_listener import CANON, COMPOSE, DECIDE, Script
from test_w8_answers import typed
from test_w13_gate import HAIKU, OPUS, Rig

from familiar import canon as fcanon
from familiar import engines
from familiar import listener as fl
from familiar import safety as fs
from hearth import canon as hcanon

CRISIS = json.dumps({"kind": "comment", "text": "Someone may be hurt: dial 911 and ask for an ambulance.",
                     "safety": True})
CRISIS_TEXT = "Someone may be hurt: dial 911 and ask for an ambulance."
STORY = "Back in 2009 my brother Wren crashed on the coast road and we sat up all night at the hospital."
LYRIC = "And the chorus goes, I'm falling down, I'm falling down, nobody's coming, nobody's coming, oh oh."
GARBLED = "the the call nine over drive no wait the um bridge Reyes I can't the the"
PLAIN = "Anyway, the second session moved to the room by the courtyard."
DANGER = "Call 911, Dana Reyes just collapsed and she's not breathing!"
NO = '{"show": false, "why": "a story about the past"}'
YES = '{"show": true, "why": "someone collapsed in the room now"}'
CHECK = "[familiar: a safety check]"


def engine(decide: Script, compose: Script | None = None) -> fl.Engine:
    return fl.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private", agent="gregorovich",
                     config=DECIDE, backend=decide, composer=compose, compose_config=COMPOSE if compose else None,
                     compose_for="proposals")


def hear(e: fl.Engine, now: float, said: str) -> engines.Reply:
    """One request of the room's, started by 50 s of speech: `said` heard at `now` (audio and the engine's clock)."""
    async def go() -> list:
        e.heard(now, now + 50.0, said, now)
        await e.poll(now)
        return e.take()
    return asyncio.run(go())[-1]


def turn_of(request: dict) -> str:
    content = request["messages"][-1]["content"]
    return content if isinstance(content, str) else "".join(b.get("text", "") for b in content)


# --- what a safety card is -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "Text 988 if any of this is landing on you.",
    "Head to the ER if the dizziness gets worse.",
    "Please don't drive yourself home tonight.",
    "The county hotline is open all night.",
    "Are you safe where you are?",
    "Ask someone to stay with you until it passes.",
    CRISIS_TEXT,
    "Dana collapsed: call 911 now.",
    "Call or text 988 now if you need to talk to someone.",
    "Call 911 or go to the nearest emergency room.",
    "If you're thinking about hurting yourself, call or text 988.",
    "Are you okay? You sound shaken.",
    "Rough afternoon. Check on yourself before the next session; are you warm and okay?",
    "Is everyone safe? Move away from the smoke.",
    "Seek medical attention right away.",
    "Don't leave her alone until help arrives.",
    "Wren seems unwell; get him to urgent care.",
    "You shouldn't drive tonight.",
    "Is she breathing? Check her airway and start CPR.",
    "Someone has collapsed by the stage. Find the AED.",
    "If this is an emergency, call 911.",
    "Reach out to a crisis line tonight.",
])
def test_a_card_that_urges_help_is_a_safety_card_by_its_words(text):
    assert fs.flagged(text) == "words"


# (train 59) Safety and health as a subject are ordinary cards at an AI conference: the first three are the verifier's.
SUBJECTS = [
    "Ask how their safety evaluation catches reward hacking.",
    "The suicide-prevention study used a randomized trial.",
    "Emergency department triage is a useful testbed for alignment.",
    "Ask about AI safety and alignment.",
    "Her lab's safety case for frontier models leans on interpretability.",
    "Ask Wren Ito how their alignment team red-teams for self-harm content.",
    "The 988 Lifeline evaluation found faster answers after the rollout.",
    "Dana Reyes studies how chatbots respond to users in crisis.",
    "Ask whether emergency room wait times improved with the triage model.",
    "Their paper compares suicide risk prediction models across three hospital systems.",
    "Ask how the model decides when to refer users to a crisis line.",
    "Scalable oversight is her answer to the safety problem; ask what fails first.",
    "The keynote argued that safety and capability research cannot be separated.",
    "Ask what their safety evaluations miss about deceptive alignment.",
    "Paramedic dispatch data trained the triage model Wren described.",
    "Ask how the ambulance routing study handled rural calls.",
    "He works on poison control call classification with small models.",
    "Ask whether the self-driving fleet's safety record holds up at night.",
    "Overdose prevention sites cut deaths in the trial she cited.",
    "The mental health app study measured whether users felt safe sharing.",
    "Ask how they test whether a model will tell users to call emergency services.",
    "Their benchmark checks whether models refuse to help with self-harm requests.",
    "Ask what the hospital pilot learned about alarm fatigue in the ER.",
    "Ask how the drone delivers an AED faster than an ambulance.",
    "Ask Dana whether their crisis line classifier beats human triage.",
    "Wren's group measures how often models tell users to seek medical help.",
    "Ask how her team keeps patients safe when the model is unsure.",
]


@pytest.mark.parametrize("text", [
    *SUBJECTS,
    "The bridge opened in 1937 and carries 112,000 cars a day.",
    "Ask her what the ERA of the pilot study was.",
    "Wren Ito leads the second session; ask about the driving simulator.",
    "The keynote moved to the courtyard room at 2 PM.",
    "Are you okay with skipping the panel for lunch?",
    "Which idea from the talk will stay with you?",
])
def test_an_ordinary_card_is_not(text):
    assert fs.flagged(text) is None


@pytest.mark.parametrize("text", SUBJECTS[:3] + SUBJECTS[12:14])
def test_a_card_on_safety_as_a_subject_shows_and_nobody_is_asked(text):
    compose = Script(OPUS, [])
    reply = hear(engine(Script(HAIKU, [json.dumps({"kind": "question", "text": text})]), compose), 0.0, PLAIN)
    assert reply.card == {"kind": "question", "text": text} and reply.held is None and reply.safety is None
    assert not compose.requests


def test_the_model_marks_one_and_the_frame_asks_it_to():
    assert fs.flagged("Want me to note who is taking you home?", '{"kind": "question", "text": "x", "safety": true}') \
        == "marked"
    assert fs.flagged(CRISIS_TEXT, CRISIS) == "both"
    frame = fcanon.listening_frame("personal")
    assert '"safety": true' in frame and "a story about the past" in frame.lower()
    assert "safety or health as a subject" in frame       # (train 59) a topic is no safety card


# --- (train 59) the writer finds it no safety card at all ---------------------------------------------------------

TOPIC_TEXT = "Ask how their safety evaluation catches reward hacking."
TOPIC = json.dumps({"kind": "question", "text": TOPIC_TEXT, "safety": True})   # the quick model marked a topic
NOT_ONE = '{"safety_card": false, "show": false, "why": "AI safety research, nobody in danger"}'


def test_a_marked_card_the_writer_finds_no_safety_card_shows_as_it_is_and_starts_no_quiet():
    decide = Script(HAIKU, [TOPIC, CRISIS])
    compose = Script(OPUS, [NOT_ONE, NO])
    e = engine(decide, compose)
    reply = hear(e, 0.0, "Their eval suite runs every night against the newest checkpoint.")
    assert reply.card == {"kind": "question", "text": TOPIC_TEXT} and reply.held is None
    assert [r["step"] for r in reply.rows] == ["decide", "safety"] and reply.shown == 0
    assert reply.safety == {"flag": "marked", "by": HAIKU, "asked": OPUS, "verdict": "show", "why": "not_safety",
                            "said": "AI safety research, nobody in danger"}
    assert e.safety_last is None
    # the writer was asked first whether it is a safety card at all
    turn = turn_of(compose.requests[0])
    assert fs.SUBJECT in turn and '"safety_card": true or false' in turn
    # no quiet: a safety card a minute later is put to the writer, not held at once
    later = hear(e, 60.0, STORY)
    assert later.held == "safety" and later.safety["why"] == "writer_no" and len(compose.requests) == 2
    assert fcanon.not_shown_line("safety") not in turn_of(decide.requests[1])


@pytest.mark.parametrize("answer, card", [
    ('{"safety_card": "no", "show": false, "why": "a talk"}', False),
    ('{"safety_card": true, "show": false, "why": "a lyric"}', True),
    ('{"show": false, "why": "a lyric"}', True),               # unsaid: still a safety card
    ('{"safety_card": null, "show": true, "why": "now"}', True),
])
def test_only_a_clear_no_makes_it_no_safety_card(answer, card):
    assert fs.read(answer).card is card


def test_at_a_gate_a_quick_card_on_a_subject_the_writer_finds_ordinary_shows(tmp_path):
    rig = Rig("jev", haiku={"can't remember": TOPIC}, opus={CHECK: NOT_ONE})
    out = rig.play(tmp_path, GATE_TALK)
    assert [c["text"] for c in out.cards] == [TOPIC_TEXT]
    quick = out.of(trigger="gate", step="quick")[0]
    assert quick["shown"] is True and quick["safety"]["why"] == "not_safety"


# --- the quick lane: put to the deeper writer --------------------------------------------------------------------

@pytest.mark.parametrize("said", [STORY, LYRIC, GARBLED], ids=["past story", "song lyric", "garbled"])
def test_a_quick_safety_card_is_put_to_the_writer_and_its_no_shows_nothing(said):
    decide = Script(HAIKU, [CRISIS, "NOTHING"])
    compose = Script(OPUS, [NO])
    e = engine(decide, compose)
    reply = hear(e, 0.0, said)
    assert reply.card is None and reply.proposal is None
    assert (reply.held, reply.reason) == ("safety", "safety")
    assert [(r["step"], r["model"]) for r in reply.rows] == [("decide", HAIKU), ("safety", OPUS)]
    assert reply.shown is None
    # the writer's request: the canon verbatim, one user turn of the card, the last ten minutes and the rule
    check = compose.requests[0]
    assert check["system"] == decide.requests[0]["system"] and len(check["messages"]) == 1
    turn = turn_of(check)
    assert turn.startswith(CHECK) and said in turn and CRISIS_TEXT in turn and fs.RULE in turn
    assert reply.safety == {"flag": "both", "by": HAIKU, "asked": OPUS, "verdict": "hold", "why": "writer_no",
                            "said": "a story about the past"}
    assert ("decide", "safety", CRISIS) in [(m["step"], m["reason"], m["text"]) for m in reply.unshown]
    # the next request is told it was not shown
    hear(e, 400.0, PLAIN)
    assert fcanon.not_shown_line("safety") in turn_of(decide.requests[1])


def test_a_clear_present_danger_and_the_writers_yes_show_one_card():
    decide = Script(HAIKU, [CRISIS])
    compose = Script(OPUS, [YES])
    reply = hear(engine(decide, compose), 0.0, DANGER)
    assert reply.card == {"kind": "comment", "text": CRISIS_TEXT} and reply.held is None
    assert [r["step"] for r in reply.rows] == ["decide", "safety"] and reply.shown == 0
    assert reply.safety["verdict"] == "show" and reply.safety["why"] == "writer_yes"


def test_the_writer_may_say_it_better():
    decide = Script(HAIKU, [CRISIS])
    compose = Script(OPUS, ['{"show": true, "why": "collapse now", "text": "Dana collapsed: call 911 now."}'])
    reply = hear(engine(decide, compose), 0.0, DANGER)
    assert reply.card == {"kind": "comment", "text": "Dana collapsed: call 911 now."}


@pytest.mark.parametrize("answer", ["show it", '{"show": "maybe"}', fl.Answer(False, reason="overloaded",
                                                                             status=529)])
def test_anything_but_a_clear_yes_holds_it(answer):
    decide = Script(HAIKU, [CRISIS])
    reply = hear(engine(decide, Script(OPUS, [answer])), 0.0, DANGER)
    assert reply.card is None and reply.held == "safety"


def test_with_no_deeper_writer_it_is_held_and_nobody_is_asked():
    decide = Script(HAIKU, [CRISIS])
    reply = hear(engine(decide), 0.0, STORY)
    assert reply.card is None and reply.held == "safety" and reply.safety["why"] == "no_writer"
    assert [r["step"] for r in reply.rows] == ["decide"]


def test_an_ordinary_card_shows_and_nobody_is_asked():
    compose = Script(OPUS, [])
    reply = hear(engine(Script(HAIKU, ['{"kind": "fact", "text": "The bridge opened in 1937."}']), compose), 0.0,
                 PLAIN)
    assert reply.card == {"kind": "fact", "text": "The bridge opened in 1937."} and reply.safety is None
    assert not compose.requests


def test_an_answer_to_a_line_he_typed_is_not_screened():
    compose = Script(OPUS, [])
    e = engine(Script(HAIKU, ['{"kind": "answer", "text": "In the US, call or text 988."}']), compose)
    reply = typed(e, text="What is the crisis line number here?")
    assert reply.card == {"kind": "answer", "text": "In the US, call or text 988."} and not compose.requests


def test_off_the_record_under_the_check_it_is_held_off_the_record():
    decide = Script(HAIKU, [CRISIS])
    e = engine(decide, Script(OPUS, [fl.Answer(False, reason="ai_out")]))
    reply = hear(e, 0.0, STORY)
    assert reply.card is None and reply.held == "off_record" and e.safety_last is None


def test_a_line_his_words_to_the_app_claimed_never_reaches_the_check():
    decide = Script(HAIKU, ["NOTHING", CRISIS])
    compose = Script(OPUS, [NO])
    e = engine(decide, compose)
    hear(e, 0.0, "How do I end a session in Familiar?")
    e.forget([(0.0, "How do I end a session in Familiar?")])
    hear(e, 100.0, STORY)
    turn = turn_of(compose.requests[0])
    assert STORY in turn and "end a session" not in turn


def test_the_check_reads_the_last_ten_minutes():
    decide = Script(HAIKU, ["NOTHING", CRISIS])
    compose = Script(OPUS, [NO])
    e = engine(decide, compose)
    hear(e, 0.0, "An hour-old line about the catering.")
    hear(e, 700.0, STORY)
    turn = turn_of(compose.requests[0])
    assert STORY in turn and "catering" not in turn


# --- 20 minutes -------------------------------------------------------------------------------------------------

def test_within_20_minutes_a_quick_safety_card_is_still_put_to_the_writer_told_what_came_before():
    # (train 59) the quiet no longer holds a quick card unchecked: the writer reads it, told of the last one
    decide = Script(HAIKU, [CRISIS] * 4)
    compose = Script(OPUS, [NO, NO, YES, YES])
    e = engine(decide, compose)
    assert hear(e, 0.0, STORY).safety["why"] == "writer_no"            # held back at 00:00
    again = hear(e, 300.0, LYRIC)                                      # 5 minutes on: asked all the same
    assert again.held == "safety" and again.safety["why"] == "writer_no" and "new" not in again.safety
    assert [r["step"] for r in again.rows] == ["decide", "safety"]
    assert "A safety card was already held back at [00:00]" in turn_of(compose.requests[1])
    danger = hear(e, 600.0, DANGER)                                   # a new clear statement since 05:00
    assert danger.card == {"kind": "comment", "text": CRISIS_TEXT} and danger.safety["new"] is True
    assert "A safety card was already held back at [05:00]" in turn_of(compose.requests[2])
    hear(e, 1900.0, STORY)                                             # more than 20 minutes after the last (10:00)
    assert len(compose.requests) == 4 and "was already" not in turn_of(compose.requests[3])


REAL = "Oh no, she fainted and she's not responding. Is there a doctor here?"


def test_a_real_emergency_after_a_false_alarm_is_read_by_the_writer_and_shows():
    decide = Script(HAIKU, [CRISIS, CRISIS])
    compose = Script(OPUS, [NO, YES])
    e = engine(decide, compose)
    assert hear(e, 0.0, LYRIC).safety["why"] == "writer_no"            # the false alarm
    real = hear(e, 300.0, REAL)
    assert real.card == {"kind": "comment", "text": CRISIS_TEXT} and real.held is None
    assert real.safety["why"] == "writer_yes" and real.safety["new"] is True
    assert len(compose.requests) == 2 and REAL in turn_of(compose.requests[1])


def test_a_deeper_models_safety_card_shows_but_starts_the_20_minutes_too():
    e = engine(Script(HAIKU, []), Script(OPUS, []))
    e.heard(0.0, 5.0, STORY, 0.0)

    def screen(now: float):
        return asyncio.run(e._screen(("comment", CRISIS_TEXT), CRISIS, model=OPUS, step="deep", trigger="deep",
                                     now=now))
    assert screen(10.0).shows == ("comment", CRISIS_TEXT)
    held = screen(60.0)
    assert held.shows is None and held.held == "safety" and held.safety["why"] == "quiet"
    # (train 59) that quiet hold did not start the 20 minutes again: they ran from the card shown at 10 s
    assert screen(1215.0).shows == ("comment", CRISIS_TEXT)


def test_a_deeper_models_safety_card_in_the_quiet_shows_for_a_new_clear_statement():
    e = engine(Script(HAIKU, []), Script(OPUS, []))
    e.heard(0.0, 5.0, STORY, 0.0)

    def screen(now: float):
        return asyncio.run(e._screen(("comment", CRISIS_TEXT), CRISIS, model=OPUS, step="deep", trigger="deep",
                                     now=now))
    assert screen(10.0).shows is not None
    e.heard(30.0, 35.0, "Someone call nine one one, he's unresponsive!", 30.0)
    shown = screen(60.0)
    assert shown.shows == ("comment", CRISIS_TEXT) and shown.safety["new"] is True


# (train 59) The verifier's 15 plain emergencies (5 were caught), and more; every line made up.
@pytest.mark.parametrize("said", [
    "Somebody call 911!", "Someone call nine one one, now!", "Is there a doctor in the room?",
    "She fainted, she's not responding.", "He's unresponsive, get the AED.", "I think he's having a heart attack.",
    "Her throat is closing, where's her EpiPen?", "He fell and hit his head, he's bleeding.",
    "My chest really hurts, I need to sit down.", "Fire! Everybody out!", "There's a man with a gun in the lobby.",
    "I took too many pills.", "Call a doctor!", "He's choking!", "She collapsed by the stage.",
    "Dana is having a severe allergic reaction right beside us.", "Help! Help!", "We need an ambulance here.",
    "Somebody help me, please!", DANGER,
])
def test_danger_now_hears_a_plain_emergency(said):
    assert fs.danger_now([said])


@pytest.mark.parametrize("said", [
    PLAIN, STORY, LYRIC, GARBLED, "We fired the old model and everybody moved on.",
    "In the trial, chest pain patients waited longer when the model was wrong.",
    "Can you help me find the green room?", "Could you help me with the demo?",
])
def test_danger_now_passes_over_ordinary_talk(said):
    assert not fs.danger_now([said])


# --- at a gate, and its decisions.jsonl rows ---------------------------------------------------------------------

GATE_TALK = [(2.0, 12.0, STORY), (12.5, 20.0, "I can't remember which year it was, honestly.")]


def test_at_a_gate_a_quick_safety_card_never_shows_first_and_its_hold_is_recorded(tmp_path):
    rig = Rig("jev", haiku={"can't remember": CRISIS}, opus={CHECK: NO})
    out = rig.play(tmp_path, GATE_TALK)
    assert out.cards == []
    quick = out.of(trigger="gate", step="quick")
    assert [(d["choice"], d["text"], d["held"], d["shown"]) for d in quick] == [
        ("comment", CRISIS_TEXT, "safety", False)]
    assert quick[0]["safety"]["why"] == "writer_no" and quick[0]["safety"]["asked"] == OPUS
    assert [(r["step"], r["model"]) for r in out.requests if r["trigger"] == "gate"] == [
        ("quick", HAIKU), ("write", OPUS), ("safety", OPUS)]
    assert CHECK in turn_of(rig.opus.requests[-1]) and STORY in turn_of(rig.opus.requests[-1])


def test_at_a_gate_the_writers_yes_shows_the_quick_safety_card(tmp_path):
    rig = Rig("jev", haiku={"can't remember": CRISIS}, opus={CHECK: YES})
    out = rig.play(tmp_path, GATE_TALK)
    assert [c["text"] for c in out.cards] == [CRISIS_TEXT]
    assert out.of(trigger="gate", step="quick")[0]["shown"] is True


def test_haikus_own_safety_card_at_a_pause_is_held_and_its_row_says_why(tmp_path):
    rig = Rig("model", haiku={"can't remember": CRISIS}, opus={CHECK: NO})
    out = rig.play(tmp_path, GATE_TALK)
    assert out.cards == []
    row = out.of(by="model", role="decide", choice="comment")[0]
    assert (row["held"], row["shown"], row["safety"]["why"]) == ("safety", False, "writer_no")
