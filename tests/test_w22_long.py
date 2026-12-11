"""Day 2 (w22 D1): card length goes by lane. An answer to what he types or asks runs as long as the question needs, up
to 300 words in the card itself; the deeper look and the gate's writer may run to 120; the quick model's room cards
stay under 40. Every line here is made up."""
import json

import pytest
from test_w5_listener import Script
from test_w8_answers import engine, heard, text_of, typed, why
from test_w13_gate import Rig
from test_w16_wake import ASK, Slow, asked
from test_w16_wake import engine as wake_engine
from test_w18_deep import deep_engine, hear, looked

from familiar import canon as fcanon
from familiar import deep as fdeep
from familiar import listener as fl
from familiar import protocol

HAIKU, OPUS = "claude-haiku-5-5", "claude-opus-5-5"


def prose(words: int) -> str:
    """Made-up sentences of ten words each, `words` words in all."""
    sentence = "The keeper trimmed the lamp wick before the ferry came in."
    assert len(sentence.split()) == 11
    out = " ".join([sentence] * (words // 11 + 1)).split()[:words]
    return " ".join(out).rstrip(".") + "."


def answer(text: str, kind: str = "answer") -> str:
    return json.dumps({"kind": kind, "text": text})


def n(text: str) -> int:
    return len(text.split())


# --- the lanes -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("mark, limit", [({"long": True}, protocol.LONG_MAX_WORDS),
                                         ({"deep": True}, protocol.ROOM_LONG_WORDS),
                                         ({"room_long": True}, protocol.ROOM_LONG_WORDS),
                                         ({}, protocol.CARD_MAX_WORDS)])
def test_a_card_is_under_its_lanes_limit(mark, limit):
    card = {"kind": "answer", **mark}
    assert protocol.card_valid({**card, "text": prose(limit - 1)})
    assert not protocol.card_valid({**card, "text": prose(limit)})


def test_the_limits():
    assert (protocol.CARD_MAX_WORDS, protocol.ROOM_LONG_WORDS, protocol.LONG_MAX_WORDS) == (40, 120, 300)
    assert fdeep.MAX_WORDS == protocol.ROOM_LONG_WORDS and fl.MAX_WORDS == protocol.CARD_MAX_WORDS


# --- typed lines ----------------------------------------------------------------------------------------------------

def test_a_typed_line_with_a_220_word_answer_is_shown_whole_in_one_card():
    decide = Script(HAIKU, [answer(prose(220))])
    reply = typed(engine(decide), text="Why were the tide tables kept in the lamp room?")   # asks no length
    assert reply.card == {"kind": "answer", "text": prose(220), "long": True} and reply.unshown == ()
    assert len(decide.requests) == 1 and protocol.card_valid(reply.card)
    assert text_of(decide.requests[0]["messages"][-1]).endswith(fcanon.TYPED_NOTE)


@pytest.mark.parametrize("kind", ["comment", "question", "say"])
def test_a_long_typed_reply_of_any_kind_is_read_as_an_answer(kind):
    reply = typed(engine(Script(HAIKU, [answer(prose(60), kind)])), text="What do you make of the ferry log?")
    assert reply.proposal is None and reply.card == {"kind": "answer", "text": prose(60), "long": True}


def test_a_short_typed_answer_is_as_it_was():
    raw = answer("Drawn by hand.\nThen by machine.", "comment")
    reply = typed(engine(Script(HAIKU, [raw])), text="Who drew the tide tables?")
    assert reply.card == {"kind": "answer", "text": "Drawn by hand. Then by machine."}


def test_a_long_answers_paragraphs_are_kept():
    text = f"{prose(30)}\n\n{prose(30)}"
    reply = typed(engine(Script(HAIKU, [answer(text)])), text="Who drew the tide tables?")
    assert reply.card["text"] == text


def test_a_typed_answer_past_300_words_is_asked_again_then_cut():
    over = answer(prose(340))
    decide = Script(HAIKU, [over, over])
    reply = typed(engine(decide), text="Tell me about the lamp room.")
    assert why(reply) == [("decide", "too_long"), ("again", "too_long")]
    assert "250 words or fewer" in text_of(decide.requests[1]["messages"][-1])
    assert n(reply.card["text"]) < protocol.LONG_MAX_WORDS and protocol.card_valid(reply.card)


def test_the_notes_say_how_long():
    assert f"up to {fcanon.LONG_ANSWER_WORDS} words" in fcanon.TYPED_NOTE and "first sentence" in fcanon.TYPED_NOTE
    assert f"{fcanon.ANSWER_WORDS} words or fewer when that does it" in fcanon.TYPED_NOTE
    frame = fcanon.listening_frame("personal")
    assert '"text": "under 40 words"}' in frame and 'A "text" runs longer only where a note in a turn says so.' in frame


def test_more_is_cut_at_300_words():
    assert fl.read_more(prose(200)) == (prose(200), None)
    text, reason = fl.read_more(prose(400))
    assert reason is None and n(text) < protocol.LONG_MAX_WORDS and text.endswith(".")


# --- the quick model's room cards ----------------------------------------------------------------------------------

def test_a_60_word_card_of_the_quick_model_is_still_too_long():
    reply = heard(engine(Script(HAIKU, [answer(prose(60), "comment")])), 0.0)
    assert reply.card is None and why(reply) == [("decide", "too_long")]
    assert fl.read_reply(answer(prose(60), "comment")) == (None, "too_long")
    assert fl.read_reply(answer(prose(60), "comment"), protocol.ROOM_LONG_WORDS)[1] is None
    assert fl.read_reply(answer(prose(60), "say"), protocol.ROOM_LONG_WORDS) == (None, "too_long")   # a line is short


# --- a direct question (wake words) ----------------------------------------------------------------------------------

def test_a_direct_question_may_be_answered_at_length():
    decide, compose = Script(HAIKU, [answer(prose(80))]), Slow(OPUS, [answer(prose(150), "question")], 0.3)
    _, quick, full = asked(wake_engine(decide, compose), ASK)
    assert quick.card == {"kind": "answer", "text": prose(80), "agent": "gregorovich", "long": True}
    assert full.card == {"kind": "answer", "text": prose(150), "agent": "gregorovich", "long": True}
    assert protocol.card_valid(quick.card) and protocol.card_valid(full.card)
    frame, question = compose.requests[0]["messages"][0]["content"]
    assert "up to 250 words" in frame["text"] and "under 40 words" not in question["text"].split('"say"')[0]


# --- the deeper look ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("words, whole", [(110, True), (150, False)])
def test_a_deeper_card_may_run_to_120_words(words, whole):
    text = prose(words)
    e, look = deep_engine(look=Script(OPUS, [json.dumps({"facet": "point", "text": text})]))
    hear(e)
    _, reply = looked(e, 30.0)
    assert (reply.card["text"] == text) is whole and protocol.card_valid(reply.card)
    assert n(reply.card["text"]) < protocol.ROOM_LONG_WORDS and reply.card["deep"] is True
    stable = look.requests[0]["messages"][0]["content"][0]["text"]
    assert "Put the point in the first sentence" in stable and "may run to 110." in stable


# --- the gate's writer ------------------------------------------------------------------------------------------------

def test_the_writers_card_may_run_to_120_words_and_the_quick_one_not(tmp_path):
    rig = Rig("jev", haiku={"can't remember": answer(prose(60), "fact")},
              opus={"can't remember": answer(prose(100), "fact")})
    out = rig.play(tmp_path)
    assert out.cards[0]["text"] == prose(100)
    quick = next(d for d in out.of(trigger="gate") if d["step"] == "quick")
    assert quick["shown"] is False                       # 60 words: the quick lane's too long
    writers, quicks = rig.opus.turns()[0], rig.haiku.turns()[0]
    assert writers == f"{quicks}\n\n{fcanon.WRITER_NOTE}"
    assert "may run to 110 words" in fcanon.WRITER_NOTE


@pytest.mark.parametrize("words", [30, 80])
def test_the_writers_card_after_a_search_is_read_in_its_own_lane(words):
    card = answer(prose(words), "fact")
    content = [{"type": "text", "text": "Let me check."},
               {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "lamp"}},
               {"type": "web_search_tool_result", "tool_use_id": "s1", "content": []},
               {"type": "text", "text": card}]
    reply = fl.Answer(True, text="Let me check." + card, content=content, stop="end_turn")
    assert fl.reply_text(reply, limit=protocol.ROOM_LONG_WORDS) == card
    assert (fl.reply_text(reply) == card) is (words < protocol.CARD_MAX_WORDS)   # the room's lane, as before


def test_a_long_safety_card_of_the_writers_keeps_its_length_through_the_screen(tmp_path):
    text = f"{prose(88)} If the smoke gets thicker, call 911 now."
    rig = Rig("jev", opus={"can't remember": answer(text, "fact")})
    card = rig.play(tmp_path).cards[0]
    assert card["text"] == text and protocol.card_valid(card)   # a deeper model wrote it: shown whole


def test_a_later_request_replays_the_turn_the_writer_answered(tmp_path):
    rig = Rig("jev", opus={"can't remember": answer(prose(100), "fact")})
    rig.play(tmp_path)
    assert len(rig.opus.requests) > 1
    first, later = rig.opus.requests[0]["messages"], rig.opus.requests[-1]["messages"]
    assert text_of(later[0]) == text_of(first[0]) and text_of(first[0]).endswith(fcanon.WRITER_NOTE)
    assert sum(fcanon.WRITER_NOTE in text_of(m) for m in later if m["role"] == "user") >= 2
