"""W22 P2: the digest with names as the people file writes them, no "unsure" on the phone, a talk's speaker only from
an introduction, and a line per HIGHLIGHT press. A made-up day; no model, no network."""
import datetime as dt
import json

import pytest

from familiar import conversations as C
from familiar import people as fpeople
from familiar.listener import Answer

DAY = "2026-12-05"
T0 = dt.datetime(2026, 12, 5, 14, 0, 0, tzinfo=dt.timezone(dt.timedelta(hours=-8)))
PEOPLE = {"people": [
    {"name": "Juno Marsh", "slug": "juno-marsh", "one_line": "Studies tide pools."},
    {"name": "Dana Reyes", "slug": "dana-reyes", "one_line": "Makes field recorders."},
    {"name": "wren ito", "slug": "wren-ito", "shown_as": "Wren Ito", "one_line": "Builds memory tools."},
    {"name": "Okon Brennan", "slug": "okon-brennan", "one_line": "Writes about maps."},
    {"name": "moss", "slug": "moss", "kind": "attendee"},
    {"name": "quillo", "slug": "quillo", "shown_as": "Quillo", "kind": "attendee"},
    {"name": "tpool", "slug": "tpool", "shown_as": "Tam Poole", "kind": "attendee"},
]}
LINES = [
    (0, "Please welcome our next speaker, Juno Marsh, who has been counting anemones for a decade."),
    (30, "Thank you. A tide pool is a small world that is rebuilt twice a day, and nothing in it keeps a diary."),
    (60, "What I want to argue is that the animals remember the water even when the rock has changed."),
    (400, "Alright, Okon, one more time with your question, go ahead."),
    (420, "My question is whether any of that survives a storm that moves the whole shelf of rock."),
    (900, "Hi, I'm wren ito, I build memory tools, and moss said you carry a field recorder everywhere."),
    (930, "I do, it is the cheap one, and I'll send you the recording from the shore tomorrow."),
    (960, "That would be wonderful, we could listen to it together at lunch if you have the time."),
]
REPLY = {"conversations": [
    {"kind": "talk", "from": "14:00:00", "to": "14:07:00", "unnamed": 0,
     "about": "juno marsh argued that tide pool animals remember the water.",
     "people": [
         {"name": "Juno Marsh", "said": True, "listed": "Juno Marsh",
          "intro": "Please welcome our next speaker, Juno Marsh"},
         {"name": "Okon", "said": True, "listed": "Okon Brennan",
          "intro": "Alright, Okon, one more time with your question"}],
     "follow_ups": []},
    {"kind": "conversation", "from": "14:15:00", "to": "14:16:00", "unnamed": 0,
     "about": "A shore recording, with wren ito.",
     "people": [{"name": "wren ito", "said": True, "listed": "wren ito"},
                {"name": "moss", "said": True, "listed": "moss"},
                {"name": "Dana", "said": False, "listed": "Dana Reyes"}],
     "follow_ups": [
         {"owner": "them", "person": "wren ito", "what": "send Atin the shore recording",
          "quote": "I'll send you the recording from the shore tomorrow"},
         {"owner": "atin", "person": "wren ito", "what": "bring wren ito a spare cable",
          "quote": "I will bring you a spare cable"}]},
]}


class Backend:
    model = "claude-opus-5-5"

    def __init__(self, reply):
        self.text, self.calls = json.dumps(reply), []

    def call(self, request, within=None):
        self.calls.append(request)
        return Answer(True, text=self.text, usage={"input_tokens": 1000, "output_tokens": 500})


@pytest.fixture
def home(monkeypatch, tmp_path):
    h = tmp_path / "home"
    people = tmp_path / "people.json"
    people.write_text(json.dumps(PEOPLE))
    monkeypatch.setenv("FAMILIAR_HOME", str(h))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(people))
    monkeypatch.delenv("FAMILIAR_SELF", raising=False)
    return h


def at(seconds: float) -> str:
    return (T0 + dt.timedelta(seconds=seconds)).isoformat(timespec="milliseconds")


def session(home, lines=LINES, marks=()):
    d = home / "personal" / "sessions" / DAY / "20261205-140000-aaaaaa"
    d.mkdir(parents=True)
    (d / "session.json").write_text(json.dumps({
        "session_id": d.name, "realm": "personal", "agent": "gregorovich", "canon": "private", "mode": "casual",
        "input": "file", "sample_rate": 16000, "started_at": at(-60), "stopped_at": None}))
    (d / "transcript.jsonl").write_text("".join(
        json.dumps({"type": "transcript", "id": f"t{i}", "text": text, "final": True, "audio_start": s,
                    "audio_end": s + 5, "emitted_at": at(s)}) + "\n" for i, (s, text) in enumerate(lines)))
    (d / "events.jsonl").touch()
    (d / "cards.jsonl").touch()
    (d / "requests.jsonl").touch()
    if marks:
        (d / "marks.jsonl").write_text("".join(json.dumps(m) + "\n" for m in marks))
    return d


def press(hid, tap, *lines, source="tap"):
    """A marks.jsonl row as HIGHLIGHT writes it (w22 H1), keeping LINES[i] for each of `lines`."""
    return {"at": at(tap), "source": source, "via": "phone", "highlight": hid, "text": "", "line": None, "before": [],
            "lines": [{"id": f"t{i}", "at": at(LINES[i][0]), "text": LINES[i][1]} for i in lines]}


def digest(d, reply=REPLY, upto=1000, reason=C.END):
    return C.compose(d, reason, at(upto), C.Settings(), Backend(reply), fpeople.from_env())


def test_a_day_has_file_cased_names_no_unsure_and_a_line_per_highlight(home):
    marks = [press("h1", 62, 2), press("h2", 940, 6),
             {"at": at(950), "source": "spoken", "text": "mark that", "line": None, "before": []}]    # no press
    d = session(home, marks=marks)
    w = digest(d)
    r = w.record
    text, more = r["text"], r["more"]
    assert "with Wren Ito, moss." in text and "2 highlights." in text and "1 follow-up:" in text
    assert "Wren: send Atin the shore recording." in text and len(text.split()) < C.CARD_WORDS
    assert "unsure" not in text + more and "wren" not in text + more and "Dana" not in text + more
    assert "2:15 to 2:16 PM with Wren Ito, moss, 1 unnamed" in more
    assert "A shore recording, with Wren Ito." in more and "Juno Marsh argued" in more
    assert "Follow-up. Wren Ito: send Atin the shore recording." in more
    assert "Possible follow-up. You: bring Wren Ito a spare cable." in more
    highs = [line for line in more.splitlines() if line.startswith("Highlight ")]
    assert highs == ['Highlight 2:01 PM: "…want to argue is that the animals remember the water even when the rock '
                     'has changed."',
                     'Highlight 2:15 PM: "…do, it is the cheap one, and I\'ll send you the recording from the shore '
                     'tomorrow."']
    C.keep(d, w)
    md = (d / C.MD).read_text()
    assert "Dana Reyes (unsure)" in md and "(unsure)." in md and md.count("- Highlight ") == 2
    assert C.view_of(d, r["card_id"])["more"] == more
    assert C.card(C.view_of(d, r["card_id"]))["text"] == text


def test_names_are_written_as_the_file_writes_them_and_never_capitalised_here(home):
    d = session(home)
    backend = Backend(REPLY)
    C.compose(d, C.END, at(1000), C.Settings(), backend, fpeople.from_env())
    turn = backend.calls[0]["messages"][-1]["content"]
    turn = turn if isinstance(turn, str) else "".join(b.get("text", "") for b in turn)
    assert "- Wren Ito: Builds memory tools." in turn                      # the model copies the file's writing
    assert "Attendees: moss; Quillo; tpool" in turn  # moss stays; another name altogether is matched by `name`
    whole = {"name": "tpool", "shown": "Tam Poole", "file": True, "said": True, "unsure": True, "heard": "tam poole"}
    assert C.phone_name(whole) == "Tam Poole"
    assert C.phone_name({**whole, "name": "moss", "shown": "moss", "heard": "Moss", "unsure": False}) == "moss"


def test_a_talk_names_only_the_speaker_who_was_introduced(home):
    d = session(home)
    w = digest(d)
    talk = w.record["conversations"][0]
    assert [(p["name"], bool(p["intro"])) for p in talk["people"]] == [("Juno Marsh", True), ("Okon Brennan", False)]
    assert "2:00 to 2:07 PM, a talk by Juno Marsh\n" in w.record["more"] and "Okon" not in w.record["more"]
    C.keep(d, w)
    assert "a talk, by Juno Marsh\n" in (d / C.MD).read_text() and "Okon" not in (d / C.MD).read_text()
    assert "Okon" not in C.earlier_block(C.views(d))


@pytest.mark.parametrize("quote,yes", [
    ("Please welcome our next speaker, Juno Marsh", True),
    ("I'm Juno, and I study tide pools", True),
    ("I’d like to introduce Dr. Juno Marsh", True),
    ("Our keynote this afternoon is Juno", True),
    ("Juno Marsh is our next speaker", True),
    ("Alright, Juno, one more time", False),
    ("Thanks Juno, next question", False),
    ("Welcome back everyone. Any questions? Go ahead, Juno", False),
    ("I'm going to ask Juno about that", False),
    ("This is Juno's question", False),
])
def test_what_introduces_a_speaker(quote, yes):
    assert C.introduces(quote, ["Juno Marsh"]) is yes


def test_a_talk_running_on_keeps_its_introduced_speaker(home):
    d = session(home)
    C.keep(d, digest(d, {"conversations": [REPLY["conversations"][0]]}, upto=100, reason=C.HAND))
    on = {"conversations": [{**REPLY["conversations"][0], "from": "14:06:40", "to": "14:16:00",
                             "people": [{"name": "Juno Marsh", "said": True, "listed": "Juno Marsh", "intro": ""}]}]}
    w = digest(d, on, upto=1000, reason=C.HAND)
    assert "a talk by Juno Marsh" in w.record["more"]


def test_a_loose_match_claims_no_more_than_was_heard():
    file = {"name": "Okon Brennan", "shown": "Okon Brennan", "file": True, "said": True, "unsure": True}
    assert C.phone_name({**file, "heard": "Okon"}) == "Okon"
    assert C.phone_name({**file, "heard": "brennan"}) == "Brennan"
    assert C.phone_name({**file, "heard": "Okon Brennam", "near": True}) == "Okon Brennan"
    assert C.phone_name({**file, "heard": "Okon Barlow", "near": False}) == "Okon Barlow"   # only the model said so
    assert C.phone_name({**file, "heard": "Okon", "said": False}) is None


TEOS = [{"name": "Teo Varga", "slug": "teo-varga"}, {"name": "Teo Lindqvist", "slug": "teo-lindqvist"}]
TEO_LINES = [
    (0, "Hi, I'm Teo, I work on small robot hands at a lab across the bay, and we mostly break them."),
    (20, "I'll send you the paper on robot hands tonight, it is the one from the spring with all the pictures."),
    (40, "She told me about her field recorder, the one she takes to the shore every single week of the year."),
]


def one(people, about, follow_ups):
    return {"conversations": [{"kind": "conversation", "from": "14:00:00", "to": "14:01:00", "unnamed": 0,
                               "about": about, "people": people, "follow_ups": follow_ups}]}


@pytest.mark.parametrize("name,listed,person", [
    ("Teo", "Teo Varga", "Teo Varga"), ("Teo", "Teo Varga", "Teo"), ("Teo", "", "Teo Varga"), ("Teo", "", "Teo")])
def test_a_surname_nobody_said_never_reaches_the_phone(home, tmp_path, monkeypatch, name, listed, person):
    people = tmp_path / "teos.json"
    people.write_text(json.dumps({"people": TEOS}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(people))
    d = session(home, lines=TEO_LINES)
    w = digest(d, one([{"name": name, "said": True, "listed": listed}], "Teo Varga talked about robot hands.",
                      [{"owner": "them", "person": person, "what": "send Teo Varga's paper on robot hands",
                        "quote": "I'll send you the paper on robot hands tonight"}]))
    phone = w.record["text"] + w.record["more"]
    assert "Varga" not in phone and "Follow-up. Teo: send Teo's paper on robot hands." in phone
    assert "\nTeo talked about robot hands.\n" in phone
    C.keep(d, w)
    assert "Teo Varga talked" in (d / C.MD).read_text()                       # the record keeps the model's words
    assert C.view_of(d, w.record["card_id"])["more"] == w.record["more"]


def test_someone_only_guessed_at_is_someone_in_the_model_s_words_too(home):
    d = session(home, lines=TEO_LINES)
    w = digest(d, one([{"name": "Dana Reyes", "said": False, "listed": "Dana Reyes"}],
                      "Dana Reyes described the recorder. Dana takes it to the shore, as okon brennan does.",
                      [{"owner": "atin", "person": "Dana Reyes", "what": "ask Dana Reyes about the recorder",
                        "quote": "the one she takes to the shore every single week"},
                       {"owner": "them", "person": "Dana", "what": "bring Reyes's recorder",
                        "quote": "She told me about her field recorder"}]))
    text, more = w.record["text"], w.record["more"]
    for name in ("Dana", "Reyes", "okon", "Brennan"):
        assert name not in text + more
    assert "You: ask someone about the recorder." in text and "with 1 unnamed" in more
    assert "\nSomeone described the recorder. Someone takes it to the shore, as someone does.\n" in more
    assert "Follow-up. Someone: bring someone's recorder." in more
    C.keep(d, w)
    assert "ask Dana Reyes about the recorder" in (d / C.MD).read_text()


def test_a_guessed_whole_name_is_never_cut_to_a_first_name_someone_else_gave(home, tmp_path, monkeypatch):
    people = tmp_path / "teos.json"
    people.write_text(json.dumps({"people": TEOS}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(people))
    d = session(home, lines=TEO_LINES)
    w = digest(d, one([{"name": "Teo", "said": True, "listed": ""},
                       {"name": "Teo Lindqvist", "said": False, "listed": "Teo Lindqvist"}],
                      "Teo Lindqvist explained the recorder.", []))
    assert "\nSomeone explained the recorder." in w.record["more"] and "Lindqvist" not in w.record["more"]


def test_presses_alone_still_make_the_end_s_card_and_an_interval_keeps_them(home):
    d = session(home, lines=[(0, "The kettle is on.")],
                marks=[{"at": at(3), "source": "tap", "highlight": "h1", "lines":
                        [{"id": "t0", "at": at(0), "text": "The kettle is on."}]}])
    backend = Backend(REPLY)
    waits = C.compose(d, C.INTERVAL, at(100), C.Settings(), backend, None, hold=None)
    assert waits.record["card_id"] is None and "highlights" not in waits.record
    w = C.compose(d, C.END, at(100), C.Settings(), backend, None)
    assert backend.calls == [] and w.record["text"] == "1 highlight, 2:00 PM. MORE has it."
    assert w.record["more"] == 'Highlights.\n\nHighlight 2:00 PM: "The kettle is on."'
    C.keep(d, w)
    assert C.card(C.view_of(d, w.record["card_id"]))["conversations"]["count"] == 0
    assert '- Highlight 2:00 PM: "The kettle is on."' in (d / C.MD).read_text()


def test_a_press_that_arrives_late_is_in_more_and_never_quotes_his_words_to_the_app(home):
    lines = [*LINES, (990, "App question: how do I change the voice?")]
    d = session(home, lines=lines)
    w = digest(d)
    assert "highlight" not in w.record["more"].lower()
    C.keep(d, w)
    (d / "marks.jsonl").write_text(json.dumps(
        {"at": at(995), "source": "tap", "highlight": "h9",
         "lines": [{"id": "t8", "at": at(990), "text": lines[-1][1]}]}) + "\n")
    view = C.view_of(d, w.record["card_id"])
    assert "Highlight 2:16 PM.\n" in view["more"] + "\n" and "voice" not in view["more"]
    assert "1 highlight." in view["text"]
