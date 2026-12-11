"""Day-one fix (d1): typed lines that do what he asked. A line that asks for a long answer gets one, whole; the close
forms of the feedback and mark keys ("log that as feedback", "save this") count when typed; and the agent's request
says what the app can do, so its answer neither denies a feature nor invents one (the Captain, Sat Dec 5). Every line
here is made up."""
import json

import pytest
from test_w5_listener import Script
from test_w8_answers import engine, text_of, typed, why

from familiar import canon as fcanon
from familiar import help as fhelp
from familiar import listener as fl
from familiar import protocol

WORDS = ("The tide tables were drawn by hand until the survey office bought its first machine, and the keepers kept "
         "copies in the lamp room so the ferry crews could check them before a crossing. ")
LONG_TEXT = (WORDS * 4).strip()                           # 136 words: over the card's 40, under the long answer's 300
ASKED_LONG = "Tell me about the tide tables, as long as you want."


# --- the close forms of the keys ------------------------------------------------------------------------------------

@pytest.mark.parametrize("line, kind", [
    ("log this as feedback", "item"),
    ("Log it as feedback.", "item"),
    ("That's feedback.", "item"),
    ("thats feedback", "item"),
    ("Okay, thanks. Log that as feedback.", "item"),
    ("Log that as feedback, thanks.", "item"),
    ("save this conversation", "mark"),
    ("Save that.", "mark"),
    ("Mark this.", "mark"),
    ("Hey Familiar, keep this one.", "mark"),
    ("Oh, keep this for later", "mark"),
])
def test_a_close_form_alone_is_the_key_alone(line, kind):
    got = fhelp.read(line, typed=True)
    key = got.item if kind == "item" else got.mark
    assert got.mine and not got.bid and key is not None
    assert (got.mark is None) == (kind == "item") and got.ask is None
    if kind == "item":
        assert key.words == "" and key.back                   # bare: the line before


@pytest.mark.parametrize("line, kind, words", [
    ("Oh, log that as feedback! The lamp map needs bigger labels", "item", "The lamp map needs bigger labels"),
    ("Lovely panel! Save this chat as a note", "mark", ""),
    ("This is feedback, the cards are too small.", "item", "the cards are too small."),
    ("The photo never loaded. Log that as feedback.", "item", "The photo never loaded."),
    ("Please save that thought: ask Wren Ito about the tide tables.", "mark", "ask Wren Ito about the tide tables."),
    ("Log this as feedback: show connection status.", "item", "show connection status."),
    ("Log that as feedback - can the map zoom?", "item", "can the map zoom?"),
    ("The map is tiny. Log that as feedback: tell me the zoom level.", "item", "tell me the zoom level."),
    ("What was that paper? Save this for me.", "mark", None),
    ("Save this. Translate the last sentence into English.", "mark", None),
    ("Save this. Draft a reply to Dana Reyes.", "mark", None),
    ("Translate that. Keep this.", "mark", None),
    ("Mark this. Shorter, in French.", "mark", None),
    ("Keep this, but shorter", "mark", None),
    ("Save this, what did Dana Reyes mean?", "mark", None),
    ("That's feedback. Fix the spacing.", "item", "Fix the spacing."),
])
def test_more_than_the_key_keeps_it_and_goes_to_the_agent(line, kind, words):
    got = fhelp.read(line, typed=True)
    key = got.item if kind == "item" else got.mark
    assert got.mine and got.bid and key is not None and (words is None or key.words == words)
    assert (got.mark is None) == (kind == "item") and got.ask is None


@pytest.mark.parametrize("line", [
    "Keep this short.",                                   # a bid about the answer, never a mark
    "Save this for the end of the talk",
    "Can you save this?",                                 # asks the agent: it answers with the key to type
    "I want to keep this in mind",
    "That is feedback for the speaker.",
    "This is feedback?",
    "That's feedback, right?",                            # the key itself asked about: nothing is filed
    "Save this?",
    "Log that as feedback, or not?",
    "The photo never loaded. Keep this one, yeah?",
    "Keep that in mind when Dana Reyes speaks.",
    "We should save this conversation for the panel.",    # not where a sentence opens
    "Save thistle seeds for spring.",
])
def test_typed_lines_like_them_are_the_agents(line):
    assert not fhelp.read(line, typed=True).mine


@pytest.mark.parametrize("line", ["Save this convo.", "Oh log that as feedback!", "Keep this one.", "That's feedback."])
def test_said_they_are_the_rooms(line):
    assert not fhelp.read(line).mine                      # typed only: the room says these too


def test_the_old_keys_are_as_they_were():
    assert fhelp.read("Feedback item: the cards are small", typed=True).item.words == "the cards are small"
    assert fhelp.read("feedback: the cards are small", typed=True).item.words == "the cards are small"
    assert fhelp.read("Mark that: ask Wren about tides.", typed=True).mark.words == "ask Wren about tides."
    assert fhelp.read("Mark that was a great talk.", typed=True).mark is None
    assert not fhelp.read("Feedback item: the cards are small. Save this.", typed=True).bid   # an older key: the app's


@pytest.mark.parametrize("line, kind", [
    ("Save this. What did Dana Reyes mean by the second point?", "mark"),
    ("Save this convo, and tell me what you make of it", "mark"),
    ("log that as feedback, and tell me how you would fix it", "item"),
    ("That's feedback. Can you explain why the cap is 30 words", "item"),
    ("Keep this one. GregorOvich, summarize it for me.", "mark"),
])
def test_a_question_or_a_bid_after_it_goes_to_the_agent_too(line, kind):
    got = fhelp.read(line, typed=True)
    key = got.item if kind == "item" else got.mark
    assert key is not None and got.bid and got.mine
    if kind == "mark":
        assert key.words == ""                            # the bid is the agent's, never the mark's words


# --- one session's desk --------------------------------------------------------------------------------------------

def typed_on(desk: fhelp.Desk, text: str, t: float, line_id: str) -> tuple[list, bool]:
    return desk.typed(text, line_id, "2026-12-05T10:00:00.000-08:00", t, t)[:2]


def test_log_that_as_feedback_takes_his_words_after_it_else_his_line_before():
    desk = fhelp.Desk()
    out, mine = typed_on(desk, "Oh, log that as feedback! The lamp map needs bigger labels", 0.0, "e1")
    note, = out
    assert not mine and note.words == "The lamp map needs bigger labels" and note.typed
    assert [x["id"] for x in note.lines] == ["e1"]
    desk = fhelp.Desk()                                   # text after the colon is the item, never the line before
    assert typed_on(desk, "Who is speaking next?", 0.0, "e1") == ([], False)
    out, mine = typed_on(desk, "Log this as feedback: show connection status.", 5.0, "e2")
    note, = out
    assert not mine and note.words == "show connection status." and [x["id"] for x in note.lines] == ["e2"]
    desk = fhelp.Desk()
    assert typed_on(desk, "Why do answers stop at thirty words?", 0.0, "e1") == ([], False)   # to the agent
    out, mine = typed_on(desk, "log that as feedback", 20.0, "e2")
    note, = out
    assert mine and note.words == "Why do answers stop at thirty words?"
    assert [x["id"] for x in note.lines] == ["e1", "e2"]
    desk = fhelp.Desk()                                   # nothing before it: it waits for the next line typed
    assert typed_on(desk, "That's feedback.", 0.0, "e1") == ([], True)
    note, = typed_on(desk, "the photo of Wren Ito never loaded", 5.0, "e2")[0]
    assert note.words == "the photo of Wren Ito never loaded"


def test_save_this_marks_the_moment():
    desk = fhelp.Desk()
    desk.heard("The keeper lit the lamp at dusk.", "t1", "2026-12-05T10:00:00.000-08:00", 1.0, 1.0)
    out, mine = typed_on(desk, "Save this convo as a note", 30.0, "e1")
    mark, = out
    assert mine and isinstance(mark, fhelp.Mark) and mark.words == "" and mark.typed
    assert [x["id"] for x in mark.before] == ["t1"] and mark.line["id"] == "e1"


def test_a_bid_after_the_key_keeps_the_key_and_goes_to_the_agent():
    desk = fhelp.Desk()
    out, mine = typed_on(desk, "Save this. What did Dana Reyes mean by the second point?", 0.0, "e1")
    mark, = out
    assert not mine and isinstance(mark, fhelp.Mark) and mark.words == ""
    note, = typed_on(desk, "log that as feedback", 10.0, "e2")[0]   # the line was the agent's: a later key takes it
    assert note.words == "Save this. What did Dana Reyes mean by the second point?"
    desk = fhelp.Desk()                                   # nothing before it: the words after, and never a wait
    out, mine = typed_on(desk, "log that as feedback, and tell me how you would fix it", 0.0, "e1")
    note, = out
    assert not mine and note.words == "tell me how you would fix it" and desk.waits == []


# --- a long answer, asked for ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("line, long", [
    ("Take as long as you want with this one", True),
    ("Explain the tide tables in detail", True),
    ("Go long on this one", True),
    ("Give me the full answer", True),
    ("Tell me more about the lamp room?", True),
    ("More?", True),
    ("more", True),
    ("Elaborate on the ferry crews", True),
    ("Don't hold back.", True),
    ("Who built the lamp room?", False),
    ("More coffee or tea?", False),
    ("Is the long room open?", False),
])
def test_a_line_that_asks_for_a_long_answer(line, long):
    assert fcanon.wants_long([line]) is long


def test_the_turn_asks_for_the_long_answer_and_says_what_the_app_does():
    turn = fcanon.user_turn([(1.0, "a line")], [ASKED_LONG], "[now 00:10]")
    assert turn.endswith(fcanon.LONG_NOTE) and fcanon.TYPED_NOTE not in turn and fcanon.APP_NOTE in turn
    assert f"up to about {fcanon.LONG_ANSWER_WORDS} words" in fcanon.LONG_NOTE
    turn = fcanon.user_turn([(1.0, "a line")], ["Who built the lamp room?"], "[now 00:10]")
    assert turn.endswith(fcanon.TYPED_NOTE) and fcanon.APP_NOTE in turn and fcanon.LONG_NOTE not in turn
    turn = fcanon.user_turn([(1.0, "a line")], [], "[now 00:10]")
    assert fcanon.APP_NOTE not in turn and fcanon.LONG_NOTE not in turn   # the room's turns: as before
    assert "250 words or fewer" in fcanon.ask_again("too_long")


def test_what_the_app_does_is_short_and_every_key_it_names_is_read_as_that_key():
    note = fcanon.APP_NOTE
    assert len(note.split()) <= 125
    for words in ("feedback item", "log that as feedback", "mark that", "save this", "keep this", "app question",
                  "my day", "LIKE", "MORE", "NOTE", "off the record", "START", "END", "The Menu", "FEEDBACK",
                  "HIGHLIGHT", "cannot save or log"):
        assert words in note
    for line, kind in (("feedback item: the cards are small", "item"), ("log that as feedback", "item"),
                       ("mark that", "mark"), ("save this", "mark"), ("keep this", "mark"),
                       ("app question: how do I end?", "ask"), ("my day: skip the 3 PM", "day")):
        assert getattr(fhelp.read(line, typed=True), kind) is not None, line


def test_a_long_answer_shows_whole_when_he_asked_for_one():
    decide = Script("claude-haiku-5-5", [json.dumps({"kind": "answer", "text": LONG_TEXT})])
    e = engine(decide)
    reply = typed(e, text=ASKED_LONG)
    assert reply.card == {"kind": "answer", "text": LONG_TEXT, "long": True} and reply.unshown == ()
    assert [r["step"] for r in reply.rows] == ["decide"] and len(decide.requests) == 1
    assert text_of(decide.requests[0]["messages"][-1]).endswith(fcanon.LONG_NOTE)
    assert protocol.card_valid(reply.card)               # the server shows it
    assert not protocol.card_valid({**reply.card, "long": False})
    assert not protocol.card_valid({"kind": "comment", "text": LONG_TEXT, "long": True})   # only an answer


def test_a_long_answer_over_its_limit_is_asked_for_once_more_then_cut():
    over = json.dumps({"kind": "answer", "text": (WORDS * 14).strip()})          # 476 words
    decide = Script("claude-haiku-5-5", [over, json.dumps({"kind": "answer", "text": LONG_TEXT})])
    reply = typed(engine(decide), text=ASKED_LONG)
    assert reply.card["text"] == LONG_TEXT and why(reply) == [("decide", "too_long")]
    assert "250 words or fewer" in text_of(decide.requests[1]["messages"][-1])
    reply = typed(engine(Script("claude-haiku-5-5", [over, over])), text=ASKED_LONG)
    words = len(reply.card["text"].split())
    assert protocol.LONG_MAX_WORDS - 34 <= words < protocol.LONG_MAX_WORDS       # whole sentences of 34 words
    assert reply.card["text"].endswith("crossing.") and protocol.card_valid(reply.card)


def test_the_composer_writes_it_long_and_its_paragraphs_are_kept():
    text = "The tables were drawn by hand.\n\nThen the survey office bought a machine.\n  And the keepers kept copies."
    compose = Script("claude-opus-5-5", [json.dumps({"kind": "answer", "text": text})])
    decide = Script("claude-haiku-5-5", ['{"kind": "answer", "text": "decided"}'])
    reply = typed(engine(decide, compose, answer_by="compose"), text="More?")
    assert reply.card["text"] == ("The tables were drawn by hand.\n\nThen the survey office bought a machine.\nAnd the "
                                  "keepers kept copies.")
    assert reply.card["long"] is True and text_of(compose.requests[0]["messages"][-1]).endswith(fcanon.LONG_NOTE)


def test_a_long_line_to_say_or_question_is_read_as_an_answer():
    for kind in ("say", "question"):
        decide = Script("claude-haiku-5-5", [json.dumps({"kind": kind, "text": LONG_TEXT})])
        reply = typed(engine(decide), text=ASKED_LONG)
        assert reply.proposal is None and reply.card["kind"] == "answer" and reply.card["text"] == LONG_TEXT
    decide = Script("claude-haiku-5-5", ['{"kind": "question", "text": "Ask who drew them?"}'])
    assert typed(engine(decide), text=ASKED_LONG).card["kind"] == "question"   # a short one stays as it came


def test_read_answer_and_shorten_take_a_limit():
    raw = json.dumps({"kind": "answer", "text": LONG_TEXT})
    assert fl.read_answer(raw) == (("answer", LONG_TEXT), "too_long")
    assert fl.read_answer(raw, protocol.LONG_MAX_WORDS) == (("answer", LONG_TEXT), None)
    assert fl.shorten(LONG_TEXT, protocol.LONG_MAX_WORDS) == LONG_TEXT
    assert len(fl.shorten(LONG_TEXT).split()) < fl.MAX_WORDS
