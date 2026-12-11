"""(d1, the Captain, Dec 5) Person cards only from names really heard: Atlas's names card as the phone's words for the
same seconds hold them; the names prompt said back on noise and Whisper's stock lines stay in the transcript, marked,
and are neither carded nor read; one heard name makes one card; the speaker on stage is not carded nor anyone again
within the hour unless he rated their card; and no card says someone not coming is here. Every person and word here
is made up."""
import asyncio
import datetime as dt
import json
import time

from test_w16_words_server import run

from familiar import canon as fcanon
from familiar import people as fp
from familiar import programme as fprogramme
from familiar import server
from familiar import words as fw
from familiar.store import Session

PEOPLE = [
    {"slug": "dana-reyes", "name": "Dana Reyes", "one_line": "Builds tide clocks."},
    {"slug": "wren-ito", "name": "Wren Ito", "one_line": "Maps old canals.", "sounds_like": ["Ren"]},
    {"slug": "juno-vale", "name": "Juno Vale", "sounds_like": ["Junie"]},
    {"slug": "juna-hale", "name": "Juna Hale", "sounds_like": ["Junie"]},
    {"slug": "orrin-pike", "name": "Orrin Pike", "one_line": "Grows lichens on glass.", "status": "not coming"},
    {"slug": "mara-lund", "name": "Mara Lund", "talks": [{"date": "2026-12-05", "start": "10:00",
                                                         "time": "10:00–10:30 AM", "stage": "Stage 1",
                                                         "title": "Slow rivers"}]},
]
PROMPT = ["Dana Reyes", "Wren Ito", "Mara Lund"]
BEFORE_TALK, IN_TALK, AFTER_TALK = "2026-12-05T09:00:00-08:00", "2026-12-05T10:10:00-08:00", "2026-12-05T11:00:00-08:00"


def people_run(tmp_path, monkeypatch, scenario, clock=BEFORE_TALK):
    folder = tmp_path / "people"
    folder.mkdir(exist_ok=True)
    (folder / "people.json").write_text(json.dumps({"people": PEOPLE}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(folder / "people.json"))
    monkeypatch.delenv("FAMILIAR_SCHEDULE", raising=False)
    monkeypatch.setenv("FAMILIAR_CLOCK", clock)
    return run(tmp_path, monkeypatch, scenario)


def cards(s, kind="person"):
    return [c for c in s.rows("cards.jsonl") if c.get("kind") == kind]


def carded(s):
    return [(c["person"]["slug"], c["heard"]) for c in cards(s)]


# --- the pieces ------------------------------------------------------------------------------------------------------

def test_echo_reads_the_prompt_said_back_never_a_sentence():
    assert fw.echo("Dana Reyes, Wren Ito.", PROMPT) == ["dana", "reyes", "wren", "ito"]          # two names
    assert fw.echo("Wren Ito, Wren Ito, Wren Ito,", PROMPT) == ["wren", "ito"] * 3               # one, again and again
    assert fw.echo("Mara Lund, okay.", PROMPT) == ["mara", "lund"]                               # and a stray word
    assert fw.echo("I met Dana Reyes at the dock.", PROMPT) == []                                # a sentence
    assert fw.echo("Dana.", PROMPT) == [] and fw.echo("Dana Reyes, Wren Ito.", []) == []         # one word; no prompt


def test_what_the_phone_heard_holds_a_name_within_three_seconds():
    heard = fw.Heard()
    assert not heard.live(1000.0) and not heard.caught(5.0)
    heard.add(10.0, 13.0, "we met dana at the dock", 1000.0)
    heard.add(14.0, 15.0, "ask reyez later", 1001.0)
    assert heard.live(1001.0 + fw.LIVE_S) and not heard.live(1001.0 + fw.LIVE_S + 1)
    assert heard.caught(15.9) and not heard.caught(16.1)                                         # within CAUGHT_S
    assert heard.holds(15.9, 16.0, {"dana"}) and not heard.holds(18.1, 19.0, {"dana"})          # MARGIN_S each side
    assert heard.holds(14.0, 15.0, {"reyes"}) and not heard.holds(10.0, 13.0, {"wren", "ito"})  # a letter off
    at = dt.datetime.fromtimestamp(1000.0).astimezone().isoformat()
    again = fw.Heard.restore([{"row": "words", "id": "w1", "text": "we met dana", "audio_start": 1.0,
                               "audio_end": 2.0, "at": at},
                              {"row": "words", "id": "w2", "why": "off_record", "audio_start": 3.0, "audio_end": 4.0},
                              {"row": "seen", "line": "t1", "words": ["w1"]}])
    assert again.lines == [(1.0, 2.0, ["we", "met", "dana"])] and again.reach == 2.0 and again.came == 1000.0


def test_seconds_whose_phone_words_were_let_go_are_not_judged():
    heard = fw.Heard(keep=2)
    heard.add(10.0, 12.0, "wren ito", 1000.0)
    assert heard.judges(10.0, 1000.0) and heard.floor is None
    heard.add(20.0, 22.0, "the tide", 1000.0)
    heard.add(30.0, 32.0, "the bell", 1000.0)                      # the first line let go
    assert heard.floor == 12.0 and not heard.judges(10.0, 1000.0) and not heard.judges(14.9, 1000.0)
    assert heard.judges(15.0, 1000.0) and not heard.judges(15.0, 1000.0 + fw.LIVE_S + 1)


def test_forms_and_places():
    assert fp.forms({"name": "Dana W. Reyes", "sounds_like": ["Donna Ray"]}, "Dana Rayes") == {
        "dana", "reyes", "donna", "ray", "rayes"}
    ppl = fp.People(PEOPLE)
    places = ppl.named_places("I met Junie and Wren Ito today.", cards=True)
    assert [[p["slug"] for p, _, _ in place] for place in places] == [["juno-vale", "juna-hale"], ["wren-ito"]]
    assert [h for place in places for h in place] == ppl.named_as("I met Junie and Wren Ito today.", cards=True)


def test_a_name_is_heard_one_letter_off_from_four_letters():
    assert fw.name_alike("orrin", "orin") and fw.name_alike("dana", "dena") and fw.name_alike("reyes", "reyez")
    assert not fw.name_alike("bo", "bowie") and not fw.name_alike("ito", "eto") and not fw.name_alike("dana", "diane")
    assert not fw.alike("orrin", "orin") and not fw.alike("dana", "dena")      # two lines are matched as before
    heard = fw.Heard()
    heard.add(10.0, 13.0, "we met orin at the dock", 1000.0)
    assert heard.holds(10.0, 13.0, {"orrin", "pike"})


def test_the_same_person_again_after_an_hour_or_ten_minutes_once_he_rated_their_card():
    r = fp.Recall(fp.REPEAT_S)
    r.note("dana", "mentioned", 0)
    r.shown("dana", "c1")
    assert not r.due("dana", "mentioned", 601) and r.due("dana", "mentioned", 3600)
    r.engage("c1")
    assert r.due("dana", "mentioned", 600)
    r.note("dana", "mentioned", 700)
    r.shown("dana", "c2")                                          # a newer card he has not rated
    assert not r.due("dana", "mentioned", 1400) and r.due("dana", "mentioned", 4300)
    plain = fp.Recall()                                            # `familiar listen` keeps its 10 minutes
    plain.note("x", "mentioned", 0)
    assert plain.due("x", "mentioned", 600)


def test_the_recall_and_his_ratings_survive_a_restart():
    now = dt.datetime.now().astimezone()
    ago = lambda minutes: (now - dt.timedelta(minutes=minutes)).isoformat(timespec="milliseconds")  # noqa: E731
    rows = [{"id": "c1", "kind": "person", "person": {"slug": "dana-reyes"}, "heard": "mentioned",
             "emitted_at": ago(30)},
            {"id": "c2", "kind": "notice", "people": [{"slug": "juno-vale"}, {"slug": "juna-hale"}],
             "emitted_at": ago(5)},
            {"id": "c3", "kind": "notice", "text": "Talk starting", "emitted_at": ago(1)}]
    r, t = fp.Recall.from_cards(rows, repeat_s=fp.REPEAT_S), now.timestamp()
    assert not r.due("dana-reyes", "mentioned", t)                                  # 30 minutes: inside the hour
    assert not r.due(fp.tie_key(["juno-vale", "juna-hale"]), "mentioned", t)
    assert r.due("juno-vale", "mentioned", t) and r.due("juna-hale", "mentioned", t)   # each still cards by name
    events = [{"kind": "react", "target_id": "c1", "verdict": "like"},
              {"kind": "react", "target_id": "c2", "verdict": "dismiss"},
              {"kind": "say", "text": "who is she?", "about": {"id": "c9", "kind": "person", "text": ""}}]
    r.engaged |= server.engaged_cards(events)
    assert r.engaged == {"c1", "c9"} and r.due("dana-reyes", "mentioned", t)


def test_a_card_never_says_someone_not_coming_is_here():
    ppl = fp.People(PEOPLE)
    assert ppl.not_here("Pike's glass lichens fit this. Pike is here.") == "Pike's glass lichens fit this."
    assert ppl.not_here("Orrin Pike grows lichens. He's on the attendee list.") == "Orrin Pike grows lichens."
    assert ppl.not_here("Orrin Pike is here today.") == ""
    assert ppl.not_here("Ask Orrin Pike about lichens.") == "Ask Orrin Pike about lichens."   # no claim
    assert ppl.not_here("Dana Reyes is here.") == "Dana Reyes is here."                       # she is coming
    assert ppl.not_here("The pike in the pond is here.") == "The pike in the pond is here."   # not his name


def test_the_frame_tells_the_model_who_is_not_coming():
    room = fcanon.room(fp.People(PEOPLE), "the Harbour Fair")
    assert f"\n- Orrin Pike: Grows lichens on glass. {fcanon.NOT_COMING_NOTE}\n" in room
    assert "\n- Dana Reyes: Builds tide clocks.\n" in room
    assert "A person marked NOT COMING is not at the event: never write that they are here" in room
    assert "(one card naming both, when it could be either)" in room
    assert "NOT COMING" not in fcanon.room(fp.People(PEOPLE[:2]), "the Harbour Fair")


def test_a_stock_line_is_one_that_is_nothing_else():
    for stock in ("Thanks for watching!", "Thank you so much for watching, everyone.", "Don't forget to subscribe!",
                  "Hello everybody, welcome to the video.", "Subtitles by the Example.org community",
                  "This video was made possible by the support of",
                  "Okay. Like and subscribe. See you in the next video.", "Untertitel im Auftrag des Beispiels"):
        assert fw.stock(stock), stock
    for kept in ("Please subscribe to our mailing list for the slides.",       # the Merge Captain's two (Astra 3)
                 "We use captions by a neural network to make talks accessible.",
                 "Hello everybody, welcome to the video. The canal opens at nine.",  # a stock line and more
                 "Captions by a neural network make talks accessible.", "We watched the video together.",
                 "Thank you for coming, everyone.", "Welcome to the fair.", "Thank you for watching the canal.", "",
                 "..."):
        assert not fw.stock(kept), kept


# --- in the server ---------------------------------------------------------------------------------------------------

def test_atlas_names_card_only_as_the_phone_heard_them(tmp_path, monkeypatch):
    async def scenario(s):
        await s.phone("we met dana at the dock", 10.0, 13.0)
        await s.atlas("We met Dana Reyes at the dock.", 10.0, 13.0)          # the phone holds "dana": her card
        await s.phone("the tide was high", 20.0, 23.0)
        await s.phone("and then we left", 23.5, 26.0)
        await s.atlas("Wren Ito, the tide was high.", 20.0, 23.0)            # heard past it, and no Wren: none
    s = people_run(tmp_path, monkeypatch, scenario)
    assert carded(s) == [("dana-reyes", "mentioned")]


def test_with_no_phone_words_atlas_names_card_as_before(tmp_path, monkeypatch):
    async def scenario(s):
        await s.atlas("We met Wren Ito at noon.", 1.0, 3.0)
    assert carded(people_run(tmp_path, monkeypatch, scenario)) == [("wren-ito", "mentioned")]


def test_a_short_name_the_phone_wrote_a_letter_off_still_cards(tmp_path, monkeypatch):
    async def scenario(s):
        await s.phone("we met dena at the dock", 10.0, 13.0)
        await s.atlas("We met Dana Reyes at the dock.", 10.0, 13.0)
    assert carded(people_run(tmp_path, monkeypatch, scenario)) == [("dana-reyes", "mentioned")]


def test_when_the_phones_words_stall_a_waiting_name_cards_as_before(tmp_path, monkeypatch):
    monkeypatch.setattr(fw, "WAIT_S", 0.3)

    async def scenario(s):
        await s.phone("good morning", 0.0, 2.0)
        await s.atlas("So Wren Ito joined us there.", 5.0, 9.0)               # the phone is behind: it waits
        s.waited = carded(s)
        await asyncio.sleep(1.2)                                             # no phone line comes: the timer
    s = people_run(tmp_path, monkeypatch, scenario)
    assert s.waited == [] and carded(s) == [("wren-ito", "mentioned")] and s.live.unheard == []


def test_a_name_waits_for_the_phone_when_it_is_behind(tmp_path, monkeypatch):
    async def scenario(s):
        await s.phone("good morning", 0.0, 2.0)
        await s.atlas("So Wren Ito joined us there.", 5.0, 9.0)               # the phone is behind: it waits
        s.waited = carded(s)
        await s.phone("so wren joined us there", 5.2, 9.0)                   # its words hold him: his card now
        await s.atlas("Then Dana Reyes spoke.", 12.0, 15.0)
        await s.phone("then the bell rang", 12.1, 15.0)                      # past it without her: none
    s = people_run(tmp_path, monkeypatch, scenario)
    assert s.waited == [] and carded(s) == [("wren-ito", "mentioned")] and s.live.unheard == []


def test_the_names_prompt_said_back_is_kept_marked_and_never_read(tmp_path, monkeypatch):
    async def scenario(s):
        s.live.names_prompt = PROMPT
        await s.phone("the room is loud tonight", 30.0, 33.0)
        await s.phone("okay", 36.0, 37.0)
        await s.atlas("Dana Reyes, Wren Ito, Dana Reyes.", 33.5, 35.5)        # the phone heard none of it: an echo
        await s.phone("mara lund really", 40.0, 42.0)
        await s.atlas("Mara Lund, really.", 40.0, 42.0)                      # the phone heard her: a line, a card
    s = people_run(tmp_path, monkeypatch, scenario)
    rows = s.rows("transcript.jsonl")                                        # every line kept, word for word
    assert [(r["text"], r.get("echo")) for r in rows] == [("Dana Reyes, Wren Ito, Dana Reyes.", True),
                                                          ("Mara Lund, really.", None)]
    assert [m.get("echo") for m in s.live.history if m["type"] == "transcript"] == [True, None]   # the phone's too
    assert carded(s) == [("mara-lund", "mentioned")]
    assert not any("Dana" in (t or "") for t in s.heard())                   # the listener never read it
    assert rows[0]["id"] in s.live.not_room and rows[0]["id"] not in s.left_out()


def test_without_the_phone_the_names_prompt_said_back_is_read_as_before(tmp_path, monkeypatch):
    async def scenario(s):
        s.live.names_prompt = PROMPT
        await s.atlas("Dana Reyes, Wren Ito.", 1.0, 3.0)
    s = people_run(tmp_path, monkeypatch, scenario)
    assert [(r["text"], r.get("echo")) for r in s.rows("transcript.jsonl")] == [("Dana Reyes, Wren Ito.", None)]


def test_a_name_the_phone_heard_by_its_sounds_like_is_no_echo(tmp_path, monkeypatch):
    async def scenario(s):                                                   # the Merge Captain's Astra 1
        s.live.names_prompt = PROMPT
        await s.phone("ren e toe spoke", 10.0, 12.0)
        await s.atlas("Wren Ito spoke.", 10.0, 12.0)
    s = people_run(tmp_path, monkeypatch, scenario)
    assert [(r["text"], r.get("echo")) for r in s.rows("transcript.jsonl")] == [("Wren Ito spoke.", None)]
    assert carded(s) == [("wren-ito", "mentioned")] and any("Wren Ito" in (t or "") for t in s.heard())


def test_a_line_whose_phone_words_were_let_go_is_read_as_before(tmp_path, monkeypatch):
    async def scenario(s):                                                   # the Merge Captain's Astra 2
        s.live.names_prompt = PROMPT
        s.live.heard = fw.Heard(keep=2)
        await s.phone("wren ito", 10.0, 12.0)
        await s.phone("the tide is in", 20.0, 22.0)
        await s.phone("the bell rang", 30.0, 32.0)                           # its words for 10 to 12 s let go
        await s.atlas("Wren Ito.", 10.0, 12.0)                               # Atlas's line for them, late
    s = people_run(tmp_path, monkeypatch, scenario)
    assert [(r["text"], r.get("echo")) for r in s.rows("transcript.jsonl")] == [("Wren Ito.", None)]
    assert carded(s) == [("wren-ito", "mentioned")]


def test_a_stock_line_is_kept_marked_and_never_read(tmp_path, monkeypatch):
    async def scenario(s):
        await s.atlas("Thanks for watching, Dana Reyes!", 1.0, 3.0)          # a stock line and a name: read
        await s.atlas("Thank you for watching!", 5.0, 6.0)                   # nothing else: kept, marked
        await s.atlas("Please subscribe to our mailing list for the slides.", 7.0, 10.0)
    s = people_run(tmp_path, monkeypatch, scenario)
    rows = s.rows("transcript.jsonl")
    assert [(r["text"], r.get("stock")) for r in rows] == [
        ("Thanks for watching, Dana Reyes!", None), ("Thank you for watching!", True),
        ("Please subscribe to our mailing list for the slides.", None)]
    assert [m.get("stock") for m in s.live.history if m["type"] == "transcript"] == [None, True, None]
    assert s.heard() == ["Thanks for watching, Dana Reyes!", "Please subscribe to our mailing list for the slides."]
    assert carded(s) == [("dana-reyes", "mentioned")]


def test_a_revived_session_leaves_the_marked_lines_out(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    s = Session.create("personal", "gregorovich", "private", "file")
    at = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
    for i, (text, mark) in enumerate([("Thanks for watching!", {"stock": True}),
                                      ("Dana Reyes, Wren Ito.", {"echo": True}), ("The tide is in.", {})]):
        s.append("transcript.jsonl", {"type": "transcript", "id": f"t{i + 1}", "text": text, "audio_start": 2.0 * i,
                                      "audio_end": 2.0 * i + 1, "final": True, "emitted_at": at, **mark})

    async def scenario():
        live = server.Hub(None, None).revive(s)
        try:
            return live.not_room, [x.id for x in live.match.lines[fw.ATLAS]]
        finally:
            for t in live.tasks:
                t.cancel()

    not_room, matched = asyncio.run(scenario())
    assert {"t1", "t2"} <= not_room and "t3" not in not_room and matched == ["t3"]


def test_one_heard_name_is_one_card(tmp_path, monkeypatch):
    async def scenario(s):
        await s.phone("I met Junie today.", 1.0, 3.0)                        # either of two: one notice, both named
        await s.phone("Juna Hale told me so.", 5.0, 7.0)                     # named in full: her card
        await s.phone("I saw Junie again.", 9.0, 11.0)                       # Juna, named lately: carded already
    s = people_run(tmp_path, monkeypatch, scenario)
    (notice,) = [c for c in cards(s, "notice") if c.get("people")]
    assert notice["text"] == 'Heard "Junie": Juno Vale or Juna Hale.' and notice["heard_as"] == "Junie"
    assert [p["slug"] for p in notice["people"]] == ["juno-vale", "juna-hale"]
    assert carded(s) == [("juna-hale", "mentioned")]


def test_a_tie_takes_the_one_named_lately(tmp_path, monkeypatch):
    async def scenario(s):
        ppl = s.live.people
        (place,) = ppl.named_places("I met Junie today.", cards=True)
        await s.live.card_place(place, {"juno-vale": dt.datetime.now().timestamp() - 60})
    s = people_run(tmp_path, monkeypatch, scenario)
    assert carded(s) == [("juno-vale", "mentioned")] and cards(s, "notice") == []


def test_the_speaker_on_stage_is_not_carded(tmp_path, monkeypatch):
    async def scenario(s):
        await s.phone("Thank you, Mara Lund.", 1.0, 3.0)                     # her talk is on
        monkeypatch.setenv("FAMILIAR_CLOCK", AFTER_TALK)
        s.live.mode, s.live.talk_said = "talk", fprogramme.current().items[0].id
        await s.phone("Mara Lund, thanks again.", 5.0, 7.0)                  # over by the clock, his START holds
        s.live.mode, s.live.talk_said = "casual", None
        await s.phone("Mara Lund will be at lunch.", 9.0, 11.0)
    s = people_run(tmp_path, monkeypatch, scenario, clock=IN_TALK)
    assert carded(s) == [("mara-lund", "mentioned")] and not [c for c in cards(s, "notice") if c.get("people")]


def test_a_rated_card_brings_its_person_back_after_ten_minutes(tmp_path, monkeypatch):
    async def scenario(s):
        await s.phone("Dana Reyes is at the dock.", 1.0, 3.0)
        s.live.recall.last["dana-reyes"] -= 700                              # eleven minutes ago
        await s.phone("Dana Reyes again.", 5.0, 7.0)                         # inside the hour: none
        (card,) = cards(s)
        await s.live.react(None, card["id"], "like", None)
        await s.phone("Dana Reyes once more.", 9.0, 11.0)                    # rated: ten minutes, so her card
    s = people_run(tmp_path, monkeypatch, scenario)
    assert carded(s) == [("dana-reyes", "mentioned")] * 2


def test_the_listeners_card_loses_the_claim_that_someone_not_coming_is_here(tmp_path, monkeypatch):
    async def scenario(s):
        s.kept = s.live.not_here({"kind": "comment", "text": "Pike's lichens fit this. Pike is here."})
        s.gone = s.live.not_here({"kind": "comment", "text": "Orrin Pike is here."})
        s.same = s.live.not_here({"kind": "comment", "text": "Dana Reyes is here."})
    s = people_run(tmp_path, monkeypatch, scenario)
    assert s.kept == {"kind": "comment", "text": "Pike's lichens fit this."}
    assert s.gone["text"] == "" and not server.card_valid(s.gone)
    assert s.same == {"kind": "comment", "text": "Dana Reyes is here."}


def test_a_revived_session_keeps_what_the_phone_heard_and_what_he_rated(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path))
    s = Session.create("personal", "gregorovich", "private", "file")
    at = dt.datetime.now().astimezone().isoformat(timespec="milliseconds")
    s.append("words.jsonl", {"row": "words", "id": "w1", "ref": None, "text": "we met dana at the dock",
                             "audio_start": 10.0, "audio_end": 13.0, "said_at": None, "at": at, "taken": True,
                             "why": None, "mine": False})
    s.append("cards.jsonl", {"type": "card", "id": "c1", "kind": "person", "text": "Dana Reyes.",
                             "person": {"slug": "dana-reyes"}, "heard": "mentioned", "emitted_at": at})
    s.append("events.jsonl", {"type": "event", "id": "e1", "kind": "react", "target_id": "c1", "verdict": "useful",
                              "at": at})

    async def scenario():
        live = server.Hub(None, None).revive(s)
        try:
            return live.heard, live.recall
        finally:
            for t in live.tasks:
                t.cancel()

    heard, recall = asyncio.run(scenario())
    assert heard.holds(10.0, 13.0, {"dana"}) and heard.reach == 13.0 and heard.live(time.time())
    assert recall.window("dana-reyes") == fp.RESHOW_S and recall.repeat_s == fp.REPEAT_S
