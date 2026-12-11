"""(w14) An AI agent attending is carded only when its name is spoken to or said to be an agent (PROTOCOL.md, Agents).

Speech arrives as scripted lines against a synthetic people file with agents whose names are everyday words. The script
ends with a line that names no one: once it is heard, every card the earlier lines bring has been sent.
"""
import pytest
from harness import Room, turns

CLOSING = "That is all for now."


def said(*texts: str) -> list[dict]:
    """The lines of a script, two seconds each, then the closing line."""
    return turns(*((2.0 * i + 0.2, 2.0 * i + 1.8, text) for i, text in enumerate([*texts, CLOSING])))


def agent(name: str, **extra) -> dict:
    return {"slug": "agent-" + "-".join(name.casefold().split()), "name": name, "kind": "agent", **extra}


PEOPLE = [{"slug": "odile-marchetti", "name": "Odile Marchetti", "one_line": "Restores old orchards."},
          agent("Claude Code", one_line="Writes code in a terminal."), agent("Bracken"), agent("Herald"),
          agent("Trellis")]

TALK = said(
    "I used Claude Code to build the agent.",          # AI talk with an agent's name in it: no card
    "So what's your take on AI?",
    "It's bracken all the way down.",                  # the line before says AI: no card
    "The herald was an AI.",                           # right after `the`: no card
    "Slate, pens and a trellis.",
    "Hey Claude Code, what are you working on?",       # addressed: its card, the session's one
    "Hi Claude Code, are you still there?",            # greeted again: no second card
    "Claude Code, can you hear me?",                   # the name and a comma: talk about it, no card
    "Odile Marchetti is here.")                        # everyone else as before


@pytest.mark.room(listener="off", stt=TALK, people=PEOPLE)
async def test_ordinary_ai_talk_cards_no_agent_and_a_greeting_cards_it_once(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await phone.hear(TALK[-1]["end"] + 1.0)
        await phone.heard(CLOSING)
        await phone.stop()
        cards = phone.all("card", kind="person")
    assert [(c["person"]["slug"], c["heard"]) for c in cards] == [
        ("agent-claude-code", "mentioned"), ("odile-marchetti", "mentioned")]
    assert cards[0]["text"] == "Claude Code. An AI agent attending. Writes code in a terminal."
    assert cards[0]["person"]["kind"] == "agent" and "kind" not in cards[1]["person"]
    assert [r["person"]["slug"] for r in room.rows("cards")] == ["agent-claude-code", "odile-marchetti"]
    assert room.model.requests == []
