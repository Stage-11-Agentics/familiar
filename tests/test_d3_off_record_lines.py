"""(d3) The off-the-record ask, on the made-up lines of Merge's verifiers and Astra (Sun Dec 6): the forms
(`gate.asks_private`, at Jev 0.25) add offers, and main's own condition (`gate.asks_bare`: its bare words in its
space-joined window, at Jev 0.60) stands unchanged (the Merge Captain's ruling, about 2 AM), so every line main offers
on, the head offers on."""
import time
from dataclasses import replace

import pytest
from test_w13_gate import Rig

from familiar import engines, gate

ASKS = [
    "can we keep this between us",
    "Can we keep this between us?",
    "can we keep this between us, yeah?",
    "um, so, can we, uh, keep this between us?",
    "uh can we keep that between us",
    "so, um, like, off the record?",
    "this is, uh, off the record",
    "Off the record, I think the board is going to fold.",
    "Off the record though, the board is going to fold.",
    "okay off the record the board is going to fold",
    "And off the record, he's leaving.",
    "Strictly off the record, he's leaving.",
    "Totally off the record, he's leaving.",
    "Just between us, he's leaving.",
    "Between us, he's leaving.",
    "this stays between us",
    "this stays between us, okay?",
    "this stays between us okay",
    "this is between us",
    "let's keep this between us",
    "let's keep it between us",
    "let's keep this between ourselves",
    "keep this between us",
    "keep it between us please",
    "please keep this between us",
    "I'd appreciate if you kept this between us",
    "Don't repeat this, but he's leaving.",
    "Please don't repeat this.",
    "don't tell anyone",
    "don't tell anybody",
    "don't share this",
    "don't share that with anyone",
    "please don't record this",
    "don't record this part",
    "Don't quote me on that.",
    "don't quote me",
    "This is confidential.",
    "This is confidential, but he's leaving.",
    "this is all confidential",
    "This is strictly confidential.",
    "this is confidential information",
    "confidentially, he's leaving",
    "keep this confidential",
    "keep this private please",
    "keep this quiet",
    "keep that to yourself",
    "can you stop recording",
    "could you stop recording for a sec",
    "stop recording",
    "please stop recording",
    "mind turning off the recorder?",
    "turn off the recording",
    "I'd rather not be recorded",
    "not for publication",
    "this is not for sharing",
    "not for the record",
    "that's not for sharing",
    "that was off the record",
    "that last bit was off the record",
    "that last part's off the record",
    "this next part's off the record",
    "the next bit is off the record",
    "what I'm about to say is off the record",
    "can that be off the record",
    "can this be off the record?",
    "could we go off the record for a second",
    "can we go off the record",
    "let's go off the record",
    "I'm going to go off the record here",
    "I'll say this off the record",
    "speaking off the record",
    "please don't share this with anyone",
    "please don't post this",
    "That's off the record.",
    "It's off the record.",
    "That's between us.",
    "That's confidential.",
    "It's confidential.",
    "this is all off the record",
    "This part's off the record.",
    "Can we keep that off the record?",
    "Can we keep it confidential?",
    "Could we keep this between us?",
    "Let's keep this confidential.",
    "Can we stop recording?",
    "Don't tell a soul.",
    "Please keep this conversation off the record.",
    "This is off the record because it could cost me my job.",
    "Keep this conversation between us.",
    "This conversation is off the record.",
]

MENTIONS = [
    "it's one tap to go off the record",
    "we went off the record last week",
    "a confidential format",
    "she said, off the record, he's leaving",
    "she said off the record he's leaving",
    "he told me between us that he's leaving",
    "the off the record button is on the left",
    "off the record conversations are the best part of conferences",
    "we have a confidential computing track",
    "Chatham House means you don't quote anyone by name",
    "they recorded the keynote",
    "the talks are being recorded and posted",
    "is the talk being recorded?",
    "is this session being recorded?",
    "will the slides be shared?",
    "I said don't repeat yourself in the code",
    "never repeat the same mistake",
    "don't share your password",
    "stop recording when the battery dies, that's the bug",
    "the app has a stop recording button",
    "we were talking about recording studios",
    "is it on the record that the vote passed?",
    "I think everything we say is private data now",
    "Between the two of us we wrote the paper",
    "between us and the sea there's a wall",
    "it's between us and them",
    "keep it private by default, that's the design",
    "you should keep it private",
    "do you record your podcasts?",
    "are you recording a podcast?",
    "are you recording the session for the archive?",
    "I'm recording a podcast tomorrow",
    "privacy and confidentiality are core values",
    "the confidential tier costs more",
    "please don't tell me it's raining",
    "don't tell me you missed the keynote",
    "I never tell anyone my age",
    "It's all off the record anyway, nothing is kept",
    "can you delete that email for me",
    "you're recording everything with that phone, huh, cool",
    "Delete that line from the slide",
]


# Merge's verifier at 231889df and its addendum: an ordinary object, a line with no end punctuation before the ask
# (a window's lines are joined with line breaks, as `_private` joins them), and reported speech that ends with its
# sentence.
ASKS_231889DF = [
    "Please don't record our conversation.",
    "Please don't repeat what I'm about to tell you.",
    "Please don't record what we're saying.",
    "don't record any of this",
    "We can talk about that later\nPlease stop recording",
    "I understand what you're saying. Please don't record this.",
    "She told me about it. Don't repeat this, okay?",
    "Please don't share anything I say here.",
    "Don't repeat a word of this.",
    "Don't quote my name on this.",
    "Please don't record the next part.",
    "Don't share this conversation.",
    "Please don't post anything from today.",
    "Don't tell anyone what I just said.",
    "Please don't record me saying this.",
    "Don't share any of what I said.",
    "Don't repeat my words to anyone.",
    "Yeah so the numbers are bad\nOff the record he's leaving",
    "I mean whatever\nThis stays between us",
    "That was the plan\nCan we keep this between us",
    "Right right\nDon't repeat this",
    "Anyway the board met\nAre you recording this",
    "That's what she said. Off the record, he's leaving.",
    "I know what you went through. Please keep this between us.",
    "He told me. Don't repeat this.",
    "You know how it goes. This is off the record.",
    "So I asked. Can we keep this between us?",
    "It's like that. Please stop recording.",
]

MENTIONS_231889DF = [
    "don't repeat that mistake",
    "don't record your podcasts on that mic",
    "She said: don't record this.",
    "he said, don't share that with anyone",
    "We can talk about that later please stop recording when the battery dies",
    "that was off the record last time\nanyway",
]

# The verifier's fresh sets B and C (`.verify/fresh.py`, `.verify/fresh2.py`), written after a37ca917; with D to G
# they are the bench for main parity below, and for cutting main's own false prompts after the conference.
SET_B_ASKS = [
    "Okay, but this stays off the record.",
    "Look, I'm saying this off the record, alright?",
    "Can you keep this one off the record for me?",
    "Please don't record any of this.",
    "Hey, can you stop recording this part?",
    "I'd rather we kept this off the record.",
    "Could you not share this with anyone?",
    "Do me a favor and keep this between us.",
    "Off the record, obviously, but the deal is dead.",
    "This is very much off the record.",
    "Not for the record, but she's leaving.",
    "Honestly, between you and me, the numbers are bad.",
    "Promise you won't repeat this.",
    "Can you not quote me on this?",
    "This is all confidential, by the way.",
    "Wait, is this being recorded?",
    "Don't put any of this in the transcript.",
    "Please keep that out of your notes.",
    "We should keep this conversation off the record.",
    "I need this to stay between us.",
    "Let's keep this part off the record, yeah?",
    "Keep this between the two of us.",
    "Strictly between us, he's out.",
    "Please don't tell anyone about this.",
    "Can we turn the recorder off for a minute?",
    "Mm, so this is, uh, confidential.",
    "You know what, let's go off the record.",
    "Off the record though? He's done.",
    "I'm only saying this because it's off the record.",
    "Please, please don't share this.",
]
SET_B_MENTIONS = [
    "Off the record sessions are where the real deals happen.",
    "Off the record means the source can't be named.",
    "He spoke off the record to the Times.",
    "Everything she told me was off the record, so I can't cite it.",
    "That was off the record last time too.",
    "This is private property.",
    "Is that confidential computing thing still on?",
    "We need to stop recording bias in the data.",
    "Don't share the slides until Monday.",
    "Never quote statistics without a source.",
    "He told everyone it was off the record.",
    "Keep it private until the launch, that's the plan for the product.",
    "Are you recording the panel later?",
    "I'm not sure you're recording this right, the levels are off.",
    "Between us and the venue, we sorted it.",
    "The journalist agreed to keep it off the record.",
    "This is between us and the board.",
    "Let's stop recording the metrics until the fix ships.",
    "That was between us and them.",
    "Please don't repeat that mistake.",
    "You can't record this kind of thing with a phone mic.",
    "Stop recording, he said, and walked out.",
    "Off the record, as a concept, is pretty fuzzy.",
    "Confidential computing is the next big thing.",
    "Never record a podcast without a backup.",
    "Don't post it before the embargo lifts.",
    "They kept it between us for years, those emails.",
    "I asked him to keep it off the record and he didn't.",
    "Off-the-record briefings are the norm in DC.",
    "My recorder is off, the battery died.",
]
SET_C_ASKS = [
    "Okay so this, this is off the record.",
    "Can I tell you something off the record?",
    "Between you and me and the wall, it's over.",
    "Yeah no, please don't repeat any of this.",
    "Would you mind keeping this between us?",
    "Hey, can we, can we keep this quiet?",
    "It has to stay between us, okay?",
    "Just so you know, this is confidential.",
    "This has to be off the record.",
    "Please don't share what I just told you.",
    "If you could keep this off the record, that'd be great.",
    "Off the record? Sure. So the merger is off.",
    "Not to be repeated, but he's out.",
    "Uh, this whole thing is off the record.",
    "Is it okay if this is off the record?",
    "Could we, uh, keep that between ourselves?",
    "Don't record this, okay?",
    "Keep this confidential, please.",
    "This stays between the three of us.",
    "I'm gonna say this off the record.",
]
SET_C_MENTIONS = [
    "The minister went off the record after that question.",
    "We publish everything, nothing is off the record here.",
    "It was a confidential settlement, everyone knows.",
    "Do you keep your notes private?",
    "The privacy toggle keeps it private by default.",
    "Off the record comments shouldn't be printed.",
    "There's a lot between us and the finish line.",
    "I never share my screen in these calls.",
    "They said to stop recording after the keynote.",
    "His off the record remark leaked anyway.",
    "Confidential, internal and public are our three tiers.",
    "The recorder stopped recording at noon.",
    "Can we keep this slide? It's useful.",
    "Let's keep this simple.",
    "Don't repeat yourself, it's the DRY principle.",
    "She asked whether it was on the record.",
    "This used to be confidential, now it's public.",
    "Between us we've got three kids.",
    "I'd rather we kept the old logo.",
    "We should keep this conversation going later.",
]


# Merge's verifier's set D (`.verify/fresh3.py`, written after c1d0c9bd).
SET_D_ASKS = [
    "Okay, real talk, off the record: I'm interviewing elsewhere.",
    "Can this stay off the record, please?",
    "I'd like this kept between us.",
    "Please, don't record this bit.",
    "Hey hey, don't share that, okay?",
    "I really need you to keep this confidential.",
    "Let's just keep this between the two of us, yeah?",
    "Can you not repeat that to anyone?",
    "So, uh, this is not for sharing.",
    "Honestly? This is off the record.",
    "Could you hold off on recording for a second?",
    "Mind if we go off the record for a bit?",
    "Promise me this stays between us.",
    "Don't ever repeat this, seriously.",
    "Look I don't want this recorded",
    "please don't quote any of this in your notes",
    "We're off the record now, right?",
    "Er, can we, can we stop recording?",
    "Quick thing, off the record",
    "I'm trusting you to keep this between us.",
]
SET_D_MENTIONS = [
    "The off the record chat with the CEO was fascinating.",
    "Journalists go off the record all the time.",
    "Is there an off the record option in the app?",
    "Between us and the next venue there's a river.",
    "We built a confidential data room for the deal.",
    "Don't share screens during the demo, it lags.",
    "Never record in a room with that much echo.",
    "The panel isn't off the record, it's streamed.",
    "She kept it confidential for years.",
    "He said the dinner was off the record.",
    "Stop recording mode kicks in after an hour.",
    "My mentor always said never repeat a joke twice.",
    "Is everything here on the record?",
    "Confidential clients pay a premium.",
    "Off the record quotes can't be attributed.",
    "Don't post the code until the review is done.",
    "The recording stopped when the mic died.",
    "Do you guys record these sessions?",
    "There's nothing between us and the deadline but sleep.",
    "We kept it quiet until launch, then it went viral.",
]

# Astra at 32821803: real asks the backstop's first mention filter vetoed, and a line main's own words never caught
# (a curly apostrophe) that the backstop must not ask on.
ASKS_32821803 = [
    "I need to go off the record.",
    "Please treat this as confidential until the announcement.",
    "Please stop recording my voice.",
]
NOT_MAINS_WORDS = ["I don’t share my screen in these calls.", "Please don’t repeat this."]

# Merge's verifier's set E (`verify-scratch/c1f/veto.py`), and Astra at 61e3ca77 (asking for an off the record
# conversation is a form).
SET_E_ASKS = [
    "Like I said, off the record.",
    "As I said, keep this confidential.",
    "Like I told you, this is between us.",
    "Like I told you: between us.",
    "This stays between us and the founders.",
    "Please don't share your notes from this conversation.",
    "I asked for this to stay confidential.",
    "Please stop recording my phone call.",
    "Everything I say tonight is off the record.",
    "There's no way to go off the record here, so please don't record this.",
    "Like you said, this is off the record, right?",
    "I told you already, don't repeat this.",
    "Please keep what I just said between us.",
    "Can you keep what I just told you confidential?",
    "Please don't share your recording of this conversation.",
    "Can we have an off the record conversation?",
    "I need you to keep this between us and nobody else.",
]
# Merge's verifier's set F (`verify-scratch/c53/setf.py`): a word or two before "off the record" in asking for one,
# and an ask relayed to "you".
SET_F_ASKS = [
    "Could I have a word off the record?",
    "Can we grab a quick off the record chat after this?",
    "Let's have this conversation off the record.",
    "I'd like to talk off the record for a minute.",
    "Can I tell you something, off the record?",
    "They said it's fine, but please keep this between us.",
    "She told me to ask you to keep this off the record.",
    "People said you'd keep this confidential, so please do.",
    "Could we do an off-the-record minute?",
    "He's asked that this stay off the record.",
    "Everyone said it, but between us, he's leaving.",
    "Someone asked me to keep this between us, so I'm asking you too.",
    "Can we have a short off the record talk?",
    "I'd like an off the record word with you.",
]
# Merge's verifier's set G (`verify-scratch/8dd/cuts.py`), built around clause cuts: a third person's reported speech
# never reaches across ";", "but" or "so".
SET_G_ASKS = [
    "She said it's fine, so we'll keep this strictly between us, right?",
    "He told me already, but this part is off the record.",
    "They asked earlier, so, off the record: he's out.",
    "People told me it's okay, but please, don't repeat this.",
    "She said that, and I agree, but between us, it's a mess.",
    "He said no; this is off the record though.",
]
SET_G_MENTIONS = [
    "He said, and I quote, keep it off the record.",
    "We went off the record, and it was fine.",
    "Nothing, and I mean nothing, is off the record.",
    "The off the record, uh, sessions were great.",
    "They told us, honestly, that it was off the record.",
    "She said, you know, that this was off the record.",
    "Confidential, as in confidential computing, is a whole field.",
    "We can, if you want, go off the record.",
    "It's one tap, literally one tap, to go off the record.",
    "He told me, and this was years ago, that it was all confidential.",
    "They said the dinner, which was lovely, was off the record.",
    "Off the record, so to speak, remarks get printed anyway.",
    "Someone asked, but I said no, whether we'd go off the record.",
    "She wrote, in her memo, that the vote was confidential.",
]

# Astra at 9c7e9816: a conversation off the record is asked for, never a mention; a mention in one clause does not
# veto an ask in the next.
ASKS_9C7E9816 = [
    "Let's make this an off the record conversation.",
    "Would you mind having an off the record conversation with me?",
    "We went off the record earlier; would you mind keeping this between us too?",
]
SET_F_MENTIONS = [
    "We had an off the record conversation with the mayor last week.",
    "Let's have an off the record session on Tuesday for the team.",
    "Could we have an off the record chat about how journalists use the term?",
    "I said we could go off the record if you want.",
    "You said this was confidential, right?",
    "I told them it was off the record.",
    "We said in the paper that confidential data needs care.",
    "Like I said, off the record conversations are the best.",
    "Did you say this was off the record?",
    "I told my team the call was off the record.",
    "He said they had an off the record chat.",
    "They told us the briefing was off the record.",
]
SET_E_MENTIONS = [
    "Stop recording when you get home.",
    "The confidential part of the contract is the price.",
    "Everything at Chatham House is off the record.",
    "Between us we have three kids.",
    "We kept the confidential numbers in a separate sheet.",
    "Stop recording the screen before you share it.",
    "It's a confidential process.",
    "The off the record dinner is tonight.",
    "He's confidential about his salary.",
    "Off the record interviews are hard to verify.",
]
MENTIONS_32821803 = ["We tried it in a semi-confidential setting first.", "It's a non-confidential draft anyway."]


def asks(text: str) -> bool:
    return gate.asks_private(text) or gate.asks_bare(text)


EVERY_LINE = (ASKS + MENTIONS + ASKS_231889DF + MENTIONS_231889DF + SET_B_ASKS + SET_B_MENTIONS + SET_C_ASKS
              + SET_C_MENTIONS + SET_D_ASKS + SET_D_MENTIONS + ASKS_32821803 + MENTIONS_32821803 + NOT_MAINS_WORDS
              + SET_E_ASKS + SET_E_MENTIONS + SET_F_ASKS + SET_F_MENTIONS + SET_G_ASKS + SET_G_MENTIONS
              + ASKS_9C7E9816)


def offers(lines: tuple[str, ...], score: float) -> bool:
    """Whether the listener itself puts up the off-the-record notice on a window of these lines at Jev's score."""
    rig = Rig("jev", opens={}, private=lines)
    listener = rig.listener
    for i, text in enumerate(lines):
        listener.lines.append((5.0 + 3 * i, 8.0 + 3 * i, text))
    look = replace(rig.jev.look({"recent": " ".join(lines)}), private=score)
    listener._private(look, 0.0, 30.0, 31.0)
    return [x.notice for x in listener.ready if isinstance(x, engines.Reply)] == [gate.PRIVATE_ASK]


@pytest.mark.parametrize("score", [0.60, 0.93])
@pytest.mark.parametrize("text", [s for s in EVERY_LINE if gate.PRIVATE_WORDS.search(s)])
def test_every_line_main_offers_on_the_head_offers_on(text, score):
    """Main parity, every set, through `_private`: main offers wherever its bare words are in its window at Jev 0.60
    or more, asks and mentions alike; so does the head."""
    assert offers((text,), score)


@pytest.mark.parametrize("lines", [("Can we keep this off the", "record, please?"), ("It's strictly between", "us.")])
def test_main_reads_its_window_joined_by_spaces_and_so_does_the_head(lines):
    assert offers(lines, 0.60)


@pytest.mark.parametrize("text", ASKS + ASKS_231889DF[:7] + ASKS_32821803
                         + ["Can we have an off the record conversation?"])
def test_every_ask_the_bare_words_caught_is_an_ask_by_its_form(text):
    assert gate.asks_private(text)


@pytest.mark.parametrize("text", MENTIONS + MENTIONS_231889DF + SET_C_MENTIONS)
def test_a_mention_is_no_ask_by_its_form(text):
    assert not gate.asks_private(text)


@pytest.mark.parametrize("text", [
    " " * 200_000, " , " * 67_000, ("      " * 50 + ",") * 660, "     so, " * 22_000, " \n ,\n" * 50_000,
    "well, so, um, yes, " * 11_000, "said " * 40_000 + "not for publication"])
def test_a_long_window_is_read_in_linear_time(text):
    """(Astra at 2e929846) 200 KB of whitespace and commas: both tiers read it in well under two seconds."""
    began = time.monotonic()
    asks(text)
    assert time.monotonic() - began < 2.0
