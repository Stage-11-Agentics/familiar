"""(w16) The phone's own words: reading a `words` message, and the match that keeps Atlas's later line for the same
words from being decided again (familiar/words.py)."""
import math

from familiar import help as fh
from familiar import words as fw


def test_a_words_message_is_read_or_refused():
    got = fw.read({"text": "  hey   there ", "audio_start": 1, "audio_end": 2.5, "ref": "w-1",
                   "said_at": "2026-12-03T10:00:00.250-08:00"})
    assert got == fw.Words("hey there", 1.0, 2.5, "w-1", got.said) and math.isclose(got.said % 60, 0.25)
    assert fw.read({"text": "hi", "audio_start": 0, "audio_end": 0, "said_at": "10:00"}).said is None   # ignored
    for bad in ({"text": "", "audio_start": 0, "audio_end": 1}, {"text": "hi", "audio_start": 2, "audio_end": 1},
                {"text": "hi", "audio_start": True, "audio_end": 1}, {"text": "hi", "audio_start": 0},
                {"text": "hi", "audio_start": -1, "audio_end": 1}, {"text": "hi", "audio_start": 0, "audio_end": 500},
                {"text": "hi", "audio_start": 0, "audio_end": float("nan")},
                {"text": "hi", "audio_start": 0, "audio_end": 1, "ref": "a b"}, {"text": 3, "audio_start": 0,
                                                                                  "audio_end": 1}):
        assert fw.read(bad) is None, bad


def test_words_alike_as_two_recognizers_write_them():
    assert fw.alike("grigorovich", "gregorovich") and fw.alike("marchetti", "marketti")
    assert fw.alike("session", "sessions") and not fw.alike("the", "they") and not fw.alike("bees", "rows")
    assert fw.overlap(fw.words("Hey Grigorovich, what's the time?"), fw.words("hey gregorovich whats the time")) \
        >= 0.8


def test_cellular_the_phone_first_then_atlas_line_is_seen():
    m = fw.Match()
    m.add(fw.PHONE, "w1", 10.0, 11.0, "Hey Grigorovich.")
    m.add(fw.PHONE, "w2", 11.2, 12.5, "what is the first talk")
    seen = m.seen(fw.ATLAS, 10.1, 12.4, "Hey Gregorovich, what is the first talk?")
    assert [s.id for s in seen] == ["w1", "w2"]
    assert m.seen(fw.ATLAS, 13.0, 15.0, "Something else entirely.") == []   # the phone missed it: new


def test_wifi_atlas_first_then_the_phone_line_is_seen():
    m = fw.Match()
    m.add(fw.ATLAS, "t1", 3.0, 6.0, "She kept bees between the old rows.")
    assert [s.id for s in m.seen(fw.PHONE, 3.1, 4.2, "she kept bees")] == ["t1"]
    assert [s.id for s in m.seen(fw.PHONE, 4.3, 6.0, "between the old rows")] == ["t1"]


def test_the_same_time_with_other_words_is_new():
    m = fw.Match()
    m.add(fw.PHONE, "w1", 0.0, 5.0, "the orchard was planted in spring")
    assert m.seen(fw.ATLAS, 0.0, 5.0, "Thank you for watching, see you next time.") == []


def test_a_line_the_phone_heard_only_in_part_is_decided_whole():
    m = fw.Match()
    m.add(fw.PHONE, "w1", 10.0, 11.0, "hey gregorovich")
    assert m.seen(fw.ATLAS, 10.0, 16.0, "Hey Gregorovich, which talk should I go to after lunch today?") == []


def test_a_seen_line_is_not_decided_so_the_rest_of_the_phones_words_still_are():
    m = fw.Match()
    m.add(fw.PHONE, "w1", 10.0, 11.3, "hey gregorovich what is")
    seen = m.seen(fw.ATLAS, 10.0, 12.5, "Hey Gregorovich, what is the time?")
    m.add(fw.ATLAS, "t1", 10.0, 12.5, "Hey Gregorovich, what is the time?", seen=seen)
    assert [s.id for s in seen] == ["w1"]
    assert m.seen(fw.PHONE, 11.4, 12.5, "the time") == []    # t1 carried nothing to the decide path


def test_claims_reach_the_matched_lines_of_the_other_source():
    m = fw.Match()
    m.add(fw.PHONE, "w1", 0.0, 2.0, "how do I end a session")
    m.add(fw.ATLAS, "t1", 0.0, 2.0, "How do I end a session?", seen=m.seen(fw.ATLAS, 0.0, 2.0,
                                                                         "How do I end a session?"))
    assert [s.id for s in m.claim(["w1"])] == ["t1"] and m.by_id["t1"].mine
    assert m.claim(["w1"]) == []                              # already his
    m.unclaim("t1")
    assert not m.by_id["t1"].mine


def test_ahead_holds_the_rooms_phone_lines_atlas_has_not_carried_yet():
    m = fw.Match()
    m.add(fw.PHONE, "w1", 0.0, 2.0, "she kept bees")
    m.add(fw.PHONE, "w2", 2.1, 4.0, "app question how do I end", mine=True)
    m.add(fw.PHONE, "w3", 4.1, 6.0, "between the old rows")
    assert [s.id for s in m.ahead()] == ["w1", "w3"]          # never his words to the app
    m.add(fw.ATLAS, "t1", 0.0, 2.0, "She kept bees.", seen=m.seen(fw.ATLAS, 0.0, 2.0, "She kept bees."))
    assert [s.id for s in m.ahead()] == ["w3"]                # Atlas's line carries w1 now


def test_a_revived_session_keeps_what_was_decided():
    rows = [{"row": "words", "id": "w1", "text": "she kept bees", "audio_start": 3.0, "audio_end": 4.2,
             "at": "2026-12-03T10:00:01.000-08:00", "taken": True, "mine": False},
            {"row": "words", "id": "w2", "text": "between the old rows", "audio_start": 4.3, "audio_end": 6.0,
             "at": "2026-12-03T10:00:02.000-08:00", "taken": False, "why": "off_record"}]
    m = fw.restore(rows, [], set())
    assert [s.id for s in m.seen(fw.ATLAS, 3.0, 4.3, "She kept bees.")] == ["w1"]
    assert m.seen(fw.ATLAS, 4.3, 6.0, "Between the old rows.") == []   # never taken: Atlas's line decides it
    mine = fw.restore(rows, [], {"w1"})
    assert mine.mine(mine.seen(fw.ATLAS, 3.0, 4.3, "She kept bees."))


# (w16 repair, the Merge Captain's review of a26ef4d: PW1, PW4, PW8, PW9)

def test_a_line_said_before_a_key_neither_fills_its_wait_nor_stands_in_for_the_line_before_it():
    """PW1 (Fable's): the desk goes by when lines were said, whatever order the two sources brought them in."""
    d = fh.Desk()
    d.heard("App question.", "w1", "", 100.0, 1000.0, 100.0)
    actions, mine, _ = d.heard("So the bees pollinate the whole orchard.", "t7", "", 40.0, 1001.0, 40.0)
    assert actions == [] and not mine
    actions, mine, _ = d.heard("How do I end a session?", "w2", "", 103.0, 1003.0, 103.0)
    assert [a.question for a in actions] == ["How do I end a session?"] and mine
    d = fh.Desk()
    d.heard("The cards are too small to read.", "w8", "", 97.0, 1000.0, 97.0)
    d.heard("Thank you all for coming tonight.", "t3", "", 40.0, 1001.0, 40.0)
    actions, _, claimed = d.heard("That's a feedback item.", "w9", "", 100.0, 1002.0, 100.0)
    assert actions[0].words == "The cards are too small to read." and [c["id"] for c in claimed] == ["w8"]
    d = fh.Desk()
    d.heard("My day.", "w1", "", 100.0, 1000.0, 100.0)
    assert d.heard("Thank you all for coming tonight.", "t3", "", 40.0, 1001.0, 40.0)[0] == []
    actions, _, _ = d.heard("Skip the three o'clock.", "w2", "", 102.0, 1002.0, 102.0)
    assert [a.words for a in actions] == ["Skip the three o'clock."]


def test_an_older_key_said_before_a_wait_does_not_end_it():
    d = fh.Desk()
    d.heard("App question.", "w1", "", 100.0, 1000.0, 100.0)
    late, _, _ = d.heard("Mark that.", "t2", "", 40.0, 1001.0, 40.0)     # Atlas's, said a minute before
    assert [type(a).__name__ for a in late] == ["Mark"]                  # his mark, and the question still waits
    actions, _, _ = d.heard("How do I end a session?", "w2", "", 103.0, 1003.0, 103.0)
    assert [a.question for a in actions] == ["How do I end a session?"]


def test_a_line_beside_his_words_to_the_app_is_not_his():
    """PW4 (Astra's): only lines that truly overlap a line carry its words; one 0.3 s after his key is the room's."""
    m = fw.Match()
    m.add(fw.PHONE, "w1", 0.0, 2.0, "app question how do I end a session", mine=True)
    m.add(fw.PHONE, "w2", 2.3, 5.0, "the bees pollinate the whole orchard")
    seen = m.seen(fw.ATLAS, 2.3, 5.0, "The bees pollinate the whole orchard.")
    assert [s.id for s in seen] == ["w2"] and not m.mine(seen)
    m.add(fw.ATLAS, "t2", 2.3, 5.0, "The bees pollinate the whole orchard.", seen=seen)
    assert m.claim(["w1"]) == [] and not m.by_id["t2"].mine


def test_no_words_match_nothing_and_are_no_line():
    assert fw.overlap([], ["bees"]) == 0.0
    assert fw.read({"text": "...", "audio_start": 0, "audio_end": 1}) is None
    m = fw.Match()
    m.add(fw.PHONE, "w1", 0.0, 2.0, "日本語のテキスト")
    assert m.seen(fw.ATLAS, 0.0, 2.0, "日本語のテキスト") == []


def test_a_line_given_back_stays_the_rooms_after_a_restart():
    """PW8: "My day." took it, its read gave it back; a revive keeps it given back."""
    rows = [{"row": "words", "id": "w1", "text": "she kept bees", "audio_start": 3.0, "audio_end": 4.2,
             "at": "2026-12-03T10:00:01.000-08:00", "taken": True, "mine": True}]
    m = fw.restore(rows, [], {"w1"}, given_back={"w1"})
    assert not m.by_id["w1"].mine


def test_an_older_wake_word_said_before_a_wait_does_not_end_it():
    """The merge with W16 Wake: a wake word is a key on the said clock too. Atlas's "Hey Phosphor, ..." from a minute
    before lands after his app question: it is asked, and the app question still waits."""
    d = fh.Desk(wake=True)
    d.heard("App question.", "w1", "", 100.0, 1000.0, 100.0)
    late, _, _ = d.heard("Hey Phosphor, what time is lunch?", "t2", "", 40.0, 1001.0, 40.0)
    assert [type(a).__name__ for a in late] == ["Direct"]
    actions, _, _ = d.heard("How do I end a session?", "w2", "", 103.0, 1003.0, 103.0)
    assert [a.question for a in actions] == ["How do I end a session?"]


def test_a_wake_word_is_a_key_for_the_matching_rule():
    """The merge with W16 Wake: a line the other source already carried is still read when it holds a wake word."""
    assert fh.Desk(wake=True).holds_key("Hey Phosphor, what time is lunch?")
    assert fh.Desk(wake=True).holds_key("The cards are too small, feedback item.")
    assert not fh.Desk(wake=True).holds_key("What time is lunch?")
    assert not fh.Desk(wake=False).holds_key("Hey Phosphor, what time is lunch?")
