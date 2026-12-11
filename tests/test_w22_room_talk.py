"""(w22 T1) Talk detection: the room decides when a talk begins and ends, and the programme says which talk it is.
Every name and line here is made up."""
from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import json

from familiar import programme as fp
from familiar import room_talk as rt
from familiar import talk_signal as ts

ZONE = fp.ZONE


def at(hour: int, minute: int = 0, second: int = 0) -> dt.datetime:
    return dt.datetime(2031, 3, 7, hour, minute, second, tzinfo=ZONE)


def talk(id: str, start: dt.datetime, minutes: int = 30, speakers: tuple[str, ...] = ("Juno Marsh",),
         title: str = "The Shape of Tides", kind: str = "talk") -> fp.Session:
    return fp.Session(id=id, starts_at=start, ends_at=start + dt.timedelta(minutes=minutes), title=title,
                      stage="Stage 1", kind=kind,
                      speakers=tuple(fp.Speaker(name=n, slug=n.lower().replace(" ", "-")) for n in speakers))


PROGRAMME = dataclasses.replace(fp.Programme(), sessions=(
    talk("7", at(16, 0)),
    talk("8", at(16, 30), speakers=("Wren Ito",), title="Paper Batteries"),
    talk("9", at(21, 0), speakers=("Dana Reyes",), title="Night Gardens"),
    talk("b", at(16, 0), speakers=(), title="Coffee", kind="break"),
))

TALK = "So the first thing to say about tides is that they are not one thing but many, layered over each other."
CHAT = "Oh hi, good to see you. Did you get coffee?"


def heard(room: rt.Room, t: float, text: str, when: dt.datetime | None = None) -> list[rt.Change]:
    return room.heard(text, t, when or at(16, 0) + dt.timedelta(seconds=t), PROGRAMME)


def read(room: rt.Room, t: float, now: str, **cues) -> list[rt.Change]:
    return room.read(rt.Read(t, now=now, **cues), PROGRAMME)


# --- cues ---------------------------------------------------------------------------------------------------------

def test_cues_name_an_introduction_applause_thanks_and_questions() -> None:
    assert rt.cues("Please welcome Juno Marsh to the stage.") == [("intro", "Juno Marsh")]
    assert rt.cues("Our next speaker is Dr. Wren Ito, who builds batteries.") == [("intro", "Wren Ito")]
    assert rt.cues("It's my pleasure to introduce our keynote.") == [("intro", "")]
    assert rt.cues("[Applause]") == [("applause", "")]
    assert rt.cues("(audience applauding)") == [("applause", "")]
    assert rt.cues("Thank you all so much for listening.") == [("thanks", "")]
    assert rt.cues("We have time for a few questions.") == [("questions", "")]
    assert rt.cues(TALK) == [] and rt.cues(CHAT) == []
    assert rt.cues("Thank you.") == []                     # Whisper's stock line on noise is no cue


def test_a_named_speaker_is_matched_to_the_programme_within_ninety_minutes_never_by_the_clock_alone() -> None:
    assert rt.match(PROGRAMME, "please welcome Juno Marsh", at(16, 40)).id == "7"     # ten minutes over its slot
    assert rt.match(PROGRAMME, "a warm welcome to Wren Ito", at(15, 30)).id == "8"   # an hour early
    assert rt.match(PROGRAMME, "and now, Marsh!", at(16, 5)).id == "7"               # the surname alone
    assert rt.match(PROGRAMME, "please welcome Dana Reyes", at(16, 5)) is None       # five hours away
    assert rt.match(PROGRAMME, "please welcome Kai Brennan", at(16, 5)) is None      # nobody on the programme
    assert rt.match(PROGRAMME, "please welcome everyone", at(16, 5)) is None


def staged(id: str, start: dt.datetime, stage: str, speaker: str) -> fp.Session:
    return dataclasses.replace(talk(id, start, speakers=(speaker,), title=f"Talk {id}"), stage=stage)


# (T1-28) Two stages: the chair names the next speaker by first name alone
TWO = dataclasses.replace(fp.Programme(), sessions=(
    staged("31", at(16, 0), "Stage 1", "Wren Ito"),
    staged("32", at(16, 0), "Stage 2", "Juno Marsh"),
    staged("33", at(16, 30), "Stage 1", "Kai Brennan"),
    staged("34", at(16, 30), "Stage 2", "Lena Abara"),
    staged("35", at(17, 0), "Stage 2", "Juno Pell"),
), who={"kai-brennan": fp.Who("kai-brennan", "Kai Brennan", sounds_like=("Kye", "Ky Brennan"))})


def test_a_first_name_alone_names_the_one_talk_running_then_that_has_a_speaker_of_that_name() -> None:
    """(T1-28, a talk on the second day) "Wren is up after this": the name an introduction gave, by first name or a
    one-word entry of what the name sounds like, names the talk running then, on whichever stage, when no other talk
    within `MATCH_S` has a speaker of that name; never from the rest of the line, never a talk not yet on."""
    assert rt.match(TWO, "Wren is up after this, she will talk here", at(16, 10), "Wren").id == "31"
    assert rt.match(TWO, "Lena", at(16, 40), "Lena").id == "34"                      # the other stage's, by name
    assert rt.match(TWO, "Kye", at(16, 40), "Kye").id == "33"                        # a one-word sounds-like entry
    assert rt.match(TWO, "Wren", at(16, 10)) is None                                  # no introduced name: as before
    assert rt.match(TWO, "Kai is up after this", at(16, 10), "Kai") is None            # his talk is not on yet
    assert rt.match(TWO, "Juno is up after this", at(16, 10), "Juno") is None          # two talks have a Juno
    assert rt.match(TWO, "welcome Ola, who works with Wren", at(16, 10), "Ola") is None   # not the line's words
    assert rt.match(TWO, "please welcome Juno Marsh", at(16, 10), "Juno Marsh").id == "32"   # the full name wins


def test_a_first_name_introduction_names_its_talk_while_none_is_on_never_in_one() -> None:
    """(T1-28) Between talks, an introduction by first name alone begins its talk named (the read names it: "is up after
    this" is no rule's phrase). In a talk, someone named in passing by an introduction's phrase opens nothing; after the
    talk's applause the next speaker's first name names the talk that begins."""
    room = rt.Room()
    room.heard("Lena is up after this, she has the stage for the next half hour.", 20, at(16, 40, 20), TWO)
    for t in range(30, 200, 10):
        room.heard(TALK, t, at(16, 40) + dt.timedelta(seconds=t), TWO)
    assert room.read(rt.Read(80, now="talk", introduced="Lena"), TWO) == []
    [change] = room.read(rt.Read(140, now="talk"), TWO)
    assert (change.state, change.by, change.talk, change.speaker) == ("talk", "intro", "34", "Lena")

    def play(room: rt.Room, start: dt.datetime, lines: dict[float, str], until: float) -> list[rt.Change]:
        out: list[rt.Change] = []
        for t in range(0, int(until), 10):           # the talk's voice every 10 s, a read each minute
            out += room.heard(lines.get(t, TALK), t, start + dt.timedelta(seconds=t), TWO)
            if t and t % 60 == 0:
                out += room.read(rt.Read(t, now="talk"), TWO)
        return out

    room = rt.Room()
    changes = play(room, at(16, 30), {20: "Please welcome Kai Brennan.", 300: "We are thrilled to have Lena here."},
                   900)
    assert room.aside is not None and room.aside.talk is None and room.start is None   # in passing: nothing waits
    assert [(c.state, c.talk) for c in changes] == [("talk", "33")] and (room.state, room.talk) == ("talk", "33")

    room = rt.Room()
    changes = play(room, at(16, 0), {20: "Please welcome Wren Ito.", 1800: "Thank you all so much.",
                                     1810: "[Applause]", 1830: "We are thrilled to have Lena here to talk."}, 2100)
    assert [(c.state, c.talk, c.record_only) for c in changes] == [("talk", "31", False), ("between", None, True),
                                                                    ("talk", "34", False)]


def test_a_longer_name_that_begins_with_a_speakers_first_name_names_no_talk() -> None:
    """(-28b, Astra on b918bc66, item 1) The chair introduces Wren Bell, who gives no talk, while Wren Ito speaks
    next door: a first name names a talk only when the introduced name is that one word alone."""
    halls = dataclasses.replace(fp.Programme(), sessions=(staged("A", at(16, 0), "Hall A", "Wren Ito"),
                                                          staged("C", at(16, 0), "Hall B", "Lena Abara")))
    assert rt.match(halls, "Please welcome Wren Bell.", at(16, 10), "Wren Bell") is None
    assert rt.match(halls, "Wren is up after this.", at(16, 10), "Wren").id == "A"
    assert rt.match(halls, "Hands together for Wren. It's her first time.", at(16, 10), "Wren. It").id == "A"
    room = rt.Room()
    room.heard("Please welcome Wren Bell.", 20, at(16, 10, 20), halls)
    for t in range(30, 200, 10):
        room.heard(TALK, t, at(16, 10) + dt.timedelta(seconds=t), halls)
    assert room.read(rt.Read(80, now="talk"), halls) == []
    [change] = room.read(rt.Read(140, now="talk"), halls)
    assert (change.state, change.by, change.talk, change.speaker) == ("talk", "intro", None, "Wren Bell")


def test_an_introduction_a_read_reports_is_matched_at_the_time_it_was_said() -> None:
    """(-28b, Astra on b918bc66, item 2) Hall B's two-hour panel with Wren Bell ends at 16:00 as Wren Ito's talk
    begins in Hall A. "Wren is up after this" (no rule's phrase) is said at 15:59:30, and the read that reports it
    comes at 16:01. Then both had a Wren on or near, so no talk is named; at the read's time the panel would be over
    and out of `MATCH_S`, and Hall A's talk named. The talk begins at the line, too."""
    panel = dataclasses.replace(talk("B", at(14, 0), minutes=120, speakers=("Wren Bell",), title="Panel B"),
                                stage="Hall B")
    halls = dataclasses.replace(fp.Programme(), sessions=(panel, staged("A", at(16, 0), "Hall A", "Wren Ito")))
    room = rt.Room()
    lines = {t: CHAT for t in range(0, 90, 10)} | {90: "Wren is up after this, so grab a chair."}
    lines |= {t: TALK for t in range(100, 250, 10)}
    changes: list[rt.Change] = []
    for t, text in sorted(lines.items()):
        changes += room.heard(text, t, at(15, 58) + dt.timedelta(seconds=t), halls)
        if t in (180, 240):
            changes += room.read(rt.Read(t, now="talk", introduced="Wren" if t == 180 else ""), halls)
    [change] = changes
    assert (change.state, change.by, change.talk, change.at) == ("talk", "intro", None, at(15, 59, 30))


def test_a_first_name_counts_only_from_its_introductions_own_sentence() -> None:
    """(-28c, Astra on b91e0d73) "Please welcome our panel. Will you take your seats?": the rule's name runs on into
    the next sentence ("Will"). With Will Stone speaking next door, that word never names his talk; a name in the
    introduction's own sentence still does."""
    halls = dataclasses.replace(fp.Programme(), sessions=(staged("A", at(16, 0), "Hall A", "Will Stone"),
                                                          staged("C", at(16, 0), "Hall B", "Lena Abara")))
    assert rt.named_in("Will Please welcome our panel. Will you take your seats?", "Will") == "panel"   # names none
    assert rt.named_in("Wren. It Give a warm welcome to Wren. It's been a long trip for her.", "Wren. It") == "Wren"
    assert rt.named_in("Wren Wren", "Wren") == "Wren"                # a read's name: no phrase, the name itself
    room = rt.Room()
    room.heard("Please welcome our panel. Will you take your seats?", 20, at(16, 10, 20), halls)
    for t in range(30, 200, 10):
        room.heard(TALK, t, at(16, 10) + dt.timedelta(seconds=t), halls)
    assert room.start is not None and room.start.talk is None
    assert room.read(rt.Read(80, now="talk"), halls) == []
    [change] = room.read(rt.Read(140, now="talk"), halls)
    assert (change.state, change.by, change.talk) == ("talk", "intro", None)


def test_a_first_name_written_in_lowercase_still_names_its_talk_but_a_verb_never_does() -> None:
    """(-31, Dec 6, the 11:30 talk) Speech-to-text wrote the chair's line mid-sentence in lowercase, the speaker's first
    name with it: that word names the talk running then whose speaker it is, as a capitalised one would. A verb or a
    common word in its place ("will be up", "grace us") names no talk, though a Will and a Grace speak next door."""
    halls = dataclasses.replace(fp.Programme(), sessions=(staged("A", at(16, 0), "Hall A", "Wren Ito"),
                                                          staged("B", at(16, 0), "Hall B", "Will Stone"),
                                                          staged("C", at(16, 0), "Hall C", "Lena Abara"),
                                                          staged("D", at(16, 0), "Hall D", "Grace Lund"),
                                                          staged("E", at(16, 0), "Hall E", "Grant Pell"),
                                                          staged("F", at(16, 0), "Hall F", "Don Reyes")))
    for line, want in (("thank you, our next speaker wren will be coming up in a moment so do not go", "A"),
                       ("and now please welcome wren, who comes to us from the coast", "A"),
                       ("thank you, our next speaker will be up in a moment so do not go", None),
                       ("thank you, our next speaker grace us with her time in a moment so do not go", None),
                       # (-31b, Astra on a6a6f64c) another word after it: a full name not on the programme, a verb
                       ("please welcome wren bell.", None),
                       ("without further ado, grant the app microphone access so we can start the demo.", None),
                       ("without further ado, don your headphones and we will start.", None)):
        room = rt.Room()
        room.heard(line, 20, at(16, 0, 20), halls)
        for t in range(30, 200, 10):
            room.heard(TALK, t, at(16, 0) + dt.timedelta(seconds=t), halls)
        assert room.read(rt.Read(80, now="talk"), halls) == []
        [change] = room.read(rt.Read(140, now="talk"), halls)
        assert (change.state, change.by, change.talk) == ("talk", "intro", want), line


def test_a_read_reported_introduction_is_placed_at_the_newest_line_never_chat_before_it() -> None:
    """(-28d, the verifier of ea009772, W1) Chat between talks names the next speaker two minutes before the chair
    introduces her (no rule's phrase); a read reports the name. The talk begins at the introduction, the newest line
    holding the name, so none of that chat lands in the talk (its page, its card)."""
    programme = dataclasses.replace(fp.Programme(), sessions=(staged("A", at(14, 0), "Stage 1", "Wren Ito"),))
    room = rt.Room()
    lines = {0: "Are you staying for the one by Wren Ito? I hear it is great."}
    lines |= {t: CHAT for t in range(20, 120, 20)} | {120: "Wren Ito is up after this, so grab a chair."}
    lines |= {t: TALK for t in range(130, 230, 10)}
    changes: list[rt.Change] = []
    for t, text in sorted(lines.items()):
        changes += room.heard(text, t, at(14, 0) + dt.timedelta(seconds=t), programme)
        if t in (150, 210):
            changes += room.read(rt.Read(t, now="talk", introduced="Wren Ito" if t == 150 else ""), programme)
    [change] = changes
    assert (change.state, change.by, change.talk, change.t, change.at) == ("talk", "intro", "A", 120, at(14, 2))


# --- the hysteresis ---------------------------------------------------------------------------------------------

def test_an_introduction_applause_and_two_minutes_of_one_voice_start_a_talk_named_by_the_programme() -> None:
    room = rt.Room()
    assert heard(room, 20, "Please welcome Juno Marsh.") == []
    assert heard(room, 26, "[Applause]") == []
    for t in range(40, 200, 10):
        heard(room, t, TALK)
    assert room.due(80)
    assert read(room, 80, "talk") == []                    # one read is not enough
    assert room.state == "between" and room.unsure()
    [change] = read(room, 140, "talk")
    assert (change.state, change.by, change.talk, change.speaker, change.was) == ("talk", "intro", "7", "Juno Marsh",
                                                                                  "between")
    assert change.t == 20 and change.at == at(16, 0, 20)   # it began at the introduction
    assert change.title == "The Shape of Tides"
    assert change.event() == {"state": "talk", "at": at(16, 0, 20).isoformat(timespec="seconds"), "by": "intro",
                              "speaker": "Juno Marsh", "talk": "7"}
    assert not room.unsure() and room.next_read_t == 140 + rt.SURE_S


def test_one_voice_with_no_introduction_or_applause_never_starts_a_talk_the_session_acts_on() -> None:
    """With no programme talk on, nothing at all; in one, only a talk begun on reads alone for the record (T1-24):
    the room's own word stays `between`."""
    room = rt.Room()
    for t in range(60, 900, 60):
        heard(room, t, TALK, at(18, 0) + dt.timedelta(seconds=t))   # no talk on the programme then
        assert read(room, t, "talk") == []
    assert room.state == "between"
    room, changes = rt.Room(), []
    for t in range(60, 900, 60):
        heard(room, t, TALK)
        changes += read(room, t, "talk")
    assert [(c.state, c.by, c.talk, c.record_only) for c in changes] == [("talk", "read", "7", True)]
    assert room.state == "between" and room.start is None


# --- (T1-24) a talk begun on reads alone, for the record only -----------------------------------------------------

def test_a_talk_heard_with_no_cue_begins_for_the_record_from_the_first_of_its_reads() -> None:
    """The Captain, Dec 5, 1:25 PM, option (a): `ALONE_READS` talk reads in a row while a programme talk is on begin
    it, from the first of them (its newest minute), named as that talk, `record_only`; a read of conversation among
    them starts the count again."""
    room = rt.Room()
    for t in range(40, 700, 10):
        heard(room, t, TALK)
    assert read(room, 60, "talk") == [] and room.unsure()  # one read: unsure, read again within a minute
    assert read(room, 120, "conversation") == []
    assert read(room, 180, "talk") == [] and read(room, 240, "talk") == []
    [change] = read(room, 300, "talk")
    assert (change.state, change.by, change.was, change.talk, change.title, change.record_only) == \
        ("talk", "read", "between", "7", "The Shape of Tides", True)
    assert change.t == 180 - rt.READ_S and change.at == at(16, 2)
    assert change.event() == {"state": "talk", "at": at(16, 2).isoformat(timespec="seconds"), "by": "read",
                              "talk": "7", "record_only": True}
    assert room.state == "between" and room.alone == "7" and not room.unsure()
    assert read(room, 480, "talk") == []                  # once begun, nothing more while it goes on


def test_a_talk_begun_on_reads_alone_ends_as_a_talk_does_for_the_record() -> None:
    """Its end, `record_only` too: at applause or thanks once `END_READS` reads of conversation follow (a read of
    talk later than the cue drops it), else where `DRIFT_READS` of them began."""
    def begun() -> rt.Room:
        room = rt.Room()
        for t in range(40, 200, 10):
            heard(room, t, TALK)
        for t in (60, 120):
            read(room, t, "talk")
        assert [c.by for c in read(room, 180, "talk")] == ["read"]
        return room

    room = begun()
    heard(room, 400, "Thank you all so much.")            # mid-talk thanks: the talk goes on
    assert read(room, 480, "talk") == [] and room.alone_end is None
    heard(room, 900, "Thank you all so much.")
    assert read(room, 960, "conversation") == [] and read(room, 1020, "conversation") == []
    [end] = read(room, 1080, "conversation")
    assert (end.state, end.by, end.t, end.was, end.record_only, end.talk) == ("between", "thanks", 900, "talk", True,
                                                                              None)
    assert room.alone is None and room.state == "between"

    room = begun()
    out = [c for t in range(600, 600 + 60 * rt.DRIFT_READS, 60) for c in read(room, t, "conversation")]
    assert [(c.state, c.by, c.t, c.record_only) for c in out] == [("between", "read", 600 - rt.READ_S, True)]

    room = begun()                                         # applause, then talk: the room's own start, as ever
    heard(room, 400, "[Applause]")
    assert read(room, 460, "talk") == []
    [change] = read(room, 520, "talk")
    assert (change.state, change.by, change.t, change.record_only) == ("talk", "applause", 400, False)
    assert room.alone is None and room.state == "talk"


def begun_alone(first: int = 60) -> rt.Room:
    """A room with talk "7" begun on reads alone, its first read at `first` (session time `t` is 16:00 plus `t`
    seconds): it began at `first - READ_S`."""
    room = rt.Room()
    for t in range(40, 200, 10):
        heard(room, t, TALK)
    assert [c.talk for t in (first, first + 60, first + 120) for c in read(room, t, "talk")] == ["7"]
    return room


def test_a_talk_begun_on_reads_alone_ends_at_its_first_end_cue_as_a_talk_does() -> None:
    """(-25, Astra 1 on 86817755) A later applause or thanks never moves its end: the first cue stands, as a talk's
    does, until a read of talk after it drops it; one read of talk soon after the cue holds it for `HELD_READS`."""
    room = begun_alone()
    heard(room, 900, "Thank you all so much.")
    assert read(room, 960, "conversation") == [] and read(room, 1020, "conversation") == []
    heard(room, 1070, "Thank you all so much.")
    [end] = read(room, 1080, "conversation")
    assert (end.state, end.by, end.t, end.record_only) == ("between", "thanks", 900, True)
    room = begun_alone()
    heard(room, 900, "Thank you all so much.")
    assert read(room, 920, "talk") == []                  # the talk's last minutes: the cue is held
    assert [c for t in range(990, 990 + 60 * (rt.HELD_READS - 1), 60) for c in read(room, t, "conversation")] == []
    [end] = read(room, 990 + 60 * (rt.HELD_READS - 1), "conversation")
    assert (end.by, end.t) == ("thanks", 900)


def test_an_introduction_naming_his_tapped_talk_makes_its_stage_his() -> None:
    """(-25, Astra 2 on 86817755) His START on a talk on Stage 1, END, a START naming none, an introduction naming
    the talk on Stage 2 (it names his talk), END: two talks on later, the one on Stage 2 begins on reads alone."""
    def on(id: str, start: dt.datetime, stage: str, speaker: str, title: str) -> fp.Session:
        return dataclasses.replace(talk(id, start, speakers=(speaker,), title=title), stage=stage)

    programme = dataclasses.replace(fp.Programme(), sessions=(
        on("a0", at(16, 0), "Stage 1", "Juno Marsh", "The Shape of Tides"),
        on("b0", at(16, 0), "Stage 2", "Kai Brennan", "Salt Roads"),
        on("a1", at(16, 30), "Stage 1", "Wren Ito", "Paper Batteries"),
        on("b1", at(16, 30), "Stage 2", "Dana Reyes", "Night Gardens")))
    room = rt.Room()
    room.tap("talk", 0, at(16, 0), "a0")
    room.tap("casual", 120, at(16, 2))
    room.tap("talk", 240, at(16, 4))
    room.heard("Please welcome Kai Brennan.", 300, at(16, 5), programme)
    assert (room.talk, room.named) == ("b0", "b0")
    room.tap("casual", 1500, at(16, 25))
    room.heard(TALK, 1810, at(16, 30, 10), programme)
    out = [c for t in (1920, 1980, 2040) for c in room.read(rt.Read(t, now="talk"), programme)]
    assert [(c.by, c.talk) for c in out] == [("read", "b1")]


def test_a_talk_begun_on_reads_alone_ends_by_its_slots_end_plus_as_late_as_it_began() -> None:
    """(-25, the T1 verifier on 86817755, H7) A voice now and then after it (a read of talk every 8 minutes, chat
    between) never makes ten reads of conversation in a row: it ends by its slot's end plus as late as it began (at
    most `LATE_S`), there; where its conversation reads began before then, there as ever; a revive keeps when it
    began."""
    room = begun_alone()                                   # "7" (16:00 to 16:30), begun at 16:00
    assert [c for i, t in enumerate(range(600, 1800, 60))
            for c in read(room, t, "talk" if i % 8 == 0 else "conversation")] == []
    [end] = read(room, 1820, "talk")
    assert (end.state, end.by, end.t, end.at, end.record_only, end.bound) == \
        ("between", "read", 1800, at(16, 30), True, False)
    assert room.alone is None and room.state == "between"

    room = begun_alone(660)                                # begun at 16:10: by 16:40
    assert read(room, 2350, "talk") == []
    [end] = read(room, 2430, "talk")
    assert (end.t, end.at) == (2400, at(16, 40))
    room = begun_alone(1260)                               # begun at 16:20: by 16:45, `LATE_S` at most
    assert read(room, 2680, "talk") == []
    [end] = read(room, 2730, "talk")
    assert (end.t, end.at) == (1800 + rt.LATE_S, at(16, 45))

    room = begun_alone()
    assert read(room, 1790, "conversation") == []
    [end] = read(room, 1850, "conversation")
    assert (end.by, end.t) == ("read", 1730)

    revived = rt.Room()
    revived.restore([{"kind": rt.EVENT, "state": "talk", "at": at(16, 10).isoformat(), "by": "read", "talk": "7",
                      "record_only": True}], 1890.0, at(16, 31, 30))
    heard(revived, 1890, TALK)
    assert (revived.alone, revived.alone_began) == ("7", at(16, 10))
    assert read(revived, 2350, "talk") == []
    [end] = read(revived, 2430, "talk")
    assert (end.t, end.at) == (2400, at(16, 40))


def test_a_talk_begun_on_reads_alone_ends_at_its_slots_end_with_no_good_read_too() -> None:
    """(-26, Astra on ba981d6a, item 1) Failed reads, or none at all (sparse speech, the spend ceiling): the slot's
    end comes from `bound`, after a failed read and on the server's clock, dated at the deadline."""
    room = begun_alone()                                   # "7" (16:00 to 16:30), begun at 16:00
    assert room.read(rt.Read(1700, ok=False), PROGRAMME) == []
    [end] = room.read(rt.Read(1860, ok=False), PROGRAMME)
    assert (end.state, end.by, end.t, end.at, end.record_only) == ("between", "read", 1800, at(16, 30), True)
    assert room.alone is None
    room = begun_alone()
    assert room.bound(1790, PROGRAMME) == []
    [end] = room.bound(3600, PROGRAMME)                    # the clock's look an hour on, no read since
    assert (end.t, end.at, end.record_only) == (1800, at(16, 30), True) and room.bound(3660, PROGRAMME) == []


def test_a_talk_begun_on_reads_alone_never_ends_after_the_start_that_ends_it() -> None:
    """(-26, Astra on ba981d6a, item 2) An introduction heard at 1780, then a read at 1800 reporting applause: the
    applause is dated 1770 by the read's clock time (16:30:00). The next talk's start (16:29:40) ends the talk begun
    on reads alone at that cue, dated no later than the start."""
    room = begun_alone(660)                                # begun at 16:10: its slot runs to 16:40
    heard(room, 1780, "Please welcome Wren Ito.")
    assert read(room, 1800, "talk", applause=True) == []
    assert read(room, 1860, "talk") == []
    ended, start = read(room, 1920, "talk")
    assert (ended.state, ended.by, ended.t, ended.record_only) == ("between", "applause", 1770, True)
    assert (start.state, start.by, start.t, start.at) == ("talk", "intro", 1780, at(16, 29, 40))
    assert ended.at <= start.at


def test_a_talk_introduced_after_one_begun_on_reads_alone_ends_it_where_its_talk_reads_stopped() -> None:
    """The next talk's introduction begins it as ever (its own change, the one the session acts on); the talk begun
    on reads alone ends before it, where its reads turned to conversation (as T1b's read end), `record_only`."""
    room = rt.Room()
    for t in range(40, 200, 10):
        heard(room, t, TALK)
    assert [c.by for t in (60, 120, 180) for c in read(room, t, "talk")] == ["read"]
    read(room, 600, "conversation")
    heard(room, 640, "Please welcome Wren Ito.", at(16, 30, 40))
    assert read(room, 660, "talk") == []                  # the introduction itself, in its first moments
    assert read(room, 700, "talk") == []                  # an introduction waits: its reads are the next talk's
    ended, change = read(room, 760, "talk")
    assert (ended.state, ended.by, ended.t, ended.record_only) == ("between", "read", 600 - rt.READ_S, True)
    assert (change.state, change.by, change.talk, change.record_only) == ("talk", "intro", "8", False)
    assert room.alone is None and room.state == "talk"


def test_a_talk_begun_on_reads_alone_names_the_talk_on_at_his_stage_and_none_of_parallel_talks() -> None:
    """Two talks on at once on two stages. (D3) While the room knows no stage of his, the reads begin one naming none
    (Dec 6, 11:00: he walked into one of two parallel talks ten minutes in), for the record only, and his stage stays
    unknown; once a talk he was in names one (the room heard it, or his tap), the talk on that stage begins, named."""
    other = dataclasses.replace(talk("p", at(16, 0), speakers=("Kai Brennan",), title="Salt Roads"), stage="Stage 2")
    both = dataclasses.replace(PROGRAMME, sessions=(*PROGRAMME.sessions, other))
    for named, talk_id, title in ((None, None, ""), ("p", "p", "Salt Roads")):
        room = rt.Room(named=named)                        # "p": a talk on Stage 2 named before
        for t in range(40, 600, 10):
            room.heard(TALK, t, at(16, 0) + dt.timedelta(seconds=t), both)
        out = [c for t in range(60, 300, 60) for c in room.read(rt.Read(t, now="talk"), both)]
        assert [(c.state, c.by, c.t, c.talk, c.title, c.record_only) for c in out] \
            == [("talk", "read", 60 - rt.READ_S, talk_id, title, True)]
        assert (room.state, room.alone, room.named) == ("between", talk_id or "", named)


def test_a_whole_venue_talk_named_tells_no_stage() -> None:
    """(D3) After a main-hall talk the room or his tap named, the next slot's talk on a stage is still found and
    named: a main-hall session is on every stage and says nothing of his (Dec 6: after the morning's, no talk on a
    stage could begin on reads alone)."""
    whole = dataclasses.replace(talk("w", at(15, 0), 60, title="Opening Words"), stage="Main hall")
    programme = dataclasses.replace(PROGRAMME, sessions=(*PROGRAMME.sessions, whole))
    room = rt.Room(named="w")
    for t in range(40, 200, 10):
        room.heard(TALK, t, at(16, 0) + dt.timedelta(seconds=t), programme)
    out = [c for t in (60, 120, 180) for c in room.read(rt.Read(t, now="talk"), programme)]
    assert [(c.by, c.talk, c.record_only) for c in out] == [("read", "7", True)]


def test_a_talk_begun_on_reads_alone_naming_none_ends_by_the_last_parallel_slot_and_a_revive_keeps_it() -> None:
    """(D3) One naming none writes no talk, and ends for the record by the latest end of the parallel talks on where
    it began (Stage 2's 16:45, not Stage 1's 16:30), as a named one by its own slot's; a revive keeps it, unnamed,
    with that end, and his stage still unknown."""
    other = dataclasses.replace(talk("p", at(16, 0), 45, speakers=("Kai Brennan",), title="Salt Roads"),
                                stage="Stage 2")
    both = dataclasses.replace(PROGRAMME, sessions=(*PROGRAMME.sessions, other))
    room = rt.Room()
    for t in range(40, 200, 10):
        room.heard(TALK, t, at(16, 0) + dt.timedelta(seconds=t), both)
    [begun] = [c for t in (60, 120, 180) for c in room.read(rt.Read(t, now="talk"), both)]
    assert (begun.at, begun.talk, "talk" in begun.event()) == (at(16, 0), None, False)
    room.heard(TALK, 1790, at(16, 29, 50), both)
    assert room.read(rt.Read(1860, now="talk"), both) == []      # 16:31: Stage 1's slot is over, Stage 2's is not
    [end] = room.read(rt.Read(2730, now="talk"), both)
    assert (end.state, end.by, end.t, end.at, end.talk, end.record_only) \
        == ("between", "read", 2700, at(16, 45), None, True)

    revived = rt.Room()
    revived.restore([{"kind": rt.EVENT, **begun.event()}], 1890.0, at(16, 31, 30))
    revived.heard(TALK, 1890, at(16, 31, 30), both)
    assert (revived.alone, revived.alone_began, revived.named) == ("", at(16, 0), None)
    assert revived.read(rt.Read(2600, now="talk"), both) == []
    [end] = revived.read(rt.Read(2730, now="talk"), both)
    assert (end.state, end.t, end.at, end.talk, end.record_only) == ("between", 2700, at(16, 45), None, True)


def parallel() -> fp.Programme:
    """The programme with a second talk on Stage 2 at 16:00, parallel to "7": his stage unknown, neither is named."""
    other = dataclasses.replace(talk("p", at(16, 0), speakers=("Kai Brennan",), title="Salt Roads"), stage="Stage 2")
    return dataclasses.replace(PROGRAMME, sessions=(*PROGRAMME.sessions, other))


def begun_unnamed(programme: fp.Programme) -> tuple[rt.Room, rt.Change]:
    """A room with a talk begun on reads alone naming none (first read at 60: begun at 16:00) and its change."""
    room = rt.Room()
    for t in range(40, 200, 10):
        room.heard(TALK, t, at(16, 0) + dt.timedelta(seconds=t), programme)
    [begun] = [c for t in (60, 120, 180) for c in room.read(rt.Read(t, now="talk"), programme)]
    assert begun.talk is None and room.alone == ""
    return room, begun


def test_a_talk_naming_none_with_conversation_reads_waiting_at_the_stop_ends_where_they_began() -> None:
    """(D3, Astra on fa90e0c8, item 1) He leaves for the hallway and stops before ten conversation reads could end
    it: the stop ends it as they would have, where they began (with an end cue waiting, at the cue), so the hallway
    never reaches a page. Still in talk at the stop, or a talk named as it began: left as on main."""
    programme = parallel()
    room, _ = begun_unnamed(programme)
    room.read(rt.Read(240, now="talk"), programme)
    for t in range(250, 400, 10):
        room.heard(CHAT, t, at(16, 0) + dt.timedelta(seconds=t), programme)
    assert [c for t in (300, 360) for c in room.read(rt.Read(t, now="conversation"), programme)] == []
    [end] = room.alone_stop()
    assert (end.state, end.by, end.t, end.at, end.talk, end.record_only) == ("between", "read", 240, at(16, 4), None,
                                                                            True)
    assert room.alone is None and room.alone_stop() == []
    room, _ = begun_unnamed(programme)
    room.heard("Thank you all so much.", 250, at(16, 4, 10), programme)
    room.read(rt.Read(300, now="conversation"), programme)
    [end] = room.alone_stop()
    assert (end.by, end.t, end.at) == ("thanks", 250, at(16, 4, 10))
    room, _ = begun_unnamed(programme)
    room.read(rt.Read(240, now="talk"), programme)
    assert room.alone_stop() == [] and room.alone == ""
    assert begun_alone().alone_stop() == []


def test_a_talk_naming_none_keeps_the_end_it_began_with_when_the_programme_moves_and_after_a_revive() -> None:
    """(D3, Astra on fa90e0c8, item 2) Both parallel talks move ten minutes later after one naming none began: it
    still ends by 16:30, the latest end as it began (its event's `until`), live and after a revive."""
    room, begun = begun_unnamed(parallel())
    assert begun.event()["until"] == at(16, 30).isoformat()
    later = dataclasses.replace(parallel(), sessions=tuple(dataclasses.replace(
        s, starts_at=s.starts_at + dt.timedelta(minutes=10), ends_at=s.ends_at + dt.timedelta(minutes=10))
        for s in parallel().sessions))
    [end] = room.heard(TALK, 1810, at(16, 30, 10), later)
    assert (end.state, end.by, end.t, end.at, end.talk) == ("between", "read", 1800, at(16, 30), None)
    revived = rt.Room()
    revived.restore([{"kind": rt.EVENT, **begun.event()}], 1890.0, at(16, 31, 30))
    assert revived.alone_until == at(16, 30)
    [end] = revived.heard(TALK, 1890, at(16, 31, 30), later)
    assert (end.t, end.at, end.talk) == (1800, at(16, 30), None) and revived.alone is None


def test_parallel_talks_one_with_no_end_begin_no_talk_naming_none() -> None:
    """(D3, Astra on dced854d, item 3) Two talks on, one with no end: a talk naming none would have no slot's end to
    bound it, so reads alone begin none there; with both ended it begins as before."""
    for ended, began in ((False, []), (True, ["talk"])):
        sessions = tuple(s if ended or s.id != "p" else dataclasses.replace(s, ends_at=None)
                         for s in parallel().sessions)
        programme = dataclasses.replace(parallel(), sessions=sessions)
        room = rt.Room()
        for t in range(40, 260, 10):
            room.heard(TALK, t, at(16, 0) + dt.timedelta(seconds=t), programme)
        got = [c for t in (60, 120, 180, 240) for c in room.read(rt.Read(t, now="talk"), programme)]
        assert [(c.state, c.talk) for c in got] == [(s, None) for s in began]
        assert room.alone == ("" if ended else None)


def test_a_talk_begun_on_reads_alone_never_fights_a_reopen_or_the_slot_bound() -> None:
    """A talk the room closed on applause, reads of a talk soon after: the room's reopen (`resumed`) decides, never a
    talk begun on reads alone; after the slot bound's end the programme's clock names the next talk, so none begins
    there either."""
    room = rt.Room()
    room.tap("talk", 0, at(16, 0), "7")
    room.tapped_t = None
    heard(room, 600, "[Applause]")
    for t in (660, 720, 780):
        read(room, t, "conversation")
    assert room.state == "between" and room.closed is not None
    [back] = [c for t in (840, 900, 960) for c in read(room, t, "talk")]
    assert (back.by, back.record_only) == (rt.RESUMED, False)
    room = rt.Room(state="between", bounded=True)
    for t in range(40, 400, 10):
        heard(room, t, TALK)
    assert [c for t in range(60, 400, 60) for c in read(room, t, "talk")] == []


def test_his_tap_ends_a_talk_begun_on_reads_alone() -> None:
    """His END while the room says only a talk begun on reads alone is on: a word of no talk of its own (`by` tap),
    so the record ends there; his START begins his talk as ever."""
    def begun() -> rt.Room:
        room = rt.Room()
        for t in range(40, 200, 10):
            heard(room, t, TALK)
        for t in (60, 120, 180):
            read(room, t, "talk")
        return room

    room = begun()
    end = room.tap("casual", 300, at(16, 5))
    assert end is not None and (end.state, end.by, end.record_only) == ("between", "tap", False)
    assert room.alone is None
    assert rt.Room().tap("casual", 300, at(16, 5)) is None    # with none on, his END says nothing new
    room = begun()
    start = room.tap("talk", 300, at(16, 5), "7")
    assert (start.state, start.by, start.talk) == ("talk", "tap", "7") and room.alone is None


def test_a_revived_room_keeps_a_talk_begun_on_reads_alone_as_the_records_and_its_own_word_between() -> None:
    """A revive after a talk begun on reads alone: the room's own word is the one before it (`between`), the talk
    is kept so its end is still written, no close above it reopens, and its stage is known."""
    events = [
        {"kind": rt.EVENT, "state": "talk", "at": at(16, 0).isoformat(), "by": "tap", "talk": "7"},
        {"kind": rt.EVENT, "state": "between", "at": at(16, 25).isoformat(), "by": "applause",
         "decided_at": at(16, 28).isoformat()},
        {"kind": rt.EVENT, "state": "talk", "at": at(16, 30).isoformat(), "by": "read", "talk": "8",
         "record_only": True},
    ]
    room = rt.Room()
    room.restore(events, 100.0, at(16, 33))
    assert (room.state, room.by, room.closed) == ("between", "applause", None)
    assert (room.alone, room.named) == ("8", "8")
    for t in range(110, 400, 10):
        heard(room, t, CHAT, at(16, 33) + dt.timedelta(seconds=t - 100))
    out = [c for t in range(160, 160 + 60 * rt.DRIFT_READS, 60) for c in read(room, t, "conversation")]
    assert [(c.state, c.by, c.record_only) for c in out] == [("between", "read", True)]
    ended = rt.Room()
    ended.restore([*events, {"kind": rt.EVENT, "state": "between", "at": at(16, 50).isoformat(), "by": "read",
                             "record_only": True}], 100.0, at(16, 52))
    assert (ended.state, ended.by, ended.alone) == ("between", "applause", None)


PASSING = "Funny how applause works, nobody in a room ever wants to be the first one to start it."


def test_the_word_applause_said_in_passing_is_no_cue_and_a_call_to_applaud_is() -> None:
    """(T1-29, day two's room-3) The word in a conversation is no applause; speech-to-text's mark (with other words
    beside it too), a line of the word alone and the room asked to applaud are."""
    assert rt.cues(PASSING) == []
    assert rt.cues("They were applauding the whole time, it was a lot.") == []
    assert rt.cues("And the (very loud) applause just kept going.") == []
    assert rt.cues("[inaudible] people were cheering for her the whole way.") == []
    assert rt.cues("*laughter* That always cheers me up. Now pair up.") == []          # Astra at 9d4968c0
    assert rt.cues("*laughter* That always cheers me up. Now pair up. *laughter*") == []   # Astra at 88ccca2f
    assert rt.cues("♪ music ♪ and the crowd was cheering all night ♪") == []
    assert rt.cues("Let's have a big round of applause for our speakers.") == [("applause", "")]
    assert rt.cues("Applause.") == [("applause", "")] and rt.cues("*applause*") == [("applause", "")]
    for mark in ("[Loud applause]", "[Laughter and applause]", "(audience laughing and applauding)",
                 "[music and applause]", "Thank you so much. [Applause]"):
        assert ("applause", "") in rt.cues(mark), mark


def test_a_hallway_that_says_applause_then_talks_at_length_begins_no_talk() -> None:
    """(T1-29) Day two, room-3: the word said in passing, then two reads of one person speaking at length. At
    35388375 that began a talk by applause (and under `on` switched talk mode on for 3 h 43 min)."""
    room = rt.Room()
    assert heard(room, 20, PASSING) == [] and room.start is None
    for t in range(30, 150, 10):
        heard(room, t, TALK)
    assert read(room, 80, "talk") == [] and read(room, 140, "talk") == []
    assert room.state == "between" and room.start is None


def test_applause_then_conversation_starts_nothing() -> None:
    room = rt.Room()
    heard(room, 20, "[Applause]")
    assert read(room, 80, "conversation") == [] and read(room, 140, "conversation") == []
    assert room.start is None and room.state == "between"


def test_applause_thanks_and_three_minutes_of_conversation_end_it_and_a_talk_read_keeps_it() -> None:
    room = rt.Room()
    room.tap("talk", 0, at(16, 0), "7")
    heard(room, 600, "[Applause]")                         # mid-talk applause: then the talk goes on
    assert read(room, 660, "talk") == [] and room.end is None
    heard(room, 1200, "Thank you all so much.")
    heard(room, 1205, "[Applause]")
    assert read(room, 1260, "conversation") == [] and read(room, 1320, "conversation") == []
    [change] = read(room, 1380, "conversation")
    assert (change.state, change.by, change.t, change.was) == ("between", "thanks", 1200, "talk")
    assert room.talk is None and room.speaker == ""


def test_a_talk_read_just_after_the_end_cue_keeps_the_end_on_five_reads() -> None:
    """The verifier's item 2 (V3's ending): applause and thanks, then a scheduled read 24 s later says talk (its
    window is still the talk's last minutes). The end stands: five reads of conversation end it then, not ten."""
    room = rt.Room()
    room.tap("talk", 0, at(16, 0), "7")
    heard(room, 2764, "Thank you so much. [Applause]")
    assert read(room, 2788, "talk") == [] and room.end is not None and room.end.held
    assert [read(room, t, "conversation") for t in (2848, 2908, 2968, 3028)] == [[], [], [], []]
    [change] = read(room, 3088, "conversation")
    assert (change.state, change.by, change.t) == ("between", "applause", 2764)


def test_a_talk_closed_on_mid_talk_applause_reopens_when_the_talk_goes_on() -> None:
    """The verifier of f289ff08, item 1: whatever the read timing, mid-talk applause then a few minutes of the room
    may close the talk; two reads of a talk soon after reopen it as it was (by `resumed`), not a talk of its own."""
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    heard(room, 600, "Thank you, give her a hand. [Applause]")
    closing = [c for t in (660, 720, 780) for c in read(room, t, "conversation")]
    assert [(c.state, c.by) for c in closing] == [("between", "applause")] and room.closed is not None
    assert read(room, 840, "conversation") == [] and read(room, 900, "talk") == []
    [change] = read(room, 960, "talk")
    assert (change.state, change.by, change.was, change.talk, change.t) == ("talk", rt.RESUMED, "between", "7", 20)
    assert (room.state, room.talk, room.begun_by, room.closed) == ("talk", "7", "intro", None)
    assert "The Shape of Tides" in rt.words(room) and "an introduction" in rt.words(room)


def test_a_revived_room_keeps_a_closed_talk_it_could_still_reopen() -> None:
    """Astra on 9c4c0baa, item 2: the close the room keeps for a reopen carries `decided_at` (the read that closed
    it); a revived Room takes the closed talk up from it, so two reads of a talk reopen it as they would have live.
    Not once 7 minutes have passed since that read."""
    room = rt.Room()
    made = [*heard(room, 20, "Please welcome Juno Marsh."), *read(room, 80, "talk"), *read(room, 140, "talk")]
    heard(room, 600, "Thank you, give her a hand. [Applause]")
    made += [c for t in (660, 720, 780) for c in read(room, t, "conversation")]
    events = [{"kind": rt.EVENT, **c.event()} for c in made]
    assert [(e["state"], e["by"], e.get("decided_at")) for e in events] == [
        ("talk", "intro", None), ("between", "applause", at(16, 13).isoformat())]
    revived = rt.Room()
    revived.restore(events, 5000, at(16, 15))              # a restart, 2 minutes after the read that closed it
    revived.anchor = (5000, at(16, 15))
    assert revived.read(rt.Read(5060, now="talk"), PROGRAMME) == []
    [change] = revived.read(rt.Read(5120, now="talk"), PROGRAMME)
    assert (change.state, change.by, change.talk, revived.state, revived.begun_by) == ("talk", rt.RESUMED, "7",
                                                                                     "talk", "intro")
    late = rt.Room()
    late.restore(events, 5000, at(16, 20, 1))
    assert late.closed is None and late.state == "between"
    tapped = rt.Room()                                     # his tap after the close dropped the reopen
    tapped.restore(events, 5000, at(16, 15), tapped=at(16, 14))
    assert tapped.closed is None
    before = rt.Room()                                     # a tap between the applause and the read that closed on
    before.restore(events, 5000, at(16, 15), tapped=at(16, 11))   # it (a START of the same talk: Astra on 97821f90,
    assert before.closed is not None                       # item 2) left the close live could still reopen


def test_a_close_from_question_time_carries_the_read_that_decided_it() -> None:
    """Astra on 78dbb77d, item 2: a talk's Q&A closed on its applause carries `decided_at` too (a revive's re-hold
    weighs his tap against it); a revived room takes no reopen from it (only a talk's own close is reopened)."""
    room = rt.Room()
    made = [*heard(room, 20, "Please welcome Juno Marsh."), *read(room, 80, "talk"), *read(room, 140, "talk")]
    made += [*read(room, 200, "qa"), *read(room, 260, "qa")]
    heard(room, 600, "Thank you all so much. [Applause]")
    made += [c for t in (660, 720, 780) for c in read(room, t, "conversation")]
    events = [{"kind": rt.EVENT, **c.event()} for c in made]
    assert [(e["state"], e["by"], e.get("decided_at")) for e in events][-2:] == [
        ("qa", "read", None), ("between", "applause", at(16, 13).isoformat())]
    revived = rt.Room()
    revived.restore(events, 5000, at(16, 14))
    assert (revived.state, revived.closed) == ("between", None)


def test_an_introduction_that_cancels_a_reopen_is_recorded_so_a_revive_cannot_reopen() -> None:
    """Astra on 6cd37167, item 2: Juno's talk closed on mid-talk applause (a reopen possible); Wren introduced
    before her reads. The cancel is recorded (a `between` by `intro`, never offered; the room's word unchanged), so a
    revived room does not take Wren's reads for Juno's talk going on; live, Wren's reads begin her talk."""
    room = rt.Room()
    made = [*heard(room, 20, "Please welcome Juno Marsh."), *read(room, 80, "talk"), *read(room, 140, "talk")]
    heard(room, 600, "Thank you, give her a hand. [Applause]")
    made += [c for t in (660, 720, 780) for c in read(room, t, "conversation")]
    assert room.closed is not None
    made += heard(room, 840, "Please welcome Wren Ito.")  # every change recorded, as `room_act` records it
    revived = rt.Room()
    revived.restore([{"kind": rt.EVENT, **c.event()} for c in made], 5000, at(16, 14, 30))
    revived.anchor = (5000, at(16, 14, 30))
    assert revived.read(rt.Read(5060, now="talk"), PROGRAMME) == [] == revived.read(rt.Read(5120, now="talk"),
                                                                                    PROGRAMME)   # Juno's not resumed
    assert (revived.closed, revived.state, revived.by, revived.since) == (None, "between", "applause", at(16, 10))
    cancel = made[-1]
    assert (cancel.state, cancel.by, cancel.at, cancel.record_only, room.closed) == ("between", "intro",
                                                                                     at(16, 14), True, None)
    assert (room.state, room.since) == ("between", at(16, 10))   # the room's own word: still the close
    read(room, 900, "talk")
    [began] = read(room, 960, "talk")
    assert (began.state, began.by, began.talk) == ("talk", "intro", "8")


def test_no_reopen_after_an_introduction_or_once_its_slot_is_over() -> None:
    """A real ending: the next speaker introduced (the changeover opens her talk), or talk heard after the closed
    talk's slot ended (the next talk, its introduction missed) reopens nothing."""
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    heard(room, 1500, "Thank you all so much. [Applause]")
    [c for t in (1560, 1620, 1680) for c in read(room, t, "conversation")]
    heard(room, 1700, "Please welcome Wren Ito.")
    read(room, 1760, "talk")
    [change] = read(room, 1820, "talk")
    assert (change.by, change.talk) == ("intro", "8") and room.closed is None
    behind = rt.Room()                                     # Astra on 10b4f9b6: Juno 10 min late, ends at 16:28:20,
    heard(behind, 600, "Please welcome Juno Marsh.")       # closed at 16:31:20; the next talk's slot began at 16:30
    read(behind, 660, "talk")
    read(behind, 720, "talk")
    heard(behind, 1700, "Thank you all so much. [Applause]")
    [c for t in (1760, 1820, 1880) for c in read(behind, t, "conversation")]
    assert behind.state == "between" and not behind.reopenable(1940, PROGRAMME)
    assert read(behind, 1940, "talk") == [] and read(behind, 2000, "talk") == [] and behind.state == "between"
    later = rt.Room()                                      # Astra on 98e9db7c: Juno 10 min late, applauded at
    heard(later, 600, "Please welcome Juno Marsh.")        # 16:31:40, after the next talk's slot began (16:30); its
    read(later, 660, "talk")                               # introduction missed, the next talk is never Juno's
    read(later, 720, "talk")
    heard(later, 1900, "Thank you all so much. [Applause]")
    closing = [c for t in (1960, 2020, 2080) for c in read(later, t, "conversation")]
    assert [c.state for c in closing] == ["between"] and not later.reopenable(2140, PROGRAMME)
    assert read(later, 2140, "talk") == [] and read(later, 2200, "talk") == [] and later.state == "between"
    assert closing[0].decided_t == 2080                    # the read that closed it (`on` waits from there)
    late = rt.Room()
    late.tap("talk", 0, at(16, 0), "7")
    heard(late, 1750, "Thank you all so much. [Applause]")
    [c for t in (1810, 1870, 1930) for c in read(late, t, "conversation")]    # closed at 16:32, its slot over
    assert late.state == "between"
    assert read(late, 1990, "talk") == [] and read(late, 2050, "talk") == [] and late.state == "between"


def test_a_reopened_talk_ends_when_the_next_slot_begins() -> None:
    """Astra on 6f109394, item 3 (a1): Juno's talk ends early on applause and is closed; Wren starts early inside
    Juno's slot, her introduction missed, and two reads of a talk reopen Juno's. At the next slot's start (16:30) the
    reopened talk ends there, by the applause that first closed it: the programme's clock takes over (Wren's card, the
    models' note). A revived session's reopened talk ends there too."""
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    heard(room, 1300, "Thank you all so much. [Applause]")
    [c for t in (1360, 1420, 1480) for c in read(room, t, "conversation")]
    assert room.state == "between"
    read(room, 1600, "talk")
    [resumed] = read(room, 1660, "talk")                   # 16:27:40: Wren, taken for Juno
    assert (resumed.by, resumed.talk) == (rt.RESUMED, "7")
    assert heard(room, 1790, TALK) == [] and room.state == "talk"
    [ended] = heard(room, 1806, TALK)                      # the first line past 16:30
    assert (ended.state, ended.by, ended.at, ended.t) == ("between", "applause", at(16, 30), 1800)
    assert ended.event()["bound"] is True                 # from the programme's clock, heard by no cue (T1b)
    assert (room.state, room.talk, room.reopened, room.closed) == ("between", None, None, None)
    assert rt.words(room).startswith("The room: no talk under way since")
    assert read(room, 1860, "talk") == [] and read(room, 1920, "talk") == [] and room.state == "between"
    revived = rt.Room()
    began = at(16, 0, 20).isoformat()
    revived.restore([{"kind": "room_talk", "state": "talk", "at": began, "by": "intro", "talk": "7"},
                     {"kind": "room_talk", "state": "between", "at": at(16, 21, 40).isoformat(), "by": "thanks"},
                     {"kind": "room_talk", "state": "talk", "at": began, "by": rt.RESUMED, "talk": "7"},
                     {"kind": "room_talk", "state": "qa", "at": at(16, 26).isoformat(), "by": "read", "talk": "7"}],
                    900)
    revived.anchor = (900, at(16, 29))
    assert revived.reopened == "thanks" and revived.bound(1000, PROGRAMME)[0].by == "thanks"
    once = rt.Room()                                       # never reopened: a late talk runs on past the next slot
    once.restore([{"kind": "room_talk", "state": "talk", "at": at(16, 0, 20).isoformat(), "by": "intro",
                   "talk": "7"}], 900)
    once.anchor = (900, at(16, 29))
    assert once.reopened is None and once.bound(1000, PROGRAMME) == [] and once.state == "talk"


def test_a_held_end_waits_from_its_first_conversation_read() -> None:
    """The verifier of f289ff08, item 2: applause, a read of talk under 30 s after (held), then minutes too quiet to
    read (the room empties for lunch), then chatter: the end still closes at the applause, not by the drift."""
    room = rt.Room()
    room.tap("talk", 0, at(16, 0), "7")
    heard(room, 2764, "Thank you so much. [Applause]")
    read(room, 2788, "talk")
    changes = [c for t in (3100, 3160, 3220, 3280, 3340) for c in read(room, t, "conversation")]
    assert [(c.state, c.by, c.t) for c in changes] == [("between", "applause", 2764)]


def test_mid_talk_applause_then_four_minutes_of_the_room_does_not_end_the_talk() -> None:
    """The verifier's item 1 on 90fd7458 (FE2a, FE2d): applause mid-talk, 20 s more of the talk, then 4 minutes of
    turn-to-your-neighbour read as conversation, then the talk resumes. The talk is never closed."""
    room = rt.Room()
    room.tap("talk", 0, at(16, 0), "7")
    heard(room, 780, "Thank you, give her a hand. [Applause]")
    changes = read(room, 800, "talk") + [c for t in (860, 920, 980, 1040) for c in read(room, t, "conversation")]
    assert changes == [] and room.end is not None
    assert read(room, 1100, "talk") == [] and room.end is None
    assert (room.state, room.talk) == ("talk", "7")


def test_ten_minutes_of_conversation_end_a_talk_whose_end_was_never_heard() -> None:
    room = rt.Room()
    room.tap("talk", 0, at(16, 0), "7")
    changes = [c for t in range(60, 60 * (rt.DRIFT_READS + 1), 60) for c in read(room, t, "conversation")]
    assert [(c.state, c.by) for c in changes] == [("between", "read")]


def test_a_new_introduction_of_another_talk_moves_the_talk_and_a_panelist_does_not() -> None:
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    assert room.talk == "7"
    heard(room, 400, "Please welcome my co-author Lio Batty.")   # an aside: nobody on the programme, no applause
    assert room.start is None
    heard(room, 1700, "Thank you, Juno! [Applause]")
    heard(room, 1730, "Our next speaker is Wren Ito.")
    assert room.start is not None and room.start.talk == "8"
    read(room, 1790, "talk")
    ended, change = read(room, 1850, "talk")               # the old talk ended at its applause (K4b), then the new
    assert (ended.state, ended.by, ended.t, ended.record_only) == ("between", "applause", 1700, True)
    assert (change.state, change.was, change.talk, change.by) == ("talk", "between", "8", "intro")
    assert room.end is None                                # the old talk's end cue went with it


def test_a_talk_introduced_after_its_talk_reads_stopped_ends_the_old_one_where_they_stopped() -> None:
    """Merge's verifier of T1b at edecd034, follow-up 2: Juno's talk, then reads of conversation (no end cue, fewer
    than DRIFT_READS), then Wren introduced. Juno's talk ends where its talk reads stopped (the first conversation
    read's window), a `between` by read of its own (not offered), then Wren's begins; a read of talk in between
    clears it, and an end cue waiting wins (K4b, above)."""
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    for t in (600, 660, 720):                              # chat read from 540 (the first read's window)
        read(room, t, "conversation")
    heard(room, 760, "Our next speaker is Wren Ito.")
    read(room, 820, "talk")
    ended, change = read(room, 880, "talk")
    assert (ended.state, ended.by, ended.t, ended.record_only) == ("between", "read", 600 - rt.READ_S, True)
    assert (change.state, change.was, change.talk, change.by) == ("talk", "between", "8", "intro")
    assert room.drift_from is None

    again = rt.Room()
    heard(again, 20, "Please welcome Juno Marsh.")
    read(again, 80, "talk")
    read(again, 140, "talk")
    read(again, 600, "conversation")
    read(again, 660, "talk")                               # her talk again: no end
    heard(again, 700, "Our next speaker is Wren Ito.")
    read(again, 760, "talk")
    assert [(c.state, c.by) for c in read(again, 820, "talk")] == [("talk", "intro")]


def test_a_read_of_talk_in_an_introductions_first_moments_keeps_where_the_old_talks_reads_stopped() -> None:
    """The verifier of 05845b34, Astra 1: a read 20 s after the next introduction (it goes to the old talk, and reads
    the introduction itself as talk) no longer clears where the old talk's reads stopped: the read end stands."""
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    for t in (600, 660, 720):                              # chat read from 540 (the first read's window)
        read(room, t, "conversation")
    heard(room, 760, "Our next speaker is Wren Ito.")
    assert read(room, 780, "talk") == []                   # the introduction, in its first 30 s
    read(room, 820, "talk")
    out = read(room, 880, "talk")
    assert [(c.state, c.by, c.t, c.record_only) for c in out] == [("between", "read", 600 - rt.READ_S, True),
                                                                  ("talk", "intro", 760, False)]


def test_a_talk_begun_while_an_end_cue_waits_ends_the_old_one_at_that_cue() -> None:
    """The verifier of T1b, K4b: Juno applauded at 16:27, a changeover too quiet to read (the end cue's wait runs
    out), Wren introduced at 16:35:15. Juno's talk ends at her applause, a `between` of its own (not offered), then
    Wren's begins. Applause mid-talk that the talk outlived ends nothing early."""
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    heard(room, 1620, "Thank you all so much. [Applause]")
    heard(room, 2100, "Okay.")                             # near silence: the end cue's 7 minutes run out unread
    assert room.end is None
    heard(room, 2115, "Please welcome Wren Ito.")
    read(room, 2175, "talk")
    ended, began = read(room, 2235, "talk")
    assert (ended.state, ended.by, ended.at, ended.record_only, ended.bound) == ("between", "applause", at(16, 27),
                                                                              True, False)
    assert (began.state, began.was, began.talk, began.at) == ("talk", "between", "8", at(16, 35, 15))
    assert "bound" not in ended.event() and [ended.seq, began.seq] == sorted([ended.seq, began.seq])
    went_on = rt.Room()
    heard(went_on, 20, "Please welcome Juno Marsh.")
    read(went_on, 80, "talk")
    read(went_on, 140, "talk")
    heard(went_on, 600, "Thank you, give her a hand. [Applause]")
    read(went_on, 660, "talk")                             # the talk goes on after the applause
    heard(went_on, 1730, "Please welcome Wren Ito.")
    read(went_on, 1790, "talk")
    [change] = read(went_on, 1850, "talk")
    assert (change.state, change.was, change.talk) == ("talk", "talk", "8")


def test_question_time_after_an_introduction_keeps_the_old_talk_on_past_its_applause() -> None:
    """Astra on 97821f90, item 1: Juno applauded at 16:10, Wren introduced 20 s later, then Juno's question time goes
    on two reads before Wren's talk: the applause was not Juno's end, so her talk ends at Wren's start (no `between`
    at the applause). A read in the introduction's own first 30 s keeps K4b's end at the applause."""
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    heard(room, 600, "Thank you all so much. [Applause]")
    heard(room, 620, "Please welcome Wren Ito.")
    made = [*read(room, 680, "qa"), *read(room, 740, "qa"), *read(room, 800, "talk"), *read(room, 860, "talk")]
    assert [(c.state, c.by, c.at) for c in made if c.state != "qa"] == [("talk", "intro", at(16, 10, 20))]
    soon = rt.Room()
    heard(soon, 20, "Please welcome Juno Marsh.")
    read(soon, 80, "talk")
    read(soon, 140, "talk")
    heard(soon, 1620, "Thank you all so much. [Applause]")
    heard(soon, 2100, "Okay.")
    heard(soon, 2115, "Please welcome Wren Ito.")
    made = [*read(soon, 2130, "talk"), *read(soon, 2175, "talk"), *read(soon, 2235, "talk")]
    assert [(c.state, c.by, c.at) for c in made] == [("between", "applause", at(16, 27)),
                                                     ("talk", "intro", at(16, 35, 15))]
    assert made[0].event()["record_only"] is True and "record_only" not in made[1].event()


def test_one_line_closing_a_talk_and_introducing_the_next_opens_the_next() -> None:
    """The verifier's V3: the thanks, the applause and a misheard introduction in one line."""
    assert rt.cues("Thank you all so much! [Applause] Please welcome Ren Eto.") == [
        ("applause", ""), ("thanks", ""), ("intro", "Ren Eto")]
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    heard(room, 1700, "Thank you all so much! [Applause] Please welcome Ren Eto.")
    assert room.start is not None and room.start.speaker == "Ren Eto"
    read(room, 1760, "talk")
    [change] = read(room, 1820, "talk")
    assert (change.state, change.was, change.speaker) == ("talk", "talk", "Ren Eto")


def test_a_reads_thanks_shows_a_first_name_introduction_was_the_next_talk() -> None:
    """The verifier's item 1: a bare "Thank you." is no cue and "Please welcome Wren!" matches no talk, so the
    introduction is first taken as part of the talk; the read that hears the thanks in the same window opens the
    next talk from it."""
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    heard(room, 1700, "That is what tides teach us. Thank you.")
    heard(room, 1710, "Please welcome Wren!")
    assert room.start is None and room.aside is not None   # part of the talk, for now
    for t in range(1720, 1780, 10):
        heard(room, t, TALK)
    read(room, 1780, "talk", thanks=True, introduced="Wren")
    assert room.start is not None and room.start.speaker == "Wren" and room.start.t == 1710
    [change] = read(room, 1840, "talk")
    assert (change.state, change.was, change.speaker, change.t) == ("talk", "talk", "Wren", 1710)


def test_an_introduction_naming_a_talk_opens_it_when_the_rooms_talk_had_no_name() -> None:
    """The verifier's V10: the room's talk began on applause with no name; a matched introduction is the next talk,
    not a new name for that one. His tap's unnamed talk is only named by it."""
    room = rt.Room()
    heard(room, 20, "[Applause]")
    read(room, 80, "talk")
    read(room, 140, "talk")
    assert (room.state, room.talk) == ("talk", None)
    heard(room, 900, "Please welcome Wren Ito.")
    assert room.start is not None and room.start.talk == "8" and room.talk is None
    tapped = rt.Room()
    tapped.tap("talk", 0, at(16, 0))
    heard(tapped, 900, "Please welcome Wren Ito.")
    assert tapped.start is None and tapped.talk == "8"


def test_a_held_slot_gets_its_card_ten_minutes_after_it_opens_when_no_talk_was_heard_begin() -> None:
    slot = talk("8", at(16, 30), minutes=20)
    before = rt.Change("talk", 0, at(16, 0), "intro", "between", talk="7")
    assert not rt.overdue(slot, at(16, 39, 59), [before])
    assert rt.overdue(slot, at(16, 40), [before])
    assert not rt.overdue(slot, at(16, 45), [before, rt.Change("talk", 0, at(16, 33), "intro", "talk")])
    assert rt.overdue(slot, at(16, 45), [before, rt.Change("talk", 0, at(16, 33), "tap", "between")])
    short = talk("9", at(16, 30), minutes=5)               # Astra, late item 3: its card while the slot is on
    assert not rt.overdue(short, at(16, 32), [before]) and rt.overdue(short, at(16, 32, 30), [before])


def test_someone_introduced_in_a_talks_question_time_is_not_a_new_talk() -> None:
    """Astra, late item 2: mid-talk applause, then "Let me introduce Wren, who has a question", then reads of
    question time: the talk goes on (its Q&A), no Wren talk. The next speaker, heard as a talk, still opens hers."""
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    heard(room, 1500, "[Applause]")
    heard(room, 1510, "Let me introduce Wren, who has a question.")
    changes = read(room, 1570, "qa") + read(room, 1630, "qa") + read(room, 1690, "qa")
    assert [(c.state, c.talk) for c in changes] == [("qa", "7")] and room.talk == "7"
    heard(room, 2200, "Thank you all so much! [Applause] Please welcome Wren Ito.")
    read(room, 2260, "talk")
    [change] = read(room, 2320, "talk")
    assert (change.state, change.was, change.talk) == ("talk", "qa", "8")


def test_the_talk_resuming_after_a_question_opens_no_talk_for_the_asker() -> None:
    """Merge Captain on d024a46a: a mid-talk question (one read of question time), then the talk resumes within 7
    minutes: two reads of a talk open nothing."""
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    heard(room, 1500, "[Applause]")
    heard(room, 1510, "Let me introduce Wren, who has a question.")
    changes = read(room, 1570, "qa") + read(room, 1630, "talk") + read(room, 1690, "talk") + read(room, 1750, "talk")
    assert [c.state for c in changes if c.was == "talk" and c.state == "talk"] == [] and room.talk == "7"
    assert room.start is None


def test_a_speaker_introduced_in_question_time_who_opens_with_a_question_still_gets_her_talk() -> None:
    """Merge Captain on 39f51a2e: an introduction heard in the last talk's Q&A is not dropped by a read of question
    time (Wren opens by asking the room a question); her talk opens on the reads of a talk after it."""
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    heard(room, 1500, "We have time for a few questions.")
    read(room, 1560, "qa")
    assert room.state == "qa"
    heard(room, 1700, "[Applause] Please welcome Wren!")
    assert room.start is not None and room.start.heard_in == "qa"
    assert read(room, 1760, "qa") == [] and room.start is not None   # her question to the room
    read(room, 1820, "talk")
    [change] = read(room, 1880, "talk")
    assert (change.state, change.was, change.speaker) == ("talk", "qa", "Wren")


def test_a_read_that_hears_an_introduction_no_rule_knows_still_counts() -> None:
    room = rt.Room()
    for t in range(10, 170, 10):
        heard(room, t, "And now the person you have all been waiting for, Juno Marsh!" if t == 30 else TALK)
    read(room, 80, "talk", introduced="Juno Marsh", applause=True)
    assert room.start is not None and room.start.t == 30 and room.start.talk == "7"
    [change] = read(room, 140, "talk", introduced="Juno Marsh")   # the same introduction, seen again: one cue
    assert change.by == "intro" and change.talk == "7"


def test_an_introduction_heard_before_the_programme_was_read_is_matched_when_the_talk_starts() -> None:
    room = rt.Room()
    room.heard("Please welcome Juno Marsh.", 10, at(16, 0, 10), None)   # a session's first seconds: no programme yet
    room.heard("[Applause]", 14, at(16, 0, 14), None)
    assert room.start is not None and room.start.talk is None
    read(room, 70, "talk")
    [change] = read(room, 130, "talk")
    assert (change.talk, change.title, change.speaker) == ("7", "The Shape of Tides", "Juno Marsh")


def test_question_time_after_an_invitation_and_his_taps() -> None:
    room = rt.Room()
    room.tap("talk", 0, at(16, 0), "7")
    heard(room, 900, "We have time for a few questions.")
    [change] = read(room, 960, "qa")
    assert (change.state, change.by) == ("qa", "read")
    assert room.quiet(500) and not room.quiet(rt.QUIET_S + 1)
    end = room.tap("casual", 1000, at(16, 16, 40))
    assert (end.state, end.by, end.was) == ("between", "tap", "qa")
    assert room.quiet(1000 + rt.QUIET_S - 1) and not room.quiet(1000 + rt.QUIET_S)
    assert room.tap("casual", 1010, at(16, 17)) is None    # it says so already


def test_a_cue_waits_only_so_long_for_its_reads() -> None:
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    heard(room, 20 + rt.PENDING_S + 1, CHAT)
    assert room.start is None


def test_a_failed_read_moves_nothing_and_the_room_is_hearing_only_after_a_read_answered() -> None:
    room = rt.Room()
    heard(room, 20, "Please welcome Juno Marsh.")
    assert room.read(rt.Read(80, now="talk", ok=False, reason="error"), PROGRAMME) == []
    assert room.start_reads == 0 and not room.hearing(80)
    read(room, 140, "talk")
    assert room.hearing(140) and not room.hearing(140 + rt.HEARING_S + 1)


def test_a_revived_session_takes_the_rooms_word_up_from_its_events() -> None:
    room = rt.Room()
    room.restore([{"kind": "mode", "mode": "talk"},
                  {"kind": "room_talk", "state": "talk", "at": at(16, 0, 20).isoformat(), "by": "intro", "talk": "7",
                   "speaker": "Juno Marsh"}], 900)
    assert (room.state, room.talk, room.speaker, room.since, room.since_t) == ("talk", "7", "Juno Marsh",
                                                                               at(16, 0, 20), 900)


# --- the scheduled START past its clock -------------------------------------------------------------------------

def test_a_scheduled_start_holds_until_the_room_hears_a_later_talk_begin() -> None:
    slot = talk("8", at(16, 30), minutes=20)
    before = rt.Change("talk", 0, at(16, 0), "intro", "between", talk="7")
    own = rt.Change("talk", 0, at(17, 2), "applause", "between")
    other = rt.Change("talk", 0, at(17, 2), "intro", "between", talk="9")
    later = rt.Change("talk", 0, at(17, 40), "intro", "talk")
    assert rt.start_good(slot, [before])                   # the talk before it ran late: nothing heard since
    assert rt.start_good(slot, [before, own])              # its own start, heard 32 minutes after its slot
    assert not rt.start_good(slot, [before, own, later])   # a later talk began
    assert not rt.start_good(slot, [before, other])        # the one heard was another talk
    assert rt.start_good(slot, [before, dataclasses.replace(own, by="tap")])   # his taps are not the room's


# --- what it shows and says -------------------------------------------------------------------------------------

def test_the_cards_and_the_signal_of_a_talk_the_room_heard() -> None:
    assert rt.offer_text("The Shape of Tides") == "A talk has started: The Shape of Tides. START?"
    assert rt.offer_text("") == "A talk has started. START?"
    assert rt.now_text("Paper Batteries") == "Now in Paper Batteries? Tap START to move to it."
    assert rt.now_text("") == "Now in another talk? Tap START to move to it."
    for text in (rt.offer_text("x"), rt.offer_text(""), rt.now_text("x"), rt.switched_text("x", True),
                 rt.switched_text("", False), rt.NO_TALK_TEXT):
        assert rt.is_card(text)
    assert not rt.is_card("Scheduled now · 4:00 PM · Stage 1 · x") and not rt.is_card("Talk mode is on.")
    sig = rt.signal("room-2", "Paper Batteries", at(17, 2), "8")
    assert sig == {"talk": "room-2", "title": "Paper Batteries", "ends_at": at(19, 2).isoformat(), "by": "room",
                   "schedule_id": "8"}
    cards = [{"signal": sig}, {"signal": rt.signal("room-1", "", at(16, 0), None)}, {"signal": {"talk": "7"}}, {}]
    assert rt.room_ids(cards) == {"room-2": "8", "room-1": None}
    assert rt.next_id(rt.room_ids(cards)) == "room-3" and rt.next_id(()) == "room-1"
    assert rt.newest(["room-2", "room-10", "7"]) == "room-10" and rt.newest(["7"]) is None
    # a revived session cards neither the room's talk nor its slot again (its end: the programme's at the next look)
    assert ts.carded(cards[:1]) == {"room-2": at(19, 2), "8": None}


def test_the_models_clock_note_says_what_the_room_says_beside_the_programme() -> None:
    room = rt.Room()
    assert rt.words(room) == ""
    heard(room, 20, "Please welcome Juno Marsh.")
    read(room, 80, "talk")
    read(room, 140, "talk")
    said = rt.words(room)
    assert said == ("The room: a talk under way since Fri Mar 7, 4:00 PM (The Shape of Tides), from an introduction. "
                    "Where the room and the programme differ, the room is right.")
    fp.room_says("s1", said)
    try:
        _, body = PROGRAMME.clock(at(16, 45), room="s1")
        assert "On now: Wren Ito" in body and said in body   # the programme's slot, and the room beside it
        assert said not in PROGRAMME.clock(at(16, 45), room="s2")[1]   # one session's room, no other's
        assert said in PROGRAMME.note(at(16, 45), room="s1")
    finally:
        fp.room_says("s1", None)
    assert said not in PROGRAMME.clock(at(16, 45), room="s1")[1]
    room.tap("casual", 2000, at(16, 34))
    assert rt.words(room) == "The room: no talk under way since Fri Mar 7, 4:34 PM."


def test_a_read_asks_haiku_with_no_system_prompt_and_reads_its_answer_leniently() -> None:
    body = rt.request(rt.MODEL, [(100.0, "Please welcome Juno Marsh."), (160.0, TALK)], 180.0)
    assert body["model"] == "claude-haiku-5-5" and "system" not in body
    turn = body["messages"][0]["content"][0]["text"]
    assert "[-01:20] Please welcome Juno Marsh." in turn and f"[-00:20] {TALK}" in turn
    assert rt.parse('{"now": "talk", "introduced": "Juno Marsh", "applause": true, "thanks": false}') == {
        "now": "talk", "introduced": "Juno Marsh", "applause": True, "thanks": False}
    assert rt.parse('Sure: {"now": "QA"}') == {"now": "qa", "introduced": "", "applause": False, "thanks": False}
    assert rt.parse('{"now": "lecture"}') is None and rt.parse("talk") is None
    row = rt.Read(180.0, now="talk", introduced="Juno Marsh", usd=0.0002, words=40).row("2031-03-07T16:03:00-08:00")
    assert "Juno" not in json.dumps(row) and row["introduced"] is True   # what it said of the room, not its words


def test_the_fake_reader_and_the_switch() -> None:
    fake = rt.FakeReader()
    assert fake.read([(50.0, TALK), (55.0, TALK)], 60.0).now == "talk"
    assert fake.read([(50.0, "Hi!"), (55.0, "Hey, you.")], 60.0).now == "conversation"
    assert fake.read([(50.0, "How did you measure it? And why?"), (55.0, TALK)], 60.0).now == "qa"
    assert fake.read([], 60.0).now == "unclear"
    assert isinstance(rt.reader("live"), rt.ModelReader) and rt.reader("off") is None


def test_the_switch_reads_on_offer_and_off_and_rides_on_the_talk_signal(monkeypatch) -> None:
    import pytest
    monkeypatch.delenv(rt.SWITCH, raising=False)
    monkeypatch.setenv(ts.SWITCH, "on")
    assert rt.mode() == "off" and not rt.on()
    monkeypatch.setenv(rt.SWITCH, "offer")
    assert rt.on() and not rt.switches()
    monkeypatch.setenv(rt.SWITCH, "ON")
    assert rt.switches()
    monkeypatch.setenv(ts.SWITCH, "off")
    assert not rt.on()
    monkeypatch.setenv(rt.SWITCH, "maybe")
    with pytest.raises(ValueError):
        rt.check()
    assert not rt.on()


def test_replay_prints_the_boundaries_of_a_stored_session() -> None:
    lines = [{"text": "Please welcome Juno Marsh.", "audio_end": 20.0, "final": True,
              "emitted_at": at(16, 0, 22).isoformat()}]
    lines += [{"text": TALK, "audio_end": float(t), "final": True,
               "emitted_at": (at(16, 0) + dt.timedelta(seconds=t)).isoformat()} for t in range(30, 1500, 10)]
    lines += [{"text": "Thank you all so much.", "audio_end": 1500.0, "final": True}]
    lines += [{"text": CHAT, "audio_end": float(t), "final": True} for t in range(1510, 1800, 10)]

    def fake(window: list, t: float) -> rt.Read:
        return rt.Read(t, now="conversation" if t >= 1520 else "talk")

    changes, reads = rt.replay(lines, [], fake, PROGRAMME, at(16, 0))
    assert [(c.state, c.by, int(c.t)) for c in changes] == [("talk", "intro", 20), ("between", "thanks", 1500)]
    assert changes[0].at == at(16, 0, 22) and len(reads) >= 5


# --- the server: the room's cards in a live session ---------------------------------------------------------------

def test_replay_takes_his_every_tap_and_none_the_room_set() -> None:
    events = [{"kind": "mode", "mode": "talk", "talk": "7", "at": at(16, 1).isoformat()},
              {"kind": "mode", "mode": "casual", "talk": "7", "at": at(16, 20).isoformat()},
              {"kind": "mode", "mode": "talk", "at": at(16, 40).isoformat()},     # the Menu's TALK MODE: no talk
              {"kind": "mode", "mode": "casual", "by": "room", "at": at(17, 0).isoformat()},
              {"kind": "room_talk", "state": "talk", "at": at(16, 2).isoformat(), "by": "intro"}]
    taps = rt.taps_of(events)
    assert [(e["mode"], e.get("talk")) for e in taps] == [("talk", "7"), ("casual", "7"), ("talk", None)]
    lines = [{"text": CHAT, "audio_end": float(t), "final": True,
              "emitted_at": (at(16, 0) + dt.timedelta(seconds=t)).isoformat()} for t in range(10, 3000, 30)]
    changes, _ = rt.replay(lines, [], None, PROGRAMME, at(16, 0), taps)
    assert [(c.state, c.by, c.at.strftime("%H:%M")) for c in changes] == [
        ("talk", "tap", "16:01"), ("between", "tap", "16:20"), ("talk", "tap", "16:40")]


class Scripted:
    """A reader that answers what the test says the room is doing now."""

    by = "fake"

    def __init__(self) -> None:
        self.now = "talk"

    def set_out(self, out: bool) -> None:
        pass

    def read(self, lines: list, t: float) -> rt.Read:
        return rt.Read(t, now=self.now, by=self.by, words=sum(len(x.split()) for _, x in lines))


def test_a_live_session_offers_start_when_the_room_hears_a_talk_and_still_in_when_it_ends(tmp_path,
                                                                                          monkeypatch) -> None:
    """The server's own path: the room hears an introduction and two minutes of one voice (a card with a START of its
    own, naming the programme's talk), holds the slot's "Scheduled now" card while the talk runs late, takes his
    START, and asks "Still in" when it hears the end; his tap makes the room quiet for 10 minutes."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "offer")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    clock = {"now": at(16, 25)}
    monkeypatch.setattr(server.fclock, "now", lambda: clock["now"])
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)             # the test looks itself
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    reader = Scripted()
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = reader, True   # the test reads itself
        audio = {"t": 0.0}
        live.room_t = lambda: audio["t"]

        async def hear(t: float, text: str) -> None:
            audio["t"] = t
            live.room_heard(text, t, at(16, 25) + dt.timedelta(seconds=t), window=True)
            if live.room.due(t):
                await live.room_read(t)

        await live.talk_signal_look(at(16, 25))            # Juno's slot, running late: its card, and START on it
        got["first"] = await next_of(phone, "card", None, kind="notice")
        await hear(20, "Please welcome Juno Marsh.")
        for t in range(30, 200, 10):
            await hear(t, TALK)
        got["offer"] = await next_of(phone, "card", None, kind="notice")
        got["state"] = (live.room.state, live.room.talk)
        events = [e for e in live.session.rows(server.EVENTS) if e.get("kind") == "room_talk"]
        got["event"] = events[-1] if events else None
        clock["now"] = at(16, 31)
        await live.talk_signal_look(at(16, 31))            # Wren's slot opens while Juno's talk runs: no card
        got["held"] = [c["text"] for c in live.session.rows(server.CARDS) if "Paper Batteries" in c["text"]]
        sig = got["offer"]["signal"]
        await live.set_mode("talk", sig["talk"])           # his START on the room's card
        got["start"] = (live.mode, live.talk_said, live.mode_by)
        reader.now = "conversation"
        await hear(1200, "Thank you all so much. [Applause]")
        for t in range(1210, 1500, 10):
            await hear(t, CHAT)
        got["still"] = await next_of(phone, "card", None, kind="notice")
        got["after"] = (live.room.state, live.mode)
        status = live.status_msg()
        got["status"] = (status.get("mode_by"), status.get("talk"))
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["first"]["text"].startswith("Scheduled now · 4:00 PM · Stage 1 · The Shape of Tides")
    offer = got["offer"]
    assert offer["text"] == "A talk has started: The Shape of Tides. START?"
    assert offer["signal"]["talk"] == "room-1" and offer["signal"]["schedule_id"] == "7"
    assert offer["signal"]["by"] == "room"
    assert got["state"] == ("talk", "7")
    assert got["event"]["state"] == "talk" and got["event"]["by"] == "intro" and got["event"]["talk"] == "7"
    assert got["held"] == []
    assert got["start"] == ("talk", "room-1", "tap")
    assert got["still"]["text"] == "Still in The Shape of Tides? Tap END when it's over."
    assert got["still"]["signal"]["talk"] == "room-1"       # the phone draws END under it
    assert got["after"] == ("between", "talk")             # the room says so; only his END ends his talk mode
    assert got["status"] == ("tap", "room-1")


def test_a_changeover_the_room_missed_holds_the_next_slots_card_ten_minutes_at_most(tmp_path, monkeypatch) -> None:
    """The verifier's item 1 through the server, under `offer`: the room says Juno's talk runs on through a
    changeover it missed (a first name after a bare "Thank you."), so Wren's slot is held when it opens, and its
    "Scheduled now" card (with START) comes 10 minutes after it opened."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "offer")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    clock = {"now": at(16, 25)}
    monkeypatch.setattr(server.fclock, "now", lambda: clock["now"])
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = Scripted(), True
        audio = {"t": 0.0}
        live.room_t = lambda: audio["t"]

        async def hear(t: float, text: str) -> None:
            audio["t"] = t
            live.room_heard(text, t, at(16, 25) + dt.timedelta(seconds=t), window=True)
            if live.room.due(t):
                await live.room_read(t)

        await live.talk_signal_look(at(16, 25))
        await next_of(phone, "card", None, kind="notice")   # Juno's slot
        await hear(20, "Please welcome Juno Marsh.")
        for t in range(30, 300, 10):
            await hear(t, TALK)
        await next_of(phone, "card", None, kind="notice")   # the room's card for her talk
        await hear(300, "Thank you.")
        await hear(310, "Please welcome Wren!")
        for t in range(320, 900, 10):
            await hear(t, TALK)
        for now in (at(16, 31), at(16, 39)):
            clock["now"] = now
            await live.talk_signal_look(now)
        got["held"] = [c["text"] for c in live.session.rows(server.CARDS) if "Paper Batteries" in c["text"]]
        got["room"] = (live.room.state, live.room.talk)
        clock["now"] = at(16, 40)
        await live.talk_signal_look(at(16, 40))
        got["card"] = await next_of(phone, "card", None, kind="notice")
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["held"] == [] and got["room"] == ("talk", "7")
    assert got["card"]["text"].startswith("Scheduled now · 4:30 PM · Stage 1 · Paper Batteries")
    assert got["card"]["signal"]["talk"] == "8"


def test_a_leave_during_a_reads_first_await_sends_nothing(tmp_path, monkeypatch) -> None:
    """Astra 1: his off-the-record tap landing while the read announces itself: no request goes out."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "offer")
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    reader, got = Scripted(), {}
    calls: list[float] = []
    reader.read = lambda lines, t: calls.append(t) or rt.Read(t, now="talk")

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = reader, True
        thinking = live.listener_thinking

        async def leave_meanwhile(trigger, ref):
            rid = await thinking(trigger, ref)
            live.ai_out = True                             # as his tap would, during the await
            return rid

        live.listener_thinking = leave_meanwhile
        live.room_heard(TALK, 60, at(16, 1), window=True)
        await live.room_read(60)
        got["calls"], got["due"] = list(calls), live.room.next_read_t
        live.ai_out = False
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["calls"] == [] and got["due"] > 60


def test_off_the_record_pauses_the_rooms_reader_so_a_queued_read_calls_no_model(tmp_path, monkeypatch) -> None:
    """Astra, late item 1: a read waiting for a thread when he goes off the record makes no model call."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines

    class NoCall:
        def set_out(self, out: bool) -> None:
            pass

        def call(self, *a, **k):
            raise AssertionError("a model call off the record")

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "offer")
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    reader, got = rt.ModelReader(backend=NoCall()), {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader = reader
        live.ai_out = True
        live._tell_listener()                              # as his off-the-record tap does
        got["out"] = reader.read([(50.0, TALK)], 60.0)     # the read that was already queued for its thread
        live.ai_out = False
        live._tell_listener()
        got["back"] = reader._out
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert (got["out"].ok, got["out"].reason) == (False, "ai_out") and got["back"] is False


def test_lines_that_come_while_a_read_is_under_way_get_one_read_after_it(tmp_path, monkeypatch) -> None:
    """A burst (a phone sending its backlog, or the e2e phone's fast audio) brings minutes of lines while one read is
    under way: when it is done, one read at the newest line, so the start is confirmed without waiting for a line."""
    import asyncio
    import threading

    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "offer")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 5))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    release, reads, got = threading.Event(), [], {}

    class Slow(Scripted):
        def read(self, lines: list, t: float) -> rt.Read:
            reads.append(t)
            if len(reads) == 1:
                release.wait(5)                            # the first read is under way while the burst comes
            return super().read(lines, t)

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader = Slow()
        live.room_programme = PROGRAMME
        live.room_heard("Please welcome Juno Marsh.", 20, at(16, 0, 20), window=True)
        for t in range(30, 210, 10):
            live.room_heard(TALK, t, at(16, 0) + dt.timedelta(seconds=t), window=True)
            await asyncio.sleep(0)
        release.set()
        got["card"] = await next_of(phone, "card", None, kind="notice")
        got["reads"] = list(reads)
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["card"]["text"] == "A talk has started: The Shape of Tides. START?"
    assert got["reads"][-1] == 200 and len(got["reads"]) == 2   # the catch-up read, at the newest line


def test_a_read_that_throws_waits_its_interval_and_is_never_asked_again_at_once(tmp_path, monkeypatch) -> None:
    """Merge Captain on d024a46a: a read that throws before the room reschedules it was queued again at once by the
    catch-up, forever (770 reads in 0.3 s). Now it waits a minute, as any read."""
    import asyncio

    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "offer")
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    calls: list[float] = []

    class Throws(Scripted):
        def read(self, lines: list, t: float) -> rt.Read:
            calls.append(t)
            raise RuntimeError("a reader that throws")

    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader = Throws()
        live.room_heard("Please welcome Juno Marsh.", 20, at(16, 0, 20), window=True)
        for t in range(30, 210, 10):
            live.room_heard(TALK, t, at(16, 0) + dt.timedelta(seconds=t), window=True)
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.3)
        got["calls"] = list(calls)
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert 1 <= len(got["calls"]) <= 3, got["calls"]                       # about one a minute of audio
    assert all(b - a >= rt.READ_S for a, b in zip(got["calls"], got["calls"][1:], strict=False))


def test_with_on_the_room_switches_talk_mode_and_his_tap_wins_for_ten_minutes(tmp_path, monkeypatch) -> None:
    """Atin, Dec 5, 1:02 AM: "One switches itself." The room puts the session in talk mode on a card of its own (END
    undoes it; `mode` event and `status.mode_by` say `room`); his END wins, and a talk the room hears begin within
    10 minutes of it switches nothing until they have passed; a heard end switches back to casual."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 25))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    reader = Scripted()
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = reader, True
        audio = {"t": 0.0}
        live.room_t = lambda: audio["t"]

        async def hear(t: float, text: str) -> None:
            audio["t"] = t
            live.room_heard(text, t, at(16, 25) + dt.timedelta(seconds=t), window=True)
            if live.room.due(t):
                await live.room_read(t)

        await live.talk_signal_look(at(16, 25))
        await next_of(phone, "card", None, kind="notice")   # the slot's own card
        await hear(20, "Please welcome Juno Marsh.")
        for t in range(30, 200, 10):
            await hear(t, TALK)
        got["on"] = await next_of(phone, "card", None, kind="notice")
        got["switched"] = (live.mode, live.talk_said, live.mode_by, live.status_msg().get("mode_by"))
        got["event"] = [e for e in live.session.rows(server.EVENTS) if e.get("kind") == "mode"][-1]
        await live.set_mode("casual", "room-1")             # his END, at 200 s
        got["his end"] = (live.mode, live.mode_by)
        await hear(400, "Our next speaker is Wren Ito.")    # another talk, heard within 10 minutes of his tap
        for t in range(410, 600, 10):
            await hear(t, TALK)
        await live.room_look()
        got["quiet"] = (live.mode, live.room.state, live.room_owed is not None)
        for t in range(600, 830, 10):
            await hear(t, TALK)
        await live.room_look()                              # 10 minutes after his tap: the room switches
        got["owed"] = await next_of(phone, "card", None, kind="notice")
        got["after"] = (live.mode, live.talk_said, live.mode_by)
        reader.now = "conversation"
        await hear(1500, "Thank you all so much. [Applause]")
        for t in range(1510, 2200, 10):                     # held while a reopen could undo it (PENDING_S)
            await hear(t, CHAT)
        got["ended"] = await next_of(phone, "card", None, kind="notice")
        got["back"] = (live.mode, live.mode_by)
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["on"]["text"] == "A talk has started: The Shape of Tides. Talk mode is on; END undoes it."
    assert got["on"]["signal"]["talk"] == "room-1"
    assert got["switched"] == ("talk", "room-1", "room", "room")
    assert got["event"]["mode"] == "talk" and got["event"]["by"] == "room" and got["event"]["talk"] == "room-1"
    assert got["his end"] == ("casual", "tap")
    assert got["quiet"] == ("casual", "talk", True)        # the room heard it, and switched nothing yet
    assert got["owed"]["text"] == "A talk has started: Paper Batteries. Talk mode is on; END undoes it."
    assert got["after"] == ("talk", "room-2", "room")
    assert got["ended"]["text"] == "The talk has ended: Paper Batteries. Talk mode is off."
    assert got["back"] == ("casual", "room")


def on_changeover(tmp_path, monkeypatch, start: bool, tap_during_card: bool) -> dict:
    """Under `on`: applause, "Please welcome Wren Ito.", her talk (Paper Batteries). `start`: his START on talk 7
    first, at 0 s; `tap_during_card`: his START on talk 7 while the room's card goes out (a slow link)."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 25))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = Scripted(), True
        audio = {"t": 0.0}
        live.room_t = lambda: audio["t"]
        await live.talk_signal_look(at(16, 25))
        await next_of(phone, "card", None, kind="notice")   # Juno's slot
        if start:
            await live.set_mode("talk", "7")               # his START, at 0 s
        shown = live.show_on_record

        async def slow_link(kind, text, **kw):
            card = await shown(kind, text, **kw)
            if tap_during_card and text.startswith(rt.START_HEAD):
                await live.set_mode("talk", "7")           # his START, while the room's card was going out
            return card

        live.show_on_record = slow_link
        lines = [(700, "Thank you all so much. [Applause]"), (730, "Please welcome Wren Ito.")]
        for t, text in lines + [(t, TALK) for t in range(740, 900, 10)]:
            audio["t"] = t
            live.room_heard(text, t, at(16, 25) + dt.timedelta(seconds=t), window=True)
            if live.room.due(t):
                await live.room_read(t)
        got["card"] = [c["text"] for c in live.session.rows(server.CARDS)
                       if c["text"].startswith((rt.START_HEAD, rt.NOW_HEAD))]
        got["after"] = (live.mode, live.talk_said, live.mode_by)
        got["room modes"] = [e for e in live.session.rows(server.EVENTS) if e.get("kind") == "mode"
                             and e.get("by") == "room"]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    return got


def test_with_on_his_tap_while_the_rooms_card_goes_out_is_never_overturned(tmp_path, monkeypatch) -> None:
    """The verifier of d6991621, item 5 (what held the deploy at `offer`): under `on` the room's card goes out, then
    it switches. His tap while the card was going out (a slow link) wins: the room does not switch."""
    got = on_changeover(tmp_path, monkeypatch, start=False, tap_during_card=True)
    assert got["card"] == ["A talk has started: Paper Batteries. Talk mode is on; END undoes it."]
    assert got["after"] == ("talk", "7", "tap") and got["room modes"] == []


def test_with_on_a_changeover_while_his_talk_is_in_force_is_only_offered(tmp_path, monkeypatch) -> None:
    """The Captain, Dec 5, 9:47 AM: under `on` the room never moves him from one talk to another; with his START in
    force, the next talk it hears begin is offered ("Now in"), as under `offer`, and his talk mode stays."""
    got = on_changeover(tmp_path, monkeypatch, start=True, tap_during_card=False)
    assert got["card"] == ["Now in Paper Batteries? Tap START to move to it."]
    assert got["after"] == ("talk", "7", "tap") and got["room modes"] == []


def test_a_revived_session_keeps_the_quiet_after_his_last_tap(tmp_path, monkeypatch) -> None:
    """The verifier of d6991621, item 8: a revive within 10 minutes of his tap keeps the rest of the room's quiet,
    so `on` switches nothing inside it; the room's own switches and older taps leave it open."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    got: dict = {}

    def ago(seconds: float) -> str:
        return (dt.datetime.now().astimezone() - dt.timedelta(seconds=seconds)).isoformat()

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        cases = {"his 2 min ago": [{"kind": "mode", "mode": "casual", "at": ago(120)}],
                 "room's since": [{"kind": "mode", "mode": "casual", "at": ago(120)},
                                  {"kind": "mode", "mode": "talk", "by": "room", "at": ago(60)}],
                 "his 20 min ago": [{"kind": "mode", "mode": "casual", "at": ago(1200)}],
                 "his, no at": [{"kind": "mode", "mode": "casual"}]}
        for name, events in cases.items():
            live.room = rt.Room()
            live.room_quiet_from(events, 5000.0)
            got[name] = (live.room.quiet(5000.0), live.room.quiet(5000.0 + 481))
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["his 2 min ago"] == (True, False)           # 8 minutes of quiet left
    assert got["room's since"] == (True, False)            # the room's switch is not his tap
    assert got["his 20 min ago"] == (False, False)
    assert got["his, no at"] == (False, False)             # a damaged row: no quiet, and no KeyError


def on_after_applause(tmp_path, monkeypatch, room_says, until: int, checks: tuple[int, ...] = ()) -> dict:
    """Under `on`, his START on talk 7 at 0 s (the room quiet 10 minutes), then `room_says(t)` -> (now, line) every
    10 s from 610 s to `until`. `checks`: audio seconds at which his mode is noted."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 5))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    reader = Scripted()
    got: dict = {"at": {}}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = reader, True
        audio = {"t": 0.0}
        live.room_t = lambda: audio["t"]
        await live.talk_signal_look(at(16, 5))
        await next_of(phone, "card", None, kind="notice")   # the slot's own card
        await live.set_mode("talk", "7")
        for t in range(610, until, 10):
            audio["t"] = t
            reader.now, text = room_says(t)
            live.room_heard(text, t, at(16, 0) + dt.timedelta(seconds=t), window=True)
            if live.room.due(t):
                await live.room_read(t)
            if t in checks:
                got["at"][t] = (live.mode, live.talk_said, live.mode_by)
                got.setdefault("kept", {})[t] = live.meta.get("room_bound_end_at")
        got["cards"] = [c["text"] for c in live.session.rows(server.CARDS)
                        if c["text"].startswith(("The talk", rt.START_HEAD, rt.NOW_HEAD))]
        got["modes"] = [(e["mode"], e.get("by"), e.get("talk")) for e in live.session.rows(server.EVENTS)
                        if e.get("kind") == "mode"]
        got["after"] = (live.mode, live.talk_said, live.mode_by, live.room.state, live.room.by)
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    return got


APPLAUSE = "Thank you, give her a hand. [Applause]"


def test_with_on_a_reopened_talk_running_past_the_next_slot_is_never_switched_out_of(tmp_path, monkeypatch) -> None:
    """The verifier of 91c567f8, finding 1: mid-talk applause, a few minutes of the room, the talk goes on (reopened)
    and runs past the next slot's start (16:30, where the bound ends it), then an 11 minute exercise the room reads as
    conversation, then the talk again. The bound's end, heard by no cue, only asks: no switch, no end card."""
    def room_says(t: int) -> tuple[str, str]:
        if 700 <= t < 1000:
            return "conversation", APPLAUSE if t == 700 else CHAT
        if 1900 <= t < 2600:
            return "conversation", CHAT
        return "talk", TALK

    got = on_after_applause(tmp_path, monkeypatch, room_says, 2800, checks=(1790, 2590))
    assert got["cards"] == [] and [m for m in got["modes"] if m[1] == "room"] == []
    assert got["at"][1790] == ("talk", "7", "tap") and got["at"][2590] == ("talk", "7", "tap")
    assert got["after"][:3] == ("talk", "7", "tap")


def test_with_on_a_reopened_talk_past_the_next_slot_switches_at_its_real_end(tmp_path, monkeypatch) -> None:
    """The verifier of c2d6ec8a, END2: the talk reopened after mid-talk applause runs past the next slot's start
    (16:30, the bound), then truly ends on applause at 16:35 and the room breaks. The bound's end asked; the real
    end is held as any heard end and switches him once the room has heard no talk for 7 minutes. Applause after the
    bound that the talk outlives (a 3 minute exercise, then the talk) switches nothing."""
    def ends(t: int) -> tuple[str, str]:
        if 700 <= t < 1000:
            return "conversation", APPLAUSE if t == 700 else CHAT
        if t >= 2100:
            return "conversation", APPLAUSE if t == 2100 else CHAT
        return "talk", TALK

    got = on_after_applause(tmp_path, monkeypatch, ends, 2800, checks=(2090, 2490))
    assert got["at"][2090] == ("talk", "7", "tap") == got["at"][2490]
    assert got["kept"] == {2090: None, 2490: at(16, 35).isoformat()}   # in session.json for a revive (-20)
    assert got["after"][:3] == ("casual", None, "room")
    assert [m for m in got["modes"] if m[1] == "room"] == [("casual", "room", "7")]
    assert [c for c in got["cards"] if c.startswith("The talk")] == ["The talk has ended: The Shape of Tides. "
                                                                     "Talk mode is off."]

    def goes_on(t: int) -> tuple[str, str]:
        if 700 <= t < 1000:
            return "conversation", APPLAUSE if t == 700 else CHAT
        if 2000 <= t < 2180:
            return "conversation", APPLAUSE if t == 2000 else CHAT
        return "talk", TALK

    went_on = on_after_applause(tmp_path / "on", monkeypatch, goes_on, 2800)
    assert went_on["after"][:3] == ("talk", "7", "tap") and [m for m in went_on["modes"] if m[1] == "room"] == []


def test_with_on_thanks_after_the_bound_that_the_talk_outlives_never_switches_later(tmp_path, monkeypatch) -> None:
    """Astra on 094a03fc, item 1: the bound at 16:30, thanks at 16:31, the talk goes on to 16:38, then an 8 minute
    exercise the room reads as conversation, then the talk again. The talk outlived the thanks: it is no end, and the
    exercise switches nothing (on main nothing switches either)."""
    def room_says(t: int) -> tuple[str, str]:
        if 700 <= t < 1000:
            return "conversation", APPLAUSE if t == 700 else CHAT
        if 2280 <= t < 2760:
            return "conversation", CHAT
        return "talk", "Thanks so much for listening." if t == 1860 else TALK

    got = on_after_applause(tmp_path, monkeypatch, room_says, 2900, checks=(1900, 2270))
    assert got["after"][:3] == ("talk", "7", "tap") and [m for m in got["modes"] if m[1] == "room"] == []
    assert [c for c in got["cards"] if c.startswith("The talk")] == []
    assert got["kept"][1900] == at(16, 31).isoformat() and got["kept"][2270] is None   # dropped, and in session.json


def test_with_on_an_end_the_room_may_still_reopen_switches_nothing(tmp_path, monkeypatch) -> None:
    """The verifier of f0f537b8, on item 2: mid-talk applause, a few minutes of the room, the talk goes on. Under
    `on` the room's end is held while it could reopen the talk, and the reopen drops it: no card, no switch."""
    got = on_after_applause(tmp_path, monkeypatch, lambda t: ("conversation", APPLAUSE if t == 700 else CHAT)
                            if 700 <= t < 1000 else ("talk", TALK), 1300)
    assert got["cards"] == [] and [m for m in got["modes"] if m[1] == "room"] == []
    assert got["after"] == ("talk", "7", "tap", "talk", rt.RESUMED)


def test_with_on_a_held_end_switches_once_the_room_has_heard_no_talk_for_seven_minutes(tmp_path, monkeypatch) -> None:
    """A real ending under `on`: the end is held until the room has heard no talk for 7 minutes since the close,
    then the room switches him to casual and says so, once."""
    got = on_after_applause(tmp_path, monkeypatch, lambda t: ("conversation", APPLAUSE if t == 700 else CHAT)
                            if t >= 700 else ("talk", TALK), 1500, checks=(1200, 1490))
    assert got["at"][1200] == ("talk", "7", "tap")                         # held: the talk may go on
    assert got["at"][1490] == ("casual", None, "room")
    assert got["cards"] == ["The talk has ended: The Shape of Tides. Talk mode is off."]


def test_with_on_an_introduction_after_a_held_end_keeps_his_talk_mode_and_offers_the_new_talk(tmp_path,
                                                                                              monkeypatch) -> None:
    """The verifier of 83735234, FEI: applause, a few minutes of the room, then someone introduced (a co-author called
    up mid-talk, or the next speaker). The held end switches nothing: his talk mode stays, and the new talk is offered
    ("Now in"), as any talk begun while a talk is in force (the Captain, Dec 5, 9:47 AM). At 83735234 the end switched
    him to casual and the room then switched him into "a talk by" the co-author."""
    for intro, title in (("Please welcome my co-author Lio Batty.", "a talk by Lio Batty"),
                         ("Please welcome Wren Ito.", "Paper Batteries")):
        def says(t: int, intro: str = intro) -> tuple[str, str]:
            if t < 700:
                return "talk", TALK
            if t < 1000:
                return "conversation", APPLAUSE if t == 700 else CHAT
            return "talk", intro if t == 1000 else TALK

        home = tmp_path / title.replace(" ", "-")
        home.mkdir()
        got = on_after_applause(home, monkeypatch, says, 1300)
        assert got["cards"] == [f"Now in {title}? Tap START to move to it."]
        assert [m for m in got["modes"] if m[1] == "room"] == []
        assert got["after"][:3] == ("talk", "7", "tap")


def test_with_on_a_false_end_across_the_next_slots_start_keeps_his_talk_mode(tmp_path, monkeypatch) -> None:
    """The verifier of 83735234, FE2a: the room runs late; mid-talk applause and a few minutes of the room close the
    talk just before the next slot begins (16:30), so it cannot be reopened, and the talk goes on. His talk mode
    stays while talk is heard (at 83735234 he was switched to casual at 16:30); once the talk really ends and the
    room has heard no talk for 7 minutes, he is switched to casual."""
    def says(t: int) -> tuple[str, str]:
        if t < 1500 or 1900 <= t < 2500:
            return "talk", TALK
        return "conversation", APPLAUSE if t in (1500, 2500) else CHAT

    got = on_after_applause(tmp_path, monkeypatch, says, 3300, checks=(1790, 1850, 2400, 3290))
    assert got["at"][1790] == got["at"][1850] == got["at"][2400] == ("talk", "7", "tap")
    assert got["at"][3290] == ("casual", None, "room")
    assert got["cards"] == ["The talk has ended: The Shape of Tides. Talk mode is off."]


def test_with_on_a_held_end_never_ends_a_start_he_tapped_while_its_event_went_out(tmp_path, monkeypatch) -> None:
    """Astra on 98e9db7c, item 2: his START on another talk while an end is held for the first. The clock settling
    that end while his START's event is going out must not end the talk he has just started."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    clock = {"now": at(16, 5)}
    monkeypatch.setattr(server.fclock, "now", lambda: clock["now"])
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        audio = {"t": 1950.0}
        live.room_t = lambda: audio["t"]
        await live.talk_signal_look(at(16, 5))
        await live.set_mode("talk", "7", tap="2031-03-07T16:06:00-08:00")
        clock["now"] = at(16, 31)
        await live.talk_signal_look(at(16, 31))                # the next talk's card
        [ended] = live.room.close(1800.0, at(16, 30), "applause", 1900.0)
        await live.room_ended(ended)                       # held: the talk may go on
        got["held"] = live.room_end_owed is not None
        live.room.tapped_t, audio["t"] = None, 5000.0      # his START is long past; no talk heard since: ripe
        sent = live.event

        async def event(kind, **detail):
            msg = await sent(kind, **detail)
            if kind == "mode":
                await live.room_end_settle()              # the clock's look, while his START's event goes out
            return msg

        live.event = event
        await live.set_mode("talk", "8", tap="2031-03-07T16:31:00-08:00")
        got["after"] = (live.mode, live.talk_said, live.mode_by, live.room_end_owed)
        got["room modes"] = [e for e in live.session.rows(server.EVENTS) if e.get("kind") == "mode"
                             and e.get("by") == "room"]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["held"] and got["after"] == ("talk", "8", "tap", None) and got["room modes"] == []


def test_a_revived_session_keeps_the_quiet_of_a_tap_that_changed_no_mode(tmp_path, monkeypatch) -> None:
    """Astra on 98e9db7c, item 3: his END while already casual writes no `mode` event, so the quiet it starts is kept
    in session.json (`room_tapped_at`): a revive straight after keeps the rest of the 10 minutes."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_t = lambda: 3000.0
        await live.set_mode("casual", None, tap="2031-03-07T16:17:00-08:00")   # the same mode again
        events = live.session.rows(server.EVENTS)
        got["events"] = [e for e in events if e.get("kind") == "mode"]
        got["on disk"] = "room_tapped_at" in json.loads((live.session.path / "session.json").read_text())
        live.room = rt.Room()                             # revived: the room's memory is gone
        live.room_quiet_from(events, 3000.0)
        got["quiet"] = (live.room.quiet(3000.0), live.room.quiet(3000.0 + 590), live.room.quiet(3000.0 + 610))
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["events"] == [] and got["on disk"]
    assert got["quiet"] == (True, True, False)


def test_a_tap_that_changes_no_mode_still_quiets_the_room_and_drops_a_reopen(tmp_path, monkeypatch) -> None:
    """The verifier of f0f537b8 and Astra (on item 3): his END while the server already says casual (the room's own
    switch reached the phone late) is his word all the same: no reopen or held end goes on after it."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_t = lambda: 1000.0
        for name, talk, tap in (("named END", "7", "2031-03-07T16:17:00-08:00"),
                                ("casual, no talk", None, "2031-03-07T16:18:00-08:00")):
            live.room.closed = rt.Closed(900.0, at(16, 10), 20.0, at(16, 0), "intro", "Juno Marsh", "7", "x")
            live.room_end_owed, live.room.tapped_t = object(), None
            await live.set_mode("casual", talk, tap=tap)
            got[name] = (live.mode, live.room.closed, live.room_end_owed, live.room.quiet(1000.0))
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["named END"] == got["casual, no talk"] == ("casual", None, None, True)


def test_the_next_slots_card_comes_at_its_start_when_a_talk_was_reopened_for_it(tmp_path, monkeypatch) -> None:
    """Astra on 6f109394, item 3, under `offer` (a1): Juno's talk ends early and is closed; Wren starts early inside
    Juno's slot, unintroduced, and is taken for Juno (reopened). Her slot's card comes at its start (16:30), as on
    main, not 10 minutes later, and the models' note stops naming Juno there."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "offer")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    clock = {"now": at(16, 0)}
    monkeypatch.setattr(server.fclock, "now", lambda: clock["now"])
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    reader = Scripted()
    got: dict = {"seen": {}}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = reader, True
        audio = {"t": 0.0}
        live.room_t = lambda: audio["t"]
        for t in range(0, 1900, 10):
            audio["t"], clock["now"] = t, at(16, 0) + dt.timedelta(seconds=t)
            if t == 20:
                text = "Please welcome Juno Marsh."
            elif t == 1300:
                text = "Thank you all so much. [Applause]"
            else:
                text = CHAT if 1300 < t < 1550 else TALK
            reader.now = "conversation" if 1300 <= t < 1550 else "talk"
            live.room_heard(text, t, clock["now"], window=True)
            if live.room.due(t):
                await live.room_read(t)
            if t % 30 == 0:
                await live.talk_signal_look(clock["now"])
            for c in live.session.rows(server.CARDS):
                got["seen"].setdefault(c["id"], (clock["now"], c))
            if t == 1790:
                got["note"] = rt.words(live.room)
        got["room"] = [(e["state"], e["by"]) for e in live.session.rows(server.EVENTS) if e.get("kind") == "room_talk"]
        got["after"] = rt.words(live.room)
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    slot = [when for when, c in got["seen"].values() if (c.get("signal") or {}).get("talk") == "8"]
    assert slot == [at(16, 30)]
    assert got["room"][-2:] == [("talk", rt.RESUMED), ("between", "applause")]
    assert "The Shape of Tides" in got["note"] and "The Shape of Tides" not in got["after"]


def test_a_quiet_changeover_records_the_old_end_at_its_cue_and_offers_only_the_new_talk(tmp_path,
                                                                                         monkeypatch) -> None:
    """The verifier of T1b, K4b, under `offer` with his START on Juno's talk: her applause at 16:27, a changeover too
    quiet to read, Wren introduced at 16:35:15. The record ends Juno's talk at her applause; he is offered Wren's
    ("Now in") and never asked whether he is still in Juno's."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "offer")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    clock = {"now": at(16, 5)}
    monkeypatch.setattr(server.fclock, "now", lambda: clock["now"])
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    audio = {"t": 0.0}
    monkeypatch.setattr(server.Live, "room_t", lambda self: audio["t"])
    reader = Scripted()
    got: dict = {}

    def room_says(t: int) -> str | None:
        if t == 1620:
            return "Thank you all so much. [Applause]"
        if 1620 < t < 2115:
            return "Okay." if t % 120 == 0 else None     # near silence
        return "Please welcome Wren Ito." if t == 2115 else TALK

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = reader, True
        await live.talk_signal_look(at(16, 5))
        await live.set_mode("talk", "7")                   # his START on Juno's talk; the room quiet 10 minutes
        for t in range(610, 2400, 5):
            text = room_says(t)
            if text is None:
                continue
            audio["t"], clock["now"] = t, at(16, 0) + dt.timedelta(seconds=t)
            live.room_heard(text, t, clock["now"], window=True)
            if live.room.due(t) and not 1620 <= t < 2115:   # too quiet to read
                await live.room_read(t)
        got["cards"] = [c["text"] for c in live.session.rows(server.CARDS)
                        if c["text"].startswith(("Still in", "The talk", rt.START_HEAD, rt.NOW_HEAD))]
        got["room"] = [(e["state"], e["by"], e["at"]) for e in live.session.rows(server.EVENTS)
                       if e.get("kind") == rt.EVENT]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["room"][-2:] == [("between", "applause", at(16, 27).isoformat()),
                                ("talk", "intro", at(16, 35, 15).isoformat())]
    assert got["cards"] == ["Now in Paper Batteries? Tap START to move to it."]


def test_a_change_the_room_moved_past_is_never_recorded_after_his_start(tmp_path, monkeypatch) -> None:
    """Astra on 9c4c0baa, item 1: a reopened talk's slot bound queues `between` while the room's worker is busy with
    a read; his START on the next talk is recorded first. The queued end is dropped, never recorded after his START,
    so a revived room says the talk he started."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    clock = {"now": at(16, 28)}
    monkeypatch.setattr(server.fclock, "now", lambda: clock["now"])
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    audio = {"t": 1700.0}
    monkeypatch.setattr(server.Live, "room_t", lambda self: audio["t"])
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        began = at(16, 0, 20).isoformat()
        live.room.restore([{"kind": rt.EVENT, "state": "talk", "at": began, "by": "intro", "talk": "7"},
                           {"kind": rt.EVENT, "state": "between", "at": at(16, 21, 40).isoformat(), "by": "applause"},
                           {"kind": rt.EVENT, "state": "talk", "at": began, "by": rt.RESUMED, "talk": "7"}], 1700)
        live.room.anchor = (1700, at(16, 28, 20))          # Wren, taken for Juno (reopened)
        await live.talk_signal_look(at(16, 28))
        busy: asyncio.Queue = asyncio.Queue()              # the worker is under way with a read: what is queued waits
        live.room_q = busy
        audio["t"], clock["now"] = 1810, at(16, 30, 10)
        await live.talk_signal_look(at(16, 30, 10))       # the slot bound, then the next slot's card
        await live.set_mode("talk", "8")                   # his START on it, before the read returns
        while not busy.empty():
            item = busy.get_nowait()
            if isinstance(item, rt.Change):
                await live.room_act(item)                  # the worker, back from its read
        events = live.session.rows(server.EVENTS)
        got["room"] = [(e["state"], e["by"], e.get("talk")) for e in events if e.get("kind") == rt.EVENT]
        revived = rt.Room()
        revived.restore(events, 0)
        got["revived"] = (revived.state, revived.talk)
        got["mode"] = (live.mode, live.talk_said)
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["room"][-1] == ("talk", "tap", "8") and ("between", "applause", None) not in got["room"]
    assert got["revived"] == ("talk", "8") and got["mode"] == ("talk", "8")


def test_with_on_a_talk_that_goes_on_after_a_revive_in_its_held_end_reopens(tmp_path, monkeypatch) -> None:
    """Astra on 9c4c0baa, item 2: mid-talk applause, the room turns to itself and closes the talk (its end held); the
    server restarts inside the 7 minutes; the talk goes on and reopens, as it would have live, dropping the held end;
    a 9 minute exercise the room reads as conversation then switches nothing."""
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    clock = {"now": at(16, 5)}
    monkeypatch.setattr(server.fclock, "now", lambda: clock["now"])
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    audio = {"t": 0.0}
    monkeypatch.setattr(server.Live, "room_t", lambda self: audio["t"])
    reader = Scripted()
    got: dict = {}

    def room_says(t: int) -> tuple[str, str]:
        if 700 <= t < 1000:                                # mid-talk applause, then the room to itself
            return "conversation", "Thank you, give her a hand. [Applause]" if t == 700 else CHAT
        if 1240 <= t < 1780:                               # a 9 minute exercise
            return "conversation", CHAT
        return "talk", TALK

    async def scenario(hub, client) -> None:
        _, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = reader, True
        await live.talk_signal_look(at(16, 5))
        await live.set_mode("talk", "7")                   # his START; the room quiet 10 minutes
        back = None
        try:
            for t in range(610, 1790, 10):
                audio["t"], clock["now"] = t, at(16, 0) + dt.timedelta(seconds=t)
                if t == 990:                               # a restart inside the 7 minutes
                    got["held"] = live.room_end_owed is not None
                    path = live.session.path
                    await live.finalize(server.SERVER_STOP)
                    stopped = server.Session.open(path)
                    stopped.meta["stopped_at"] = None
                    stopped.write_meta()
                    live = back = hub.revive(stopped)
                    live.room_reader, live.room_reading = reader, True
                    got["revived"] = (live.room_end_owed is not None, live.room.closed is not None)
                reader.now, text = room_says(t)
                live.room_heard(text, t, clock["now"], window=True)
                if live.room.due(t):
                    await live.room_read(t)
            got["cards"] = [c["text"] for c in live.session.rows(server.CARDS) if c["text"].startswith("The talk")]
            got["after"] = (live.mode, live.talk_said, live.mode_by, live.room.state, live.room.by)
        finally:
            if back is not None:
                for task in back.tasks:
                    task.cancel()

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["cards"] == [] and got["after"] == ("talk", "7", "tap", "talk", rt.RESUMED)
    assert got["held"] and got["revived"] == (True, True)


def test_a_room_switch_writes_its_mode_before_closing_proposals(tmp_path, monkeypatch) -> None:
    """Astra on 6f109394, item 1: the room's switch to talk mode closes the open proposals (an event each); his END
    landing while they close is written after the switch, never before, so a revive restores his END."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        closing = live.close_all

        async def his_end_meanwhile(reason: str) -> None:
            await live.set_mode("casual", None, tap="2031-03-07T16:17:00-08:00")
            await closing(reason)

        live.close_all = his_end_meanwhile
        await live.set_mode("talk", None, by="room")
        got["memory"] = (live.mode, live.mode_by)
        got["events"] = [(e["mode"], e.get("by")) for e in live.session.rows(server.EVENTS) if e.get("kind") == "mode"]
        got["revived"] = server.session_mode(live.session)
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["memory"] == ("casual", "tap") and got["revived"] == "casual"
    assert got["events"] == [("talk", "room"), ("casual", None)]


def test_a_revived_session_takes_up_an_end_the_room_held(tmp_path, monkeypatch) -> None:
    """Astra on 6f109394, item 2: under `on` a revive (a deploy) during the 7 minutes an end is held keeps it, from the
    revive: 7 minutes with no talk heard after it switch him to casual. Not when a `mode` event, or a tap of his, came
    after the close."""
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 5))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    audio = {"t": 3000.0}
    monkeypatch.setattr(server.Live, "room_t", lambda self: audio["t"])
    got: dict = {}

    async def scenario(hub, client) -> None:
        _, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        await live.talk_signal_look(at(16, 5))
        await live.set_mode("talk", "7")                   # his START, long before
        await live.event(rt.EVENT, state="talk", at=at(16, 0, 20).isoformat(), by="intro", talk="7")
        await live.event(rt.EVENT, state="between", at=at(16, 21, 40).isoformat(), by="applause")
        path = live.session.path
        await live.finalize(server.SERVER_STOP)            # a deploy inside the 7 minutes; revived as the phone returns
        stopped = server.Session.open(path)
        stopped.meta["stopped_at"] = None
        stopped.write_meta()
        back = hub.revive(stopped)
        try:
            held = back.room_end_owed
            assert held is not None, "the held end was lost at the revive"
            got["held"] = (held[1], held[2])
            events = back.session.rows(server.EVENTS)

            def again(events: list) -> tuple | None:
                back.room_end_owed, back.room = None, rt.Room()
                back.room.restore(events, audio["t"])
                back.room_end_rehold(events, audio["t"])
                return back.room_end_owed

            got["mode since"] = again(events + [{"kind": "mode", "mode": "talk", "talk": "8"}])
            back.meta["room_tapped_at"] = at(16, 22).isoformat()
            got["tapped since"] = again(events)
            del back.meta["room_tapped_at"]
            close = [e for e in events if e.get("kind") == rt.EVENT][-1]
            decided = [{**e, "decided_at": at(16, 23).isoformat()} if e is close else e for e in events]
            back.meta["room_tapped_at"] = at(16, 22).isoformat()   # a same-talk START between the cue and the read
            got["tapped before decided"] = again(decided) is not None   # that decided it: held, as live (094a03fc, 3)
            back.meta["room_tapped_at"] = at(16, 24).isoformat()
            got["tapped after decided"] = again(decided)
            del back.meta["room_tapped_at"]
            got["bound"] = again([{**e, "bound": True} if e is close else e for e in events])   # no clock (-16, -18)
            got["intro since"] = again(events + [{"kind": rt.EVENT, "state": "between", "by": "intro",
                                                  "at": at(16, 23).isoformat(), "record_only": True}]) is not None
            # A changeover's end (K4b), its new talk's event lost to a restart between the two: live acted on none
            # of it, so nothing is held (Astra on 97821f90, item 3).
            got["changeover cut"] = again([{**e, "record_only": True} if e is close else e for e in events])
            got["again"] = again(events) is not None
            audio["t"] = 3000.0 + 400
            await back.room_end_settle()
            got["at 400"] = back.mode
            audio["t"] = 3000.0 + 430
            await back.room_end_settle()
            got["at 430"] = (back.mode, back.mode_by)
            got["card"] = [c["text"] for c in back.session.rows(server.CARDS) if c["text"].startswith("The talk")]
        finally:
            for task in back.tasks:
                task.cancel()

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["held"] == ("7", 3000.0)
    assert got["at 400"] == "talk" and got["at 430"] == ("casual", "room")
    assert got["card"] == ["The talk has ended: The Shape of Tides. Talk mode is off."]
    assert got["changeover cut"] is None
    assert got["tapped before decided"] and got["tapped after decided"] is None
    assert got["mode since"] is None and got["tapped since"] is None and got["again"]
    assert got["bound"] is not None and got["intro since"]          # held for a real end only (-18)
    assert got["bound"][0].bound and got["bound"][2] is None


def test_a_revived_session_keeps_the_real_end_heard_after_the_bound(tmp_path, monkeypatch) -> None:
    """Astra on 094a03fc, item 2: the slot bound's end at 16:30, the talk's closing applause at 16:35 (kept in
    session.json), a restart at 16:36. The revive holds the end from the applause, taken as heard at the revive: 7
    minutes with no talk then switch him. With no real end kept, the revive holds it for one and switches nothing."""
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 5))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    audio = {"t": 3000.0}
    monkeypatch.setattr(server.Live, "room_t", lambda self: audio["t"])
    got: dict = {}

    async def revived(hub, client, kept: str | None) -> tuple:
        _, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        await live.talk_signal_look(at(16, 5))
        await live.set_mode("talk", "7")                   # his START, long before
        await live.event(rt.EVENT, state="talk", at=at(16, 0, 20).isoformat(), by="intro", talk="7")
        await live.event(rt.EVENT, state="between", at=at(16, 30).isoformat(), by="applause", bound=True)
        if kept is not None:
            live.meta["room_bound_end_at"] = kept
        path = live.session.path
        await live.finalize(server.SERVER_STOP)            # a restart at 16:36; revived as the phone returns
        stopped = server.Session.open(path)
        stopped.meta["stopped_at"] = None
        stopped.write_meta()
        audio["t"] = 3000.0
        back = hub.revive(stopped)
        try:
            back.room.tapped_t = None                      # his START was long before (its event's time is now's)
            held = back.room_end_owed
            audio["t"] = 3000.0 + 430
            await back.room_end_settle()
            return (held is not None and held[0].bound, back.room.bound_end_t, back.mode, back.mode_by)
        finally:
            for task in back.tasks:
                task.cancel()

    async def scenario(hub, client) -> None:
        got["kept"] = await revived(hub, client, at(16, 35).isoformat())
        got["none"] = await revived(hub, client, None)

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["kept"] == (True, 3000.0, "casual", "room")
    assert got["none"] == (True, None, "talk", "tap")


def test_with_on_a_same_talk_start_while_a_close_goes_out_drops_that_close(tmp_path, monkeypatch) -> None:
    """Astra on dd83abe9: the room closes his talk on applause and conversation; while that close's event goes out,
    his START of the same talk lands (it changes no mode). His word wins: the close stays on record but is never
    owed, so the first look after his quiet switches nothing."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 5))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    reader = Scripted()
    got: dict = {"tapped": []}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = reader, True
        audio = {"t": 0.0}
        live.room_t = lambda: audio["t"]
        await live.talk_signal_look(at(16, 5))
        await next_of(phone, "card", None, kind="notice")
        await live.set_mode("talk", "7")                   # his START
        publish = live.publish

        async def slow(msg: dict) -> None:
            if msg.get("kind") == rt.EVENT and msg.get("state") == "between" and not got["tapped"]:
                got["tapped"].append(audio["t"])
                await live.set_mode("talk", "7")           # his START of the same talk lands meanwhile
            await publish(msg)

        live.publish = slow
        for t in range(610, 2300, 10):
            audio["t"] = t
            reader.now = "talk" if t < 700 else "conversation"
            text = TALK if t < 700 else APPLAUSE if t == 700 else CHAT
            live.room_heard(text, t, at(16, 0) + dt.timedelta(seconds=t), window=True)
            if live.room.due(t):
                await live.room_read(t)
            if t % 60 == 0:
                await live.room_look()
        got["room"] = [(e["state"], e["by"]) for e in live.session.rows(server.EVENTS) if e.get("kind") == rt.EVENT]
        got["cards"] = [c["text"] for c in live.session.rows(server.CARDS) if c["text"].startswith("The talk")]
        got["after"] = (live.mode, live.talk_said, live.mode_by, live.room_owed, live.room_end_owed)
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["tapped"] and got["room"][-1] == ("between", "applause")     # the close is on record
    assert got["after"] == ("talk", "7", "tap", None, None) and got["cards"] == []


def test_with_on_a_tap_that_changes_nothing_while_a_start_goes_out_still_offers_it_after_the_quiet(tmp_path,
                                                                                                   monkeypatch) -> None:
    """The verifier of a86d4d4c, R22g: his START on Juno's talk; Wren is introduced and her talk begins; while that
    start's event goes out, his START of Juno's talk again (it changes no mode, so the room still says Wren's). Only
    an end is dropped for a tap that came after it: the start is owed in his quiet and offered ("Now in") after it."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 25))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    got: dict = {"tapped": []}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = Scripted(), True
        audio = {"t": 0.0}
        live.room_t = lambda: audio["t"]
        await live.talk_signal_look(at(16, 25))
        await next_of(phone, "card", None, kind="notice")   # Juno's slot
        await live.set_mode("talk", "7")                   # his START, at 0 s
        publish = live.publish

        async def slow(msg: dict) -> None:
            if msg.get("kind") == rt.EVENT and msg.get("state") == "talk" and msg.get("talk") == "8" \
                    and not got["tapped"]:
                got["tapped"].append(audio["t"])
                await live.set_mode("talk", "7")           # his START of Juno's talk again, meanwhile
            await publish(msg)

        live.publish = slow
        lines = [(700, "Thank you all so much. [Applause]"), (730, "Please welcome Wren Ito.")]
        for t, text in lines + [(t, TALK) for t in range(740, 1700, 10)]:
            audio["t"] = t
            live.room_heard(text, t, at(16, 25) + dt.timedelta(seconds=t), window=True)
            if live.room.due(t):
                await live.room_read(t)
            if t % 60 == 0:
                await live.room_look()
        got["cards"] = [c["text"] for c in live.session.rows(server.CARDS)
                        if c["text"].startswith((rt.START_HEAD, rt.NOW_HEAD))]
        got["room"] = [(e["state"], e["by"], e.get("talk")) for e in live.session.rows(server.EVENTS)
                       if e.get("kind") == rt.EVENT]
        got["after"] = (live.mode, live.talk_said, live.mode_by, live.room_owed)
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["cards"] == ["Now in Paper Batteries? Tap START to move to it."]
    assert got["tapped"] and got["room"][-1] == ("talk", "intro", "8")
    assert got["after"] == ("talk", "7", "tap", None)      # offered, never switched: his talk is in force


def test_with_on_a_talk_begun_on_reads_alone_is_recorded_and_moves_nothing(tmp_path, monkeypatch) -> None:
    """(T1-24) Under `on`, his START on Juno's talk; the room closes it on applause at 16:28 and holds that end;
    after her slot, Wren's talk begins with no introduction heard. Her talk is on record from the first of its reads
    (`talk` by `read`, named, `record_only`) with no card; the room's own word stays the close, his talk mode stays,
    and the end held for Juno's talk is still held (no START lapses, no held slot is capped)."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 0))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    reader = Scripted()
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = reader, True
        audio = {"t": 0.0}
        live.room_t = lambda: audio["t"]
        await live.talk_signal_look(at(16, 0))
        await next_of(phone, "card", None, kind="notice")   # Juno's slot
        await live.set_mode("talk", "7")                   # his START, at 16:00
        for t in range(610, 2400, 10):
            audio["t"] = t
            reader.now = "conversation" if 1680 <= t < 1930 else "talk"
            text = APPLAUSE if t == 1680 else CHAT if 1680 < t < 1930 else TALK
            live.room_heard(text, t, at(16, 0) + dt.timedelta(seconds=t), window=True)
            if live.room.due(t):
                await live.room_read(t)
            if t % 60 == 0:
                await live.room_look()
        got["room"] = [(e["state"], e["by"], e.get("talk"), e.get("record_only"), e["at"])
                       for e in live.session.rows(server.EVENTS) if e.get("kind") == rt.EVENT]
        got["cards"] = [c["text"] for c in live.session.rows(server.CARDS) if rt.is_card(c["text"])]
        got["after"] = (live.mode, live.talk_said, live.mode_by, live.room.state)
        got["held"] = live.room_end_owed[1] if live.room_end_owed is not None else None
        got["starts"] = [c.by for c in live.room_starts]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    began = [r for r in got["room"] if r[1] == "read" and r[0] == "talk"]
    assert began == [("talk", "read", "8", True, at(16, 31, 10).isoformat())]
    assert got["room"][-2][:2] == ("between", "applause") and got["cards"] == []
    assert got["held"] == "7" and got["starts"] == []
    assert got["after"] == ("talk", "7", "tap", "between")


def test_a_revived_hold_that_comes_due_in_his_quiet_switches_once_it_has_passed(tmp_path, monkeypatch) -> None:
    """Astra on 78dbb77d, item 1: applause, a START of the same talk, the read that closed it, a restart. The end is
    held again from the revive and comes due while his tap's quiet still holds: it is kept, and switches him at the
    first look after the quiet, as live offers an end the quiet owed."""
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 5))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    audio = {"t": 3000.0}
    monkeypatch.setattr(server.Live, "room_t", lambda self: audio["t"])
    got: dict = {}

    async def scenario(hub, client) -> None:
        _, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        await live.talk_signal_look(at(16, 5))
        await live.set_mode("talk", "7")
        await live.event(rt.EVENT, state="talk", at=at(16, 0, 20).isoformat(), by="intro", talk="7")
        await live.event(rt.EVENT, state="between", at=at(16, 10).isoformat(), by="applause",
                         decided_at=at(16, 13).isoformat())
        live.meta["room_tapped_at"] = at(16, 11, 10).isoformat()   # his START of the same talk, before the close
        path = live.session.path
        await live.finalize(server.SERVER_STOP)            # a restart at 16:13:10
        stopped = server.Session.open(path)
        stopped.meta["stopped_at"] = None
        stopped.write_meta()
        back = hub.revive(stopped)
        try:
            got["held"] = back.room_end_owed is not None
            back.room.tapped_t = 3000.0 - 120              # his quiet runs to 3480, after the hold comes due (3421)
            for t in (3430, 3470):
                audio["t"] = float(t)
                await back.room_end_settle()
            got["in quiet"] = (back.mode, back.room_end_owed is not None)
            audio["t"] = 3490.0
            await back.room_end_settle()
            got["after"] = (back.mode, back.mode_by)
        finally:
            for task in back.tasks:
                task.cancel()

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["held"] and got["in quiet"] == ("talk", True)
    assert got["after"] == ("casual", "room")


def test_with_on_an_end_heard_by_reads_alone_only_asks(tmp_path, monkeypatch) -> None:
    """A panel or a discussion reads as conversation: ten reads of it with no applause or thanks end the room's talk,
    but under `on` they only ask "Still in", and his talk mode stays."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 25))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    reader = Scripted()
    reader.now = "conversation"
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = reader, True
        audio = {"t": 0.0}
        live.room_t = lambda: audio["t"]
        await live.talk_signal_look(at(16, 25))
        await next_of(phone, "card", None, kind="notice")   # the slot's own card
        await live.set_mode("talk", "7")                   # his START on it, at 0 s
        for t in range(int(rt.QUIET_S), int(rt.QUIET_S + rt.SURE_S) + 60 * (rt.DRIFT_READS + 2), 10):
            audio["t"] = t
            live.room_heard(CHAT, t, at(16, 25) + dt.timedelta(seconds=t), window=True)
            if live.room.due(t):
                await live.room_read(t)
        got["still"] = await next_of(phone, "card", None, kind="notice")
        got["after"] = (live.room.state, live.mode, live.talk_said, live.mode_by)
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["still"]["text"] == "Still in The Shape of Tides? Tap END when it's over."
    assert got["after"] == ("between", "talk", "7", "tap")


def test_with_on_a_talk_begun_on_applause_alone_and_ended_by_reads_only_asks(tmp_path, monkeypatch) -> None:
    """(T1-29) The room switched him into a talk it began on applause alone, and only conversation is read after it,
    through `DRIFT_READS` reads and `PENDING_S` more. Its end by reads only asks "Still in", as every end by reads
    does: a panel, an exercise or a long Q&A may read as conversation (the verifier of adccd57f, X1, X3 and X11, on
    a switch that took it back). Day two's room-3 is gone at its start instead (`_APPLAUSE`)."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 25))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    reader = Scripted()
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = reader, True
        audio = {"t": 0.0}
        live.room_t = lambda: audio["t"]

        async def hear(t: float, text: str) -> None:
            audio["t"] = t
            live.room_heard(text, t, at(16, 25) + dt.timedelta(seconds=t), window=True)
            if live.room.due(t):
                await live.room_read(t)

        await live.talk_signal_look(at(16, 25))
        await next_of(phone, "card", None, kind="notice")   # the slot's own card
        await hear(20, "[Applause]")
        for t in range(30, 200, 10):
            await hear(t, TALK)
        got["on"] = (live.mode, live.talk_said, live.mode_by)
        reader.now = "conversation"
        for t in range(200, 300 + 60 * rt.DRIFT_READS + int(rt.PENDING_S) + 300, 10):
            await hear(t, CHAT)
        await live.room_look()
        got["after"] = (live.room.state, live.mode, live.talk_said, live.mode_by)
        got["cards"] = [c["text"] for c in live.session.rows(server.CARDS)
                        if c["text"].startswith(("The talk", rt.START_HEAD, rt.NOW_HEAD, "Still in"))]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["on"] == ("talk", "room-1", "room")
    assert got["cards"] == ["A talk has started. Talk mode is on; END undoes it.",
                            "Still in this talk? Tap END when it's over."]
    assert got["after"] == ("between", "talk", "room-1", "room")


def test_one_end_always_returns_to_casual_whoever_started_talk_mode(tmp_path, monkeypatch) -> None:
    """Captain's ruling, Dec 5, 1:16 AM: "Never two ENDs." Under `on`: his NEVER (talk mode naming no talk), then the
    room switches to a talk it heard introduced after the last one's applause, then his END: casual. Under `offer`:
    his NEVER, then his START on a talk's card, then his END: casual, not NEVER again."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: PROGRAMME)
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 25))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    got: dict = {}

    def scenario_for(switch: str):
        async def scenario(hub, client) -> None:
            monkeypatch.setenv(rt.SWITCH, switch)
            phone, sid = await open_session(client, mode="casual")
            live = hub.live[sid]
            live.room_reader, live.room_reading = Scripted(), True
            audio = {"t": 0.0}
            live.room_t = lambda: audio["t"]
            await live.set_mode("talk")                    # the Menu's NEVER, at 0 s
            if switch == "on":
                for t, text in [(700, "Thank you all so much. [Applause]"), (730, "Please welcome Juno Marsh.")] + \
                        [(t, TALK) for t in range(740, 900, 10)]:
                    audio["t"] = t
                    live.room_heard(text, t, at(16, 25) + dt.timedelta(seconds=t), window=True)
                    if live.room.due(t):
                        await live.room_read(t)
                await next_of(phone, "card", None, kind="notice")
            else:
                await live.talk_signal_look(at(16, 25))
                await next_of(phone, "card", None, kind="notice")
                await live.set_mode("talk", "7")           # his START on the slot's card
            got[f"{switch} started"] = (live.mode, live.talk_said)
            await live.set_mode("casual", live.talk_said)   # his one END
            got[f"{switch} ended"] = (live.mode, live.talk_said, live.mode_by)
            got[f"{switch} never"] = [e for e in live.session.rows(server.EVENTS)
                                      if e.get("kind") == "mode" and e.get("never")]
            await phone.send_json({"type": "stop"})
            await next_of(phone, "stopped")
        return scenario

    run(tmp_path / "on", monkeypatch, engines.listener_factory("fake"), scenario_for("on"))
    run(tmp_path / "offer", monkeypatch, engines.listener_factory("fake"), scenario_for("offer"))
    assert got["on started"] == ("talk", "room-1")         # the room named the talk he was in
    assert got["offer started"] == ("talk", "7")
    for switch in ("on", "offer"):
        assert got[f"{switch} ended"] == ("casual", None, "tap") and got[f"{switch} never"] == []


def test_a_session_stopped_in_the_hallway_after_a_talk_naming_none_ends_it_at_the_last_talk_read(tmp_path,
                                                                                                  monkeypatch) -> None:
    """(D3, Astra on fa90e0c8, item 1) The server's own path, under `on`: two talks on and his stage unknown, the
    room's reads begin a talk naming none, for the record only (no card, his mode unmoved); he walks out into the
    hallway and stops a few conversation reads later. The stop ends it at the last read of talk, before the
    hallway."""
    from test_w5_server import next_of
    from test_w8_answers import open_session, run

    from familiar import engines, server

    monkeypatch.setenv(ts.SWITCH, "on")
    monkeypatch.setenv(rt.SWITCH, "on")
    monkeypatch.setattr(server.fprogramme, "current", lambda *a, **k: parallel())
    monkeypatch.setattr(server.fclock, "now", lambda: at(16, 5))
    monkeypatch.setattr(ts, "EVERY_S", 3600.0)             # the test looks itself
    monkeypatch.setattr(ts, "FIRST_S", 3600.0)
    reader = Scripted()
    got: dict = {}

    async def scenario(hub, client) -> None:
        phone, sid = await open_session(client, mode="casual")
        live = hub.live[sid]
        live.room_reader, live.room_reading = reader, True   # the test reads itself
        audio = {"t": 0.0}
        live.room_t = lambda: audio["t"]

        async def hear(t: float, text: str) -> None:
            audio["t"] = t
            live.room_heard(text, t, at(16, 5) + dt.timedelta(seconds=t), window=True)
            if live.room.due(t):
                await live.room_read(t)

        for t in range(10, 400, 10):
            await hear(t, TALK)
        got["begun"] = (live.room.alone, live.room.state, live.mode)
        reader.now = "conversation"
        for t in range(400, 560, 10):
            await hear(t, CHAT)
        got["from"] = live.room.at_of(live.room.talk_read_t).isoformat(timespec="seconds")
        got["cards"] = [c["text"] for c in live.session.rows(server.CARDS)]
        await phone.send_json({"type": "stop"})
        await next_of(phone, "stopped")
        got["events"] = [(e["state"], e["by"], e["at"], e.get("talk"), e.get("record_only"))
                         for e in live.session.rows(server.EVENTS) if e.get("kind") == rt.EVENT]

    run(tmp_path, monkeypatch, engines.listener_factory("fake"), scenario)
    assert got["begun"] == ("", "between", "casual")
    assert not [c for c in got["cards"] if rt.is_card(c)]
    began, ended = got["events"]
    assert (began[0], began[1], began[3], began[4]) == ("talk", "read", None, True)
    assert ended == ("between", "read", got["from"], None, True) and got["from"] < at(16, 11, 40).isoformat()
