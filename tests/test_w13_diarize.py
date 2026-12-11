"""(w13) Who said what: spans of one voice, the session's voices, lines cut by voice, and their names. No model:
the embedding is a stand-in that reads which of two made-up voices a stretch holds."""
import asyncio
import concurrent.futures
import json
import threading

import numpy as np
import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_w5_listener import CANON, DECIDE, Script
from test_w13_gate import TALK as GATE_TALK
from test_w13_gate import Rig

from familiar import diarize, digest, engines, server, speakers, stt, voices
from familiar import listener as flistener
from familiar import people as fp
from hearth import canon as hcanon

RATE = diarize.RATE
AXES = np.eye(8)
LEVEL = {"a": 0.10, "b": 0.20, "c": 0.40}                 # a made-up voice is a level of noise


def voice(who: str, seconds: float, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed + ord(who))
    return (LEVEL[who] * np.sign(rng.standard_normal(int(seconds * RATE)))).astype(np.float32)


def embed(samples) -> np.ndarray | None:
    """Each made-up voice is one axis; a stretch holding two is their mix by time."""
    if len(samples) < voices.MIN_SAMPLES:
        return None
    level = np.abs(np.asarray(samples))
    mix = sum(float(np.mean(np.isclose(level, lv, atol=0.01))) * AXES[i] for i, lv in enumerate(LEVEL.values()))
    return voices.unit(mix) if np.any(mix) else None


def known(who: str = "a") -> list[voices.Voice]:
    return [voices.Voice("atin", "Atin", AXES[list(LEVEL).index(who)])]


def test_a_chunk_of_one_voice_is_one_span_and_an_enrolled_voice_is_itself():
    d = diarize.Diarizer(embed, known("a"))
    assert d.spans(voice("a", 5.0), 10.0) == [diarize.Span(10.0, 15.0, "atin")]
    assert d.roster.name("atin") == "Atin"


def test_two_voices_in_a_chunk_are_two_spans_cut_near_the_change():
    d = diarize.Diarizer(embed, known("a"))
    got = d.spans(np.concatenate([voice("a", 4.0), voice("b", 4.0)]), 0.0)
    assert [s.speaker for s in got] == ["atin", "s2"]
    assert abs(got[0].end - 4.0) <= 0.5 and got[0].end == got[1].start and got[1].end == 8.0
    assert d.roster.name("s2") == "Speaker 2"            # with Atin known, the first other voice is Speaker 2


def test_a_voice_keeps_its_number_across_chunks_and_a_new_one_takes_the_next():
    d = diarize.Diarizer(embed, known("a"))
    assert [s.speaker for s in d.spans(voice("b", 5.0), 0.0)] == ["s2"]
    assert [s.speaker for s in d.spans(voice("c", 5.0, 1), 5.0)] == ["s3"]
    assert [s.speaker for s in d.spans(voice("b", 5.0, 2), 10.0)] == ["s2"]
    assert [(s.id, round(s.seconds)) for s in d.roster.heard()] == [("s2", 10), ("s3", 5)]


def test_with_no_one_enrolled_voices_are_numbered_from_one():
    d = diarize.Diarizer(embed)
    assert [s.speaker for s in d.spans(np.concatenate([voice("a", 4.0), voice("b", 4.0)]), 0.0)] == ["s1", "s2"]


def test_a_short_stretch_of_an_unknown_voice_starts_no_voice():
    d = diarize.Diarizer(embed, known("a"))
    assert d.spans(voice("b", 1.0), 0.0) == [diarize.Span(0.0, 1.0, None)]
    assert d.roster.heard() == []


def test_atin_in_the_middle_of_another_voice_is_found_by_his_voice():
    d = diarize.Diarizer(embed, known("a"))
    d.spans(voice("b", 6.0), 0.0)
    got = d.spans(np.concatenate([voice("b", 3.0, 1), voice("a", 2.0), voice("b", 3.0, 2)]), 6.0)
    assert [s.speaker for s in got] == ["s2", "atin", "s2"]
    assert abs(got[1].start - 9.0) <= 0.5 and abs(got[1].end - 11.0) <= 0.5


def test_silence_is_no_ones_and_an_empty_chunk_has_no_spans():
    d = diarize.Diarizer(embed, known("a"))
    assert d.spans(np.zeros(0, dtype=np.float32), 0.0) == []
    assert d.spans(np.zeros(3 * RATE, dtype=np.float32), 0.0) == [diarize.Span(0.0, 3.0, None)]


def test_two_voices_that_grow_into_one_are_joined_and_told_once():
    roster = diarize.Roster()
    roster.hear(AXES[0], 5.0)
    roster.hear(AXES[1], 5.0)
    assert [s.id for s in roster.heard()] == ["s1", "s2"] and roster.settle() == []
    roster.speakers["s2"].total = voices.unit(AXES[0] + 0.5 * AXES[1]) * 5.0   # the second has grown into the first
    d = diarize.Diarizer(embed)
    d.roster = roster
    d.merged.extend(roster.settle())
    assert d.take_merged() == {"s2": "s1"} and d.take_merged() == {}
    assert [s.id for s in roster.heard()] == ["s1"] and roster.name("s2") == "Speaker 1"


def test_a_revived_session_numbers_its_new_voices_after_the_old():
    d = diarize.Diarizer(embed, known("a"))
    d.roster.resume(4)
    assert [s.speaker for s in d.spans(voice("b", 5.0), 0.0)] == ["s5"]


def test_words_go_to_the_span_their_middle_is_in():
    words = [{"word": " Where", "start": 0.0, "end": 0.4}, {"word": " was", "start": 0.4, "end": 0.6},
             {"word": " it?", "start": 0.6, "end": 1.0}, {"word": " At", "start": 1.2, "end": 1.4},
             {"word": " the", "start": 1.4, "end": 1.5}, {"word": " union.", "start": 1.5, "end": 2.1}]
    got = diarize.pieces(words, [diarize.Span(0.0, 1.1, "s2"), diarize.Span(1.1, 2.2, "atin")])
    assert [(p.text, p.start, p.end, p.speaker) for p in got] == [
        ("Where was it?", 0.0, 1.0, "s2"), ("At the union.", 1.2, 2.1, "atin")]


# --- speech-to-text ------------------------------------------------------------------------------------------------

class Words(stt.WhisperEngine):
    """The engine with Whisper stood in for: one segment, its words spread evenly over the chunk."""

    def __init__(self, text: str, diarizer=None):
        super().__init__(names=(), diarizer=diarizer)
        self.text = text

    def _run(self, samples):
        words = self.text.split()
        step = len(samples) / RATE / len(words)
        seg = {"text": " " + self.text, "start": 0.0, "end": len(samples) / RATE}
        if self.diarizer is not None:
            seg["words"] = [{"word": " " + w, "start": i * step, "end": (i + 1) * step} for i, w in enumerate(words)]
        return [seg]


def chunk_of(*parts) -> stt.Chunk:
    samples = np.concatenate(parts)
    return stt.Chunk(samples, 0, len(samples))


def done(value=None, error: Exception | None = None) -> concurrent.futures.Future:
    f: concurrent.futures.Future = concurrent.futures.Future()
    f.set_exception(error) if error else f.set_result(value)
    return f


def test_a_chunk_two_voices_speak_in_becomes_a_line_each():
    d = diarize.Diarizer(embed, known("a"))
    engine = Words("one two three four five six seven eight", d)
    chunk = chunk_of(voice("a", 4.0), voice("b", 4.0))
    lines = engine.transcribe(chunk, done(engine.spans(chunk)))
    assert [(ln.text, ln.speaker) for ln in lines] == [("one two three four", "atin"), ("five six seven eight", "s2")]
    assert lines[0].audio_start == 0.0 and lines[0].audio_end == lines[1].audio_start == 4.0
    assert lines[1].audio_end == 8.0


def test_a_chunk_one_voice_speaks_is_the_line_it_was_with_its_speaker():
    chunk = chunk_of(voice("a", 5.0))
    plain = Words("So it was like a long walk home?").transcribe(chunk)
    d = diarize.Diarizer(embed, known("a"))
    engine = Words("So it was like a long walk home?", d)
    told = engine.transcribe(chunk, done(engine.spans(chunk)))
    assert [(ln.text, ln.audio_start, ln.audio_end) for ln in told] == [
        (ln.text, ln.audio_start, ln.audio_end) for ln in plain]
    assert plain[0].speaker is None and told[0].speaker == "atin"


class Segments(stt.WhisperEngine):
    """The engine with Whisper stood in for by the segments given."""

    def __init__(self, segments: list[dict], diarizer):
        super().__init__(names=(), diarizer=diarizer)
        self.segments = segments

    def _run(self, samples):
        return self.segments


def test_a_segment_whisper_timed_no_word_of_keeps_its_words_and_its_voice():
    timed = [{"word": " " + w, "start": i * 0.5, "end": (i + 1) * 0.5}
             for i, w in enumerate("one two three four".split())]
    segments = [{"text": " one two three four", "start": 0.0, "end": 2.0, "words": timed},
                {"text": " five six seven eight", "start": 4.5, "end": 7.5, "words": []}]
    chunk = chunk_of(voice("a", 4.0), voice("b", 4.0))
    engine = Segments(segments, diarize.Diarizer(embed, known("a")))
    lines = engine.transcribe(chunk, done(engine.spans(chunk)))
    assert [(ln.text, ln.speaker) for ln in lines] == [("one two three four", "atin"), ("five six seven eight", "s2")]
    # words that are not the line's words: the line as it is, and no guess at its voice
    segments[0]["words"] = timed[:2]
    engine = Segments(segments, diarize.Diarizer(embed, known("a")))
    lines = engine.transcribe(chunk, done(engine.spans(chunk)))
    assert [(ln.text, ln.speaker) for ln in lines] == [("one two three four five six seven eight", None)]
    assert engine.missed == "words"
    # the same where every timed word is one voice's: the untimed words may be the other's
    segments = [{"text": " one two three four", "start": 0.0, "end": 8.0, "words": timed[:2]}]
    engine = Segments(segments, diarize.Diarizer(embed, known("a")))
    lines = engine.transcribe(chunk, done(engine.spans(chunk)))
    assert [(ln.text, ln.speaker) for ln in lines] == [("one two three four", None)] and engine.missed == "words"


def test_a_chunk_with_no_words_lets_its_voices_finish_and_a_cut_that_fails_costs_no_words(monkeypatch):
    monkeypatch.setattr(stt, "SPANS_WAIT_S", 30.0)          # the voices are waited for however loaded the machine
    d = diarize.Diarizer(embed, known("a"))
    wrapper = stt.WhisperStt(Segments([], d))
    assert asyncio.run(wrapper._transcribe(chunk_of(voice("a", 5.0)))) == []
    assert stt.fvoices._asked.done()                        # so the next chunk's voices are not turned away
    wrapper.engine.segments = [{"text": " one two", "start": 0.0, "end": 2.0, "words": [{"word": " one"}]}]
    rows = asyncio.run(wrapper._transcribe(chunk_of(voice("a", 4.0), voice("b", 4.0))))
    assert [(r["text"], r.get("speaker")) for r in rows] == [("one two", None)]
    assert "KeyError" in rows[0]["voices_missed"]


def test_a_failed_voice_model_costs_the_speaker_never_the_words():
    engine = Words("still here", diarize.Diarizer(embed, known("a")))
    lines = engine.transcribe(chunk_of(voice("a", 5.0)), done(error=RuntimeError("no model")))
    assert [(ln.text, ln.speaker) for ln in lines] == [("still here", None)]
    assert "no model" in engine.missed
    assert engine.transcribe(chunk_of(voice("a", 5.0)), done([]))[0].text == "still here" and engine.missed is None


def test_a_voice_model_that_is_behind_is_not_waited_for(monkeypatch):
    monkeypatch.setattr(stt, "SPANS_WAIT_S", 0.05)
    d = diarize.Diarizer(embed, known("a"))
    wrapper = stt.WhisperStt(Words("one two three four", d))
    hold = threading.Event()
    stuck = stt.fvoices.VOICE.submit(hold.wait, 5.0)              # the voice thread is on something else
    try:
        late = asyncio.run(wrapper._transcribe(chunk_of(voice("a", 5.0))))
        assert [(r.get("speaker"), r["voices_missed"]) for r in late] == [(None, "late")]
        busy = asyncio.run(wrapper._transcribe(chunk_of(voice("a", 5.0))))    # its own chunk still waits there
        assert [(r.get("speaker"), r["voices_missed"]) for r in busy] == [(None, "busy")]
        assert late[0]["text"] == busy[0]["text"] == "one two three four"
    finally:
        hold.set()
    stuck.result(timeout=5)
    stt.fvoices._asked.result(timeout=5)
    monkeypatch.setattr(stt, "SPANS_WAIT_S", 30.0)
    told = asyncio.run(wrapper._transcribe(chunk_of(voice("a", 5.0))))
    assert told[0]["speaker"] == "atin" and "voices_missed" not in told[0]


def test_the_wrapper_gives_each_line_its_speaker_and_tells_a_join_once(monkeypatch):
    d = diarize.Diarizer(embed, known("a"))
    wrapper = stt.WhisperStt(Words("one two three four five six seven eight", d))
    rows = asyncio.run(wrapper._transcribe(chunk_of(voice("a", 4.0), voice("b", 4.0))))
    assert [(r["text"], r["speaker"], r["speaker_name"]) for r in rows] == [
        ("one two three four", "atin", "Atin"), ("five six seven eight", "s2", "Speaker 2")]
    assert all("same" not in r for r in rows)
    d.merged.append(("s3", "s2"))
    d.roster.gone["s3"] = "s2"
    rows = asyncio.run(wrapper._transcribe(chunk_of(voice("b", 5.0, 3))))
    assert rows[0]["same"] == {"s3": "s2"} and rows[0]["speaker"] == "s2"
    assert rows[0]["same_names"] == {"s2": "Speaker 2"}
    assert stt.WhisperStt(Words("no voices")).engine.diarizer is None
    plain = asyncio.run(stt.WhisperStt(Words("no voices"))._transcribe(chunk_of(voice("a", 5.0))))
    assert plain == [{"text": "no voices", "audio_start": 0.0, "audio_end": 5.0, "final": True}]


def test_no_voices_folder_means_no_diarizer(tmp_path, monkeypatch):
    monkeypatch.delenv("FAMILIAR_VOICES", raising=False)
    assert stt.session_diarizer() is None
    assert stt.voices_state() is None
    monkeypatch.setenv("FAMILIAR_VOICES", str(tmp_path))     # a folder without the model
    assert stt.session_diarizer() is None
    assert stt.voices_state() == {"folder": str(tmp_path), "on": False, "why": f"no {voices.WEIGHTS} there"}


def test_a_voice_model_that_loads_and_cannot_run_means_no_speakers(tmp_path, monkeypatch):
    class Broken:
        embed_many = None

        def embed(self, samples):
            raise RuntimeError("bad weights")

    folder = tmp_path / "voices"
    folder.mkdir()
    monkeypatch.setenv("FAMILIAR_VOICES", str(folder))
    monkeypatch.setattr(stt, "_embedder", lambda root: Broken())
    monkeypatch.setattr(stt.WhisperEngine, "warm", lambda self: None)
    assert stt.session_diarizer() is not None
    stt.warm()                                               # the server still comes up
    assert stt.session_diarizer() is None
    state = stt.voices_state()
    assert state["on"] is False and "bad weights" in state["why"]
    stt._OFF.pop(str(folder), None)


# --- the enrolled voices' files --------------------------------------------------------------------------------------

def test_a_voice_file_round_trips_and_a_bad_one_is_left_out(tmp_path):
    vec = voices.unit(np.arange(1, voices.DIM + 1))
    path = voices.write_voice(tmp_path, "atin", "Atin", [vec, vec], ["s1:0-4"], "2026-12-02T23:00:00.000-08:00")
    assert json.loads(path.read_text())["stretches"] == 2
    (tmp_path / "other-model.json").write_text(json.dumps({"slug": "x", "name": "X", "model": "else",
                                                           "centroid": [1.0] * voices.DIM}))
    (tmp_path / "short.json").write_text(json.dumps({"slug": "y", "name": "Y", "model": voices.MODEL,
                                                     "centroid": [1.0, 2.0]}))
    (tmp_path / "broken.json").write_text("{")
    (tmp_path / "s2.json").write_text(json.dumps({"slug": "s2", "name": "Stranger", "model": voices.MODEL,
                                                  "centroid": [1.0] * voices.DIM}))
    got = voices.load_voices(tmp_path)
    assert [(v.slug, v.name) for v in got] == [("atin", "Atin")] and voices.cosine(got[0].centroid, vec) > 0.999999
    assert path.stat().st_mode & 0o777 == 0o600               # a voiceprint is its owner's alone
    for bad in ("s2", "../out", "Atin", ""):
        with pytest.raises(ValueError):
            voices.write_voice(tmp_path, bad, "X", [vec], [], "2026-12-02T23:00:00.000-08:00")
    assert voices._vector(np.full(voices.DIM, np.nan)) is None


def test_features_have_the_models_shape():
    feats = voices.fbank(voice("a", 1.0))
    assert feats.shape == (98, voices.MELS) and feats.dtype == np.float32
    assert np.allclose(feats.mean(axis=0), 0.0, atol=1e-4)
    assert voices.fbank(np.zeros(100, dtype=np.float32)).shape == (0, voices.MELS)


# --- names ---------------------------------------------------------------------------------------------------------

PEOPLE = [{"slug": "petra-j-brandt", "name": "Petra J. Brandt"},
          {"slug": "mara-quillfeather", "name": "Mara Quillfeather"},
          {"slug": "mira", "name": "Mira", "sounds_like": ["Myra"]},
          {"slug": "jose-garcia", "name": "José García"},
          {"slug": "wren-orr", "name": "Wren Orr", "sounds_like": ["Orr"]},
          {"slug": "dmitri-ivanov", "name": "Дмитрий Иванов"},
          {"slug": "odd-entry", "name": "Odd Entry", "sounds_like": 5},
          {"slug": "oriane-de-valcourt", "name": "Oriane de Valcourt"},
          {"slug": "selma-orr", "name": "Selma Orr (Sel)", "kind": "attendee"}]


def people(tmp_path) -> fp.People:
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": PEOPLE}))
    return fp.load(path)


def test_only_a_voices_own_words_say_who_it_is(tmp_path):
    ppl = people(tmp_path)
    mara = ("Mara Quillfeather", "mara-quillfeather")
    assert speakers.says_who("Hi, I'm Mara Quillfeather, nice to meet you.", ppl) == mara
    assert speakers.says_who("I am Myra.", ppl) == ("Mira", "mira")              # as the file says it sounds
    assert speakers.says_who("I'm Petra Brandt.", ppl) == ("Petra J. Brandt", "petra-j-brandt")  # initials aside
    assert speakers.says_who("I'm Dr. Petra Brandt.", ppl) == ("Petra J. Brandt", "petra-j-brandt")
    assert speakers.says_who("I'm Jose Garcia, from Lima.", ppl) == ("José García", "jose-garcia")
    assert speakers.says_who("Hello, my name is Priya Raman and I work on memory.", ppl) == ("Priya Raman", None)
    assert speakers.says_who("My name's Mara Quillfeather.", ppl) == mara
    assert speakers.says_who("Hello there. I'm Mara Quillfeather.", ppl) == mara
    assert speakers.says_who("He left. I'm Mara Quillfeather.", ppl) is None     # a story before it: whose words?
    # the phrase opens its sentence after nothing but a greeting, and the name of whoever is greeted
    assert speakers.says_who("Hi Atin, I'm Mara Quillfeather.", ppl) == mara
    assert speakers.says_who("Nice to meet you, I'm Mara Quillfeather.", ppl) == mara
    assert speakers.says_who("No, I'm Mara Quillfeather.", ppl) == mara
    # anything else before it may make the words someone else's, or a supposition
    for text in ("This is Mara Quillfeather.", "Have you met Mara Quillfeather?",
                 "I'm sure Mara Quillfeather said so.", "He told me, I'm Mara Quillfeather, and left.",
                 "She comes up to me, hi, I'm Mara Quillfeather.", "Dean said my name is Priya Raman.",
                 "Let's say I'm Mara Quillfeather and I want to raise.", "My friend was like, I'm Petra Brandt.",
                 "The guy at the desk says I'm Petra Brandt.", "Imagine I'm Petra Brandt for a second.",
                 "Pretend I'm Mara Quillfeather.", "If I'm Mara Quillfeather, I raise more money.",
                 "And the model said, my name is Sydney.", "So let's say my name is Alice and I send Bob a note.",
                 "I like your work, I'm Mara Quillfeather.", "Like I said, I'm Mara Quillfeather.",
                 "I'm Mara Quillfeather, he said, and walked off."):
        assert speakers.says_who(text, ppl) is None, text
    # a possessive, or a longer name than the person's, is not that person
    assert speakers.says_who("Meet Mara Quillfeather. I am Mara Quillfeather's assistant.", ppl) is None
    assert speakers.says_who("This is Petra J. Brandt. I'm Dean's co-founder.", ppl) is None
    assert speakers.says_who("I'm Mira' assistant.", ppl) is None
    assert speakers.says_who("I'm Mara Quillfeather Jones.", ppl) is None
    assert speakers.says_who("My name is Mara Quillfeather-Jones.", ppl) == ("Mara Quillfeather-Jones", None)
    # one word the file gives as a sound of part of a name is not the person, nor is a surname alone
    assert speakers.says_who("I'm Orr.", ppl) is None
    assert speakers.says_who("I'm Quillfeather.", ppl) is None
    # a first name alone names the voice by it, and no person of the file; never in lower case, never mid-clause,
    # never a word that is also an ordinary one
    assert speakers.says_who("I'm Mara.", ppl) == ("Mara", None)
    assert speakers.says_who("I'm Mara, nice to meet you.", ppl) == ("Mara", None)
    assert speakers.says_who("I'm Mara and I work on memory.", ppl) == ("Mara", None)
    assert speakers.says_who("I'm mara.", ppl) is None
    assert speakers.says_who("I'm Mara about these things.", ppl) is None
    assert speakers.says_who("I'm Dean.", ppl) is None
    assert speakers.says_who("I'm Dean of Engineering at Stanford.", ppl) is None
    assert speakers.says_who("I'm dean of the faculty.", ppl) is None
    # two different names in one line are two people's words
    assert speakers.says_who("Hi, I'm Petra Brandt. Hi, I'm Mara Quillfeather.", ppl) is None
    assert speakers.says_who("I'm Mara Quillfeather and I'm Canadian.", ppl) == mara
    # no name the file holds
    assert speakers.says_who("I'm Canadian, and I'm tired.", ppl) is None
    assert speakers.says_who("my name is not important", None) is None
    assert speakers.says_who("my name is Bob I'm from Ohio", ppl) == ("Bob", None)
    assert speakers.says_who("My name is Bob, this is Mara Quillfeather and this is Petra J. Brandt.", ppl) == (
        "Bob", None)
    assert speakers.says_who("My name is Dean Thanks for having me.", ppl) is None       # a run-on is not a name
    assert speakers.says_who("My name is Bob AI is my field.", ppl) is None
    # names as people write them
    assert speakers.says_who("My name is José García.", None) == ("José García", None)
    assert speakers.says_who("My name is Siân Jones.", None) == ("Siân Jones", None)
    assert speakers.says_who("Hi, my name is Carol O'Neil, from Cork.", None) == ("Carol O'Neil", None)
    assert speakers.says_who("My name is Dr. Alice Wong.", ppl) == ("Alice Wong", None)
    assert speakers.says_who("My name is J.R. Smith.", None) == ("J.R. Smith", None)
    assert speakers.says_who("My name is Professor Brandt.", None) is None
    assert speakers.says_who("My name is Bob Smith's assistant.", None) is None
    # names as the file writes them: a particle, an initial with no dot, an aside in brackets
    assert speakers.says_who("Hi, I'm Oriane de Valcourt.", ppl) == ("Oriane de Valcourt", "oriane-de-valcourt")
    assert speakers.says_who("I'm Oriane de facto in charge.", ppl) is None
    assert speakers.says_who("I'm Petra J Brandt.", ppl) == ("Petra J. Brandt", "petra-j-brandt")
    assert speakers.says_who("I'm Selma Orr, hi.", ppl) == ("Selma Orr", "selma-orr")   # as it is said
    # another script, and an entry the file wrote badly, cost no one a wrong name and raise nothing
    assert speakers.says_who("I'm Дмитрий.", ppl) == ("Дмитрий", None)
    assert speakers.says_who("I'm Odd Entry.", ppl) == ("Odd Entry", "odd-entry")


def test_a_lines_notes_follow_a_voice_through_a_join_and_a_name(tmp_path):
    names = speakers.Names(people(tmp_path))
    names.hear("t1", "s3", "Speaker 3", "Hello.")
    before = dict(names.names)
    changes = names.same({"s3": "s2"}, {"s2": "Speaker 2"})
    _, named = names.hear("t2", "s2", "Speaker 2", "I'm Mara Quillfeather.")
    assert speakers.notes(changes + named, before) == [
        "(the voice labeled Speaker 3 above is Speaker 2 from here on)",
        "(the voice labeled Speaker 2 above gave its name: it is Mara Quillfeather from here on)"]


def test_a_voice_that_gives_its_name_is_that_person_on_every_line(tmp_path):
    names = speakers.Names(people(tmp_path))
    assert names.hear("t1", "atin", "Atin", "I'm Atin, good to meet you.") == (
        {"speaker": "atin", "speaker_name": "Atin"}, [])          # an enrolled voice is never renamed
    assert names.hear("t2", "s2", "Speaker 2", "Good to meet you too.")[0]["speaker_name"] == "Speaker 2"
    who, events = names.hear("t3", "s2", "Speaker 2", "I'm Mara Quillfeather.")
    assert who == {"speaker": "s2", "speaker_name": "Mara Quillfeather"}
    assert events == [{"why": "introduced", "speaker": "s2", "person": "mara-quillfeather", "lines": {},
                       "names": {"atin": "Atin", "s2": "Mara Quillfeather"}}]
    assert names.hear("t4", "s2", "Speaker 2", "I'm Petra J. Brandt, in fact.") == (
        {"speaker": "s2", "speaker_name": "Mara Quillfeather"}, [])  # the first name a voice gives stands
    assert names.hear("t5", None, None, "words")[0] == {}


def test_voices_found_to_be_one_move_their_lines_and_keep_a_name(tmp_path):
    names = speakers.Names(people(tmp_path))
    names.hear("t1", "s2", "Speaker 2", "one")
    names.hear("t2", "s3", "Speaker 3", "My name is Priya Raman.")
    names.hear("t3", "s3", "Speaker 3", "three")
    events = names.same({"s3": "s2"})
    assert events == [{"why": "same_voice", "speaker": "s2", "was": "s3", "lines": {"t2": "s2", "t3": "s2"},
                       "names": {"s2": "Priya Raman"}}]
    assert names.same({"s9": "s2"}) == [] and names.highest() == 9     # a number once used is never used again
    names.hear("t4", "s5", "Speaker 5", "four")                    # joined into voices with no line of their own
    assert names.same({"s5": "s4"})[0]["names"] == {"s2": "Priya Raman", "s4": "Speaker 4"}
    names.hear("t5", "s6", "Speaker 6", "five")
    assert names.same({"s6": "atin"}, {"atin": "Atin"})[0]["names"]["atin"] == "Atin"
    assert speakers.note(events[0], {"s2": "Speaker 2", "s3": "Priya Raman"}) == (
        "(the voices labeled Priya Raman and Speaker 2 above are one voice: Priya Raman)")
    assert speakers.note(events[0], {"s3": "Speaker 3"}) == (
        "(the voice labeled Speaker 3 above is Priya Raman from here on)")
    first = speakers.Names(people(tmp_path))
    _, said = first.hear("t1", "s2", "Speaker 2", "Hi, I'm Mara Quillfeather.")
    assert said[0]["why"] == "introduced" and speakers.note(said[0], {}) is None   # nothing the listener has read


def test_a_sessions_files_give_back_its_names_and_resolve_its_transcript():
    transcript = [{"id": "t1", "text": "a", "speaker": "atin", "speaker_name": "Atin"},
                  {"id": "t2", "text": "b", "speaker": "s2", "speaker_name": "Speaker 2"},
                  {"id": "t3", "text": "c", "speaker": "s3", "speaker_name": "Speaker 3"}, {"id": "t4", "text": "d"}]
    events = [{"kind": "started"},
              {"kind": "speakers", "why": "introduced", "speaker": "s2", "person": "mira", "lines": {},
               "names": {"atin": "Atin", "s2": "Mira", "s3": "Speaker 3"}},
              {"kind": "speakers", "why": "same_voice", "speaker": "s2", "was": "s3", "lines": {"t3": "s2"},
               "names": {"atin": "Atin", "s2": "Mira"}}]
    names = speakers.Names()
    names.restore(transcript, events)
    assert names.names == {"atin": "Atin", "s2": "Mira"} and names.person == {"s2": "mira"}
    assert names.highest() == 3                               # s3 went into s2: its number is not given again
    assert [(r.get("speaker"), r.get("speaker_name")) for r in speakers.resolved(transcript, events)] == [
        ("atin", "Atin"), ("s2", "Mira"), ("s2", "Mira"), (None, None)]


def test_a_revived_session_keeps_what_a_joined_voice_said_of_itself():
    transcript = [{"id": "t1", "text": "a", "speaker": "s2", "speaker_name": "Speaker 2"},
                  {"id": "t2", "text": "My name is Ann Lee.", "speaker": "s3", "speaker_name": "Ann Lee"}]
    events = [{"kind": "speakers", "why": "introduced", "speaker": "s3", "lines": {}, "names": {"s2": "Speaker 2",
                                                                                               "s3": "Ann Lee"}},
              {"kind": "speakers", "why": "same_voice", "speaker": "s2", "was": "s3", "lines": {"t2": "s2"},
               "names": {"s2": "Ann Lee"}}]
    names = speakers.Names()
    names.restore(transcript, events)
    assert names.person == {"s2": ""} and names.names == {"s2": "Ann Lee"} and names.highest() == 3
    assert names.hear("t3", "s2", "Speaker 2", "My name is Bo Diaz.") == (
        {"speaker": "s2", "speaker_name": "Ann Lee"}, [])     # the name it gave before the restart stands
    who, said = names.hear("t4", "s4", "Speaker 4", "My name is Bo Diaz.")
    assert who["speaker_name"] == "Bo Diaz" and len(said) == 1


def test_a_name_that_could_not_be_told_is_not_given_and_may_be_said_again(tmp_path):
    names = speakers.Names(people(tmp_path))
    names.hear("t1", "s2", "Speaker 2", "Hello.")
    who, said = names.hear("t2", "s2", "Speaker 2", "I'm Mara Quillfeather.")
    assert who["speaker_name"] == "Mara Quillfeather" and said[0]["why"] == "introduced"
    assert names.unsay("s2", "Speaker 2") == {"speaker": "s2", "speaker_name": "Speaker 2"}
    assert names.names == {"s2": "Speaker 2"} and names.person == {}
    who, said = names.hear("t3", "s2", "Speaker 2", "As I said: hi, I'm Mara Quillfeather.")
    assert (who["speaker_name"], len(said)) == ("Speaker 2", 0)        # not its own sentence: no name
    who, said = names.hear("t3a", "s2", "Speaker 2", "I'm Mara Quillfeather.")
    assert (who["speaker_name"], len(said)) == ("Speaker 2", 0)        # nor in the middle of its turn
    names.hear("t3b", "atin", "Atin", "Sorry, what was your name?")
    who, said = names.hear("t4", "s2", "Speaker 2", "I'm Mara Quillfeather.")
    assert who["speaker_name"] == "Mara Quillfeather" and said[0]["person"] == "mara-quillfeather"


def test_the_digest_reads_each_line_under_its_final_name(tmp_path):
    rows = [{"id": "t1", "text": "Good to meet you.", "final": True, "emitted_at": "2026-12-02T23:00:01.000-08:00",
             "speaker": "s2", "speaker_name": "Speaker 2"},
            {"id": "t2", "text": "Someone coughs.", "final": True, "emitted_at": "2026-12-02T23:00:05.000-08:00"}]
    events = [{"id": "e1", "kind": "speakers", "at": "2026-12-02T23:00:09.000-08:00", "why": "introduced",
               "speaker": "s2", "names": {"s2": "Mara Quillfeather"}, "lines": {}}]
    (tmp_path / "transcript.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (tmp_path / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    assert digest.session_rows(tmp_path) == ["[23:00:01] Mara Quillfeather: Good to meet you.",
                                             "[23:00:05] Someone coughs."]


# --- the server ----------------------------------------------------------------------------------------------------

START = {"type": "start", "realm": "personal", "agent": "gregorovich", "canon": "private", "input": "file",
         "sample_rate": 16000}
TURNS = [
    {"start": 0.0, "end": 0.4, "text": "Hi, I'm Atin.", "voice": "atin", "voice_name": "Atin"},
    {"start": 0.4, "end": 0.8, "text": "Good to meet you.", "voice": "s2", "voice_name": "Speaker 2"},
    {"start": 0.8, "end": 1.2, "text": "I'm Mara Quillfeather.", "voice": "s2", "voice_name": "Speaker 2"},
    {"start": 1.2, "end": 1.6, "text": "And what do you study?", "voice": "s3", "voice_name": "Speaker 3"},
    {"start": 1.6, "end": 2.0, "text": "Shared memory.", "voice": "s2", "voice_name": "Speaker 2",
     "same": {"s3": "atin"}},
    {"start": 2.0, "end": 2.4, "text": "Someone coughs."},
]


class Heard:
    """A listener that keeps what it is handed."""

    lines: list[dict] = []

    def __init__(self, info):
        pass

    async def heard(self, line, now):
        Heard.lines.append(line)
        return []

    async def said(self, text, now):
        return []

    async def tick(self, now):
        return []


async def next_of(ws, type_, seen, **match):
    while True:
        msg = await asyncio.wait_for(ws.receive_json(), 5)
        seen.append(msg)
        if msg.get("type") == type_ and all(msg.get(k) == v for k, v in match.items()):
            return msg


def test_lines_carry_their_speaker_and_corrections_reach_everyone(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    (tmp_path / "people.json").write_text(json.dumps({"people": PEOPLE}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": TURNS}))
    Heard.lines = []

    async def scenario() -> tuple[list[dict], list[dict]]:
        hub = server.Hub(engines.stt_factory(f"script:{ref}"), Heard)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            sid = (await next_of(ws, "started", seen))["session_id"]
            await ws.send_bytes(b"\0\0" * int(2.5 * 16000))
            await next_of(ws, "transcript", seen, id="t6")
            viewer = await client.ws_connect("/ws")               # a late viewer is replayed the same history
            await viewer.send_json({"type": "watch", "session_id": sid})
            late: list[dict] = []
            await next_of(viewer, "status", late)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", seen)
            return seen, late

    seen, late = asyncio.run(scenario())
    told = [m for m in seen if m["type"] == "transcript" or (m["type"] == "event" and m.get("kind") == "speakers")]
    assert [(m["type"], m.get("id"), m.get("speaker"), m.get("speaker_name")) for m in told] == [
        ("transcript", "t1", "atin", "Atin"), ("transcript", "t2", "s2", "Speaker 2"),
        ("event", told[2]["id"], "s2", None), ("transcript", "t3", "s2", "Mara Quillfeather"),
        ("transcript", "t4", "s3", "Speaker 3"), ("event", told[5]["id"], "atin", None),
        ("transcript", "t5", "s2", "Mara Quillfeather"), ("transcript", "t6", None, None)]
    assert "speaker" not in told[-1]                               # a voice not told leaves the fields out
    introduced, same = told[2], told[5]
    assert (introduced["why"], introduced["person"], introduced["lines"]) == ("introduced", "mara-quillfeather", {})
    assert introduced["names"] == {"atin": "Atin", "s2": "Mara Quillfeather"}
    assert (same["why"], same["was"], same["lines"]) == ("same_voice", "s3", {"t4": "atin"})
    assert same["names"] == {"atin": "Atin", "s2": "Mara Quillfeather"}
    again = [m for m in late if m["type"] == "transcript" or (m["type"] == "event" and m.get("kind") == "speakers")]
    assert [m["id"] for m in again] == [m["id"] for m in told]

    d = next((tmp_path / "home" / "personal" / "sessions").glob("*/*"))
    rows = [json.loads(x) for x in (d / "transcript.jsonl").read_text().splitlines()]
    events = [json.loads(x) for x in (d / "events.jsonl").read_text().splitlines()]
    assert [r.get("speaker") for r in rows] == ["atin", "s2", "s2", "s3", "s2", None]
    assert [(r.get("speaker"), r.get("speaker_name")) for r in speakers.resolved(rows, events)] == [
        ("atin", "Atin"), ("s2", "Mara Quillfeather"), ("s2", "Mara Quillfeather"), ("atin", "Atin"),
        ("s2", "Mara Quillfeather"), (None, None)]

    heard = Heard.lines
    assert [(h["text"], h.get("speaker_name")) for h in heard][:3] == [
        ("Hi, I'm Atin.", "Atin"), ("Good to meet you.", "Speaker 2"), ("I'm Mara Quillfeather.", "Mara Quillfeather")]
    assert heard[2]["voices"] == ["(the voice labeled Speaker 2 above gave its name: it is Mara Quillfeather from "
                                  "here on)"]
    assert heard[4]["voices"] == ["(the voices labeled Speaker 3 and Atin above are one voice: Atin)"]
    assert "voices" not in heard[0] and "speaker_name" not in heard[5] and "same" not in heard[4]
    assert all(set(h) <= {"text", "audio_start", "audio_end", "final", "speaker", "speaker_name", "voices"}
               for h in heard)


def test_a_name_whose_event_cannot_be_kept_is_not_shown_and_the_files_agree(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    (tmp_path / "people.json").write_text(json.dumps({"people": PEOPLE}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": TURNS}))
    kept = server.Live.event

    async def event(self, kind, **detail):
        if kind == "speakers" and detail.get("why") == "introduced":
            raise OSError("no room on the disk")
        return await kept(self, kind, **detail)

    monkeypatch.setattr(server.Live, "event", event)

    async def scenario() -> list[dict]:
        hub = server.Hub(engines.stt_factory(f"script:{ref}"), Heard)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            await next_of(ws, "started", seen)
            await ws.send_bytes(b"\0\0" * int(2.5 * 16000))
            await next_of(ws, "transcript", seen, id="t6")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", seen)
            return seen

    seen = asyncio.run(scenario())
    lines = [m for m in seen if m["type"] == "transcript"]
    assert [m.get("speaker_name") for m in lines] == ["Atin", "Speaker 2", "Speaker 2", "Speaker 3", "Speaker 2", None]
    assert [m["why"] for m in seen if m["type"] == "event" and m.get("kind") == "speakers"] == ["same_voice"]
    d = next((tmp_path / "home" / "personal" / "sessions").glob("*/*"))
    rows = [json.loads(x) for x in (d / "transcript.jsonl").read_text().splitlines()]
    events = [json.loads(x) for x in (d / "events.jsonl").read_text().splitlines()]
    assert [r.get("speaker_name") for r in speakers.resolved(rows, events)] == [
        "Atin", "Speaker 2", "Speaker 2", "Atin", "Speaker 2", None]


JOINED = "(the voices labeled Speaker 3 and Speaker 2 above are one voice: Speaker 2)"


class Kept:
    """A listening engine that keeps the lines it is given and takes out the ones it is told to forget, matching them
    as the real one does: by their start and their whole text."""

    busy = False

    def __init__(self) -> None:
        self.lines: list[tuple[float, str]] = []
        self.gone: list[tuple[float, str]] = []
        self.notes: list[str] = []
        self.order: list[str] = []                       # every line and note, as they came

    def heard(self, start: float, end: float, text: str, now: float) -> None:
        if text.strip():
            self.lines.append((start, text))
            self.order.append(text)

    def note(self, at: float, text: str) -> None:
        self.notes.append(text)
        self.order.append(text)

    def forget(self, lines: list[tuple[float, str]]) -> None:
        self.gone += [x for x in lines if x in self.lines]
        self.lines = [x for x in self.lines if x not in lines]

    def take(self) -> list:
        return []

    def __getattr__(self, name: str):
        return lambda *a, **k: None


def test_a_line_his_words_to_the_app_claim_is_forgotten_under_its_speakers_name(tmp_path, monkeypatch):
    """(w12 and w13 together) The listener holds a line as `Name: text`; a label that claims it ("App question.")
    must take out that very line, from the listener or from what is held for it while the agent is out. A line
    that is his words to the app never reaches the room's listener; what it showed about the voices does."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    kept = Kept()

    async def scenario() -> None:
        hub = server.Hub(None, lambda info: flistener.SessionListener(kept))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            live = hub.live[(await next_of(ws, "started", []))["session_id"]]
            room = {"audio_start": 0.0, "audio_end": 20.0, "final": True, "speaker": "s2", "speaker_name": "Speaker 2"}
            his = {"final": True, "speaker": "atin", "speaker_name": "Atin"}
            await live.emit_line(room | {"text": "The keynote opened with a long story about the lab."})
            await live.emit_line({"text": "It ran long.", "audio_start": 20.0, "audio_end": 21.0, "final": True,
                                  "speaker": "s3", "speaker_name": "Speaker 3"})
            await live.emit_line(his | {"text": "How do I end a session?", "audio_start": 21.0, "audio_end": 24.0})
            for _ in range(100):
                await asyncio.sleep(0.02)
                if len(kept.lines) == 3:
                    break
            assert kept.lines == [(0.0, "Speaker 2: The keynote opened with a long story about the lab."),
                                  (20.0, "Speaker 3: It ran long."), (21.0, "Atin: How do I end a session?")]
            # his words to the app are never the room's; what their chunk showed about the voices still is
            await live.emit_line(his | {"text": "App question.", "audio_start": 25.0, "audio_end": 26.0,
                                        "same": {"s3": "s2"}})
            for _ in range(100):
                await asyncio.sleep(0.02)
                if kept.gone and kept.notes:
                    break
            assert kept.gone == [(21.0, "Atin: How do I end a session?")]
            assert kept.notes == [JOINED]

            # the same while the agent is out: the claimed line is held, and taken out of what is held, under the
            # name it was held with (its voice, taken for a new one, turns out to be his on the label's own line)
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", [], kind="ai_out")
            await live.emit_line(room | {"text": "Then the panel began.", "audio_start": 30.0, "audio_end": 33.0})
            await live.emit_line({"text": "How do I mark a moment?", "audio_start": 34.0, "audio_end": 36.0,
                                  "final": True, "speaker": "s4", "speaker_name": "Speaker 4"})
            await live.emit_line(his | {"text": "App question.", "audio_start": 37.0, "audio_end": 38.0,
                                        "same": {"s4": "atin"}})
            await ws.send_json({"type": "ai_in"})
            await next_of(ws, "event", [], kind="ai_in")
            for _ in range(100):
                await asyncio.sleep(0.02)
                if len(kept.notes) == 2:
                    break
            await asyncio.sleep(0.1)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", [])

    asyncio.run(scenario())
    assert kept.lines == [(0.0, "Speaker 2: The keynote opened with a long story about the lab."),
                          (20.0, "Speaker 3: It ran long."), (30.0, "Speaker 2: Then the panel began.")]
    assert kept.gone == [(21.0, "Atin: How do I end a session?")]         # the held one never reached the listener
    assert kept.order == ["Speaker 2: The keynote opened with a long story about the lab.", "Speaker 3: It ran long.",
                          "Atin: How do I end a session?", JOINED, "Speaker 2: Then the panel began.",
                          "(the voices labeled Speaker 4 and Atin above are one voice: Atin)"]   # held, then in order


def test_the_real_listener_forgets_a_line_under_its_speakers_name():
    """(w12 and w13 together) The engine itself: a line it holds as `Name: text`, and the row an earlier request
    sent it in, go by the labeled text the server keeps; a line that only begins the same, and a note, stay."""
    e = flistener.Engine(canon=hcanon.canon_from_text(CANON), realm="personal", canon_name="private",
                         agent="gregorovich", config=DECIDE, backend=Script("claude-haiku-5-5", []))
    asked = speakers.labeled(" How do I end a session? ", "Atin")
    assert asked == "Atin: How do I end a session?" and speakers.labeled("Mm.", None) == "Mm."
    assert speakers.labeled("  ", "Atin") == "  "                         # no words: no name either
    e.messages = [{"role": "user", "content": [{"type": "text", "text":
                   "<transcript>\n[00:05] Speaker 2: How do I end a session? He asked twice.\n"
                   "[00:09] Atin: How do I end a session?\n</transcript>"}]}]
    renamed = "(the voice labeled Speaker 2 above gave its name: it is Mara Quillfeather from here on)"
    e.note(11.0, renamed)
    e.heard(12.0, 14.0, speakers.labeled("How do I end a session? Ask it.", "Mara Quillfeather"), 0.0)
    e.heard(15.0, 17.0, asked, 0.0)
    e.forget([(9.0, asked), (15.0, asked)])
    text = e.messages[0]["content"][0]["text"]
    assert "[00:05] Speaker 2: How do I end a session? He asked twice." in text, text
    assert "[00:09] Atin:" not in text and f"[00:09] {flistener.FORGOTTEN}" in text
    assert e.lines == [(11.0, renamed), (12.0, "Mara Quillfeather: How do I end a session? Ask it.")]


def test_a_line_given_back_late_goes_to_the_room_under_the_name_its_voice_has_by_then(tmp_path, monkeypatch):
    """(w14 and w13 together) A line a lone "My day." took and the read gave back: the room's listener gets it under
    the name its voice was given while it was kept, never the label that name replaced."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    kept = Kept()

    async def scenario() -> None:
        hub = server.Hub(None, lambda info: flistener.SessionListener(kept))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            live = hub.live[(await next_of(ws, "started", []))["session_id"]]
            theirs = {"final": True, "speaker": "s2", "speaker_name": "Speaker 2"}
            await live.emit_line(theirs | {"text": "Good evening, everyone.", "audio_start": 0.0, "audio_end": 2.0})
            for _ in range(100):
                await asyncio.sleep(0.02)
                if kept.lines:
                    break
            tid = next(iter(live.room_fed))
            room_line = {"text": "Good evening, everyone.", "audio_start": 0.0, "audio_end": 2.0} | theirs
            msg = {"id": tid, "text": "Good evening, everyone.", "audio_start": 0.0, "audio_end": 2.0, "final": True,
                   "emitted_at": "2026-12-03T02:00:00.000-08:00"} | {k: theirs[k] for k in ("speaker", "speaker_name")}
            kept.lines.clear()
            kept.order.clear()
            live.room_fed.clear()
            live.withheld[tid] = (msg, room_line)                         # as if "My day." had taken it
            await live.emit_line(theirs | {"text": "My name is Mara Quillfeather.", "audio_start": 3.0,
                                           "audio_end": 5.0})
            await live.give_back(tid)
            for _ in range(100):
                await asyncio.sleep(0.02)
                if len(kept.lines) == 2:
                    break
            assert live.room_fed[tid] == (0.0, "Mara Quillfeather: Good evening, everyone.")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", [])

    asyncio.run(scenario())
    assert kept.order == ["(the voice labeled Speaker 2 above gave its name: it is Mara Quillfeather from here on)",
                          "Mara Quillfeather: My name is Mara Quillfeather.",
                          "Mara Quillfeather: Good evening, everyone."]


# --- the Merge Captain's review at 32ab44a: five repairs, each with its test ---------------------------------------

def test_a_newcomers_short_introduction_does_not_rename_the_voice_beside_it(tmp_path):
    """Anna talks for 5 s; Mara walks up and says who she is in a second and a half, in the same chunk. Her stretch is
    too short to open a voice and is handed to Anna's: it may carry that label, never the right to name it."""
    level = {"atin": 0.10, "anna": 0.20, "mara": 0.40}
    eye = np.eye(8)
    vec = {"atin": eye[0], "anna": eye[1], "mara": voices.unit(0.32 * eye[1] + np.sqrt(1 - 0.32 ** 2) * eye[2])}

    def sound(who: str, seconds: float, seed: int = 0) -> np.ndarray:
        rng = np.random.default_rng(seed + len(who))
        return (level[who] * np.sign(rng.standard_normal(int(seconds * RATE)))).astype(np.float32)

    def embed(samples: np.ndarray) -> np.ndarray | None:
        if len(samples) < voices.MIN_SAMPLES:
            return None
        loud = np.abs(np.asarray(samples))
        mix = sum(float(np.mean(np.isclose(loud, lv, atol=0.01))) * vec[w] for w, lv in level.items())
        return voices.unit(mix) if np.any(mix) else None

    (tmp_path / "people.json").write_text(json.dumps({"people": PEOPLE}))
    names = speakers.Names(fp.load(tmp_path / "people.json"))
    d = diarize.Diarizer(embed, [voices.Voice("atin", "Atin", eye[0])])
    shown: dict[str, str] = {}
    rows: list[tuple[str, str | None, bool]] = []

    def say(n: int, text: str, *parts: np.ndarray) -> None:
        engine = Words(text, d)
        chunk = chunk_of(*parts)
        for k, ln in enumerate(engine.transcribe(chunk, done(engine.spans(chunk)))):
            names.hear(f"t{n}.{k}", ln.speaker, d.roster.name(ln.speaker), ln.text, own=ln.own)
            shown[f"t{n}.{k}"] = ln.text
            rows.append((ln.text, ln.speaker, ln.own))

    say(1, "So the phone listens and the cards come to me.", sound("atin", 5.0))
    say(2, "And you trust what it tells you about people? I would not.", sound("anna", 6.0))
    say(3, "It gets names wrong all the time in my experience honestly. Hi, I'm Mara Quillfeather.",
        sound("anna", 5.0, 1), sound("mara", 1.5))
    by_name = {shown[i]: names.names.get(v) for i, v in names.lines.items()}
    assert by_name["And you trust what it tells you about people? I would not."] == "Speaker 2", by_name
    assert "Mara Quillfeather" not in by_name.values(), by_name
    assert rows[-1][0].endswith("I'm Mara Quillfeather.") and rows[-1][1:] == ("s2", False), rows   # hers, unvouched


def test_a_voice_taken_from_its_neighbour_names_no_one_and_the_mark_stays_with_the_server(tmp_path, monkeypatch):
    """The mark on a row (`speaker_own` false): the line keeps the label, gives no name, and the mark reaches neither
    the clients, the files nor the listener."""
    names = speakers.Names(None)
    names.hear("t1", "s2", "Speaker 2", "Hello there.")
    who, said = names.hear("t2", "s2", "Speaker 2", "My name is Bo Diaz.", own=False)
    assert (who, said) == ({"speaker": "s2", "speaker_name": "Speaker 2"}, [])
    names.hear("t2b", "atin", "Atin", "Sorry, your name again?")
    who, said = names.hear("t3", "s2", "Speaker 2", "My name is Bo Diaz.")       # said by the voice itself: it stands
    assert who == {"speaker": "s2", "speaker_name": "Bo Diaz"} and len(said) == 1
    assert "speaker_own" in server.VOICE_KEYS

    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    kept = Kept()

    async def scenario() -> list[dict]:
        hub = server.Hub(None, lambda info: flistener.SessionListener(kept))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            live = hub.live[(await next_of(ws, "started", seen))["session_id"]]
            line = {"final": True, "speaker": "s2", "speaker_name": "Speaker 2"}
            await live.emit_line(line | {"text": "It gets names wrong.", "audio_start": 0.0, "audio_end": 5.0})
            await live.emit_line(line | {"text": "Hi, my name is Bo Diaz.", "audio_start": 5.0, "audio_end": 6.5,
                                         "speaker_own": False})
            await next_of(ws, "transcript", seen, text="Hi, my name is Bo Diaz.")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", seen)
            return seen

    seen = asyncio.run(scenario())
    lines = [m for m in seen if m["type"] == "transcript"]
    assert [(m["speaker"], m["speaker_name"]) for m in lines] == [("s2", "Speaker 2"), ("s2", "Speaker 2")]
    assert not [m for m in seen if m["type"] == "event" and m.get("kind") == "speakers"]
    assert all("speaker_own" not in m for m in lines)
    assert kept.order == ["Speaker 2: It gets names wrong.", "Speaker 2: Hi, my name is Bo Diaz."]


def file_of(tmp_path, *entries: dict) -> fp.People:
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": list(entries)}))
    return fp.load(path)


def test_three_sentence_shapes_that_named_a_voice_wrongly_name_no_one(tmp_path):
    ppl = file_of(tmp_path, *({"slug": "-".join(n.lower().split()), "name": n} for n in (
        "Marlow Prentice", "Grace Lin", "Will Harper", "Ronan Varga", "Mark Stone")))
    marlow, grace, varga = (("Marlow Prentice", "marlow-prentice"), ("Grace Lin", "grace-lin"),
                            ("Ronan Varga", "ronan-varga"))
    # a quote after a full stop: the sentence before reports someone's words
    for told in ("He walks up and says. I'm Marlow Prentice.", "She was like. I'm Marlow Prentice.",
                 "And then he goes. Hi, I'm Marlow Prentice.", "So he told me. Hi. I'm Marlow Prentice.",
                 "The email read. Hello, my name is Marlow Prentice."):
        assert speakers.says_who(told, ppl) is None, told
    for told in ("That's what he said. I'm Marlow Prentice.", "And she's like. I'm Marlow Prentice.",
                 "Then somebody asked. Hi, I'm Marlow Prentice."):
        assert speakers.says_who(told, ppl) is None, told
    # ... and so may any sentence before it that is more than a greeting: the rule lists what may come before
    for told in ("The guy said. I'm Marlow Prentice.", "Then Bob said. Hi, I'm Marlow Prentice.",
                 "He introduced himself. Hi, I'm Marlow Prentice.", "He texted me. Hi, I'm Marlow Prentice.",
                 "He yelled. I'm Marlow Prentice.", "Quote. I'm Marlow Prentice.", "He said hi. I'm Marlow Prentice.",
                 "And she goes. Oh my God. I'm Marlow Prentice.", "Nice talk. I'm Marlow Prentice.",
                 "I liked what you said. Hi, I'm Marlow Prentice."):
        assert speakers.says_who(told, ppl) is None, told
    for said in ("Hello. I'm Marlow Prentice.", "Oh, hi there. Nice to meet you. I'm Marlow Prentice.",
                 "Thanks, everyone. Good evening. My name is Marlow Prentice."):
        assert speakers.says_who(said, ppl) == marlow, said
    # every first-person name in the line counts, the ones that do not open their sentence too
    for told in ("Thanks. I'm Grace Lin, and I'm Will Harper.", "I'm Grace Lin. I'm Will Harper.",
                 "Hi, I'm Grace Lin and he said I'm Will Harper."):
        assert speakers.says_who(told, ppl) is None, told
    assert speakers.says_who("Thanks. I'm Grace Lin, and I'm Canadian.", ppl) == grace
    assert speakers.says_who("I'm Grace Lin. Yes, I'm Grace Lin.", ppl) == grace
    # a whole name needs its clause to end, as a first name does
    for told in ("I'm Ronan Varga pilled.", "I'm Ronan Varga adjacent, I guess.", "I'm Mark Stone cold sure.",
                 "I am Marlow Prentice curious."):
        assert speakers.says_who(told, ppl) is None, told
    for told in ("I'm Ronan Varga.", "I'm Ronan Varga, I work on lichens.", "I'm Ronan Varga from Halden.",
                 "I'm Ronan Varga and I study form.", "I'm Ronan Varga"):
        assert speakers.says_who(told, ppl) == varga, told


@pytest.mark.parametrize("listed", ["Mara Quillfeather, @mara on X", "Mara Quillfeather [she/her]",
                                    "Mara Quillfeather / Anthropic", "Mara Quillfeather | Anthropic",
                                    "Mara \"Quill\" Quillfeather", "Mara Quillfeather (Mars), @mara"])
@pytest.mark.parametrize("opening", ["I'm", "Hi, I am", "My name is"])
def test_a_name_the_people_file_decorates_names_its_voice_as_the_card_shows_it(tmp_path, listed, opening):
    """An attendee listed with a handle, a note in brackets or an affiliation after a slash or a pipe is still that
    person when they say their plain name, and the voice shows under the name their card shows."""
    plain = file_of(tmp_path, {"slug": "mara-quillfeather", "name": listed, "kind": "attendee"})
    assert speakers.says_who(f"{opening} Mara Quillfeather.", plain) == ("Mara Quillfeather", "mara-quillfeather")
    assert speakers.says_who(f"{opening} Mara Quill.", plain) != ("Mara Quillfeather", "mara-quillfeather")
    shown = file_of(tmp_path, {"slug": "mara-quillfeather", "name": listed, "kind": "attendee", "shown_as": "Mara Q."})
    assert speakers.says_who(f"{opening} Mara Quillfeather.", shown) == ("Mara Q.", "mara-quillfeather")
    names = speakers.Names(plain)
    names.hear("t1", "s2", "Speaker 2", "Hello there.")
    who, said = names.hear("t2", "s2", "Speaker 2", f"{opening} Mara Quillfeather.")
    assert who == {"speaker": "s2", "speaker_name": "Mara Quillfeather"}
    assert [(e["why"], e["person"], e["names"]) for e in said] == [
        ("introduced", "mara-quillfeather", {"s2": "Mara Quillfeather"})]          # t1 follows by the event


def test_a_claimed_question_held_while_out_leaves_its_voice_corrections_for_the_listener(tmp_path, monkeypatch):
    """His question to the app, transcribed while the agent is out, comes with what its chunk showed about the
    voices (two were one). "App question." then claims it: the question never reaches the room's listener, and the
    correction reaches it once."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    kept = Kept()

    async def scenario() -> None:
        hub = server.Hub(None, lambda info: flistener.SessionListener(kept))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            live = hub.live[(await next_of(ws, "started", seen))["session_id"]]
            his = {"final": True, "speaker": "atin", "speaker_name": "Atin"}
            await live.emit_line({"text": "The keynote opened with a long story.", "audio_start": 0.0, "audio_end": 5.0,
                                  "final": True, "speaker": "s2", "speaker_name": "Speaker 2"})
            await live.emit_line({"text": "It ran long.", "audio_start": 5.0, "audio_end": 6.0, "final": True,
                                  "speaker": "s3", "speaker_name": "Speaker 3"})
            for _ in range(100):
                await asyncio.sleep(0.02)
                if len(kept.lines) == 2:
                    break
            await ws.send_json({"type": "ai_out"})
            await next_of(ws, "event", seen, kind="ai_out")
            await live.emit_line(his | {"text": "How do I end a session?", "audio_start": 7.0, "audio_end": 9.0,
                                        "same": {"s3": "s2"}})
            await live.emit_line(his | {"text": "App question.", "audio_start": 9.5, "audio_end": 10.5})
            await ws.send_json({"type": "ai_in"})
            await next_of(ws, "event", seen, kind="ai_in")
            for _ in range(100):
                await asyncio.sleep(0.02)
                if kept.notes:
                    break
            await asyncio.sleep(0.1)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", seen)
            assert [e["why"] for e in seen if e["type"] == "event" and e.get("kind") == "speakers"] == ["same_voice"]

    asyncio.run(scenario())
    assert kept.order == ["Speaker 2: The keynote opened with a long story.", "Speaker 3: It ran long.", JOINED]


def as_the_protocol_says(messages: list[dict]) -> dict[str, tuple]:
    """What a client that kept `messages` shows (PROTOCOL.md, `speakers`): each line in `lines` takes that voice,
    then every line shows under `names[its voice]`. The phone's rule (`AppModel.speakersChanged`)."""
    lines: dict[str, list] = {}
    for m in messages:
        if m.get("type") == "transcript" and m["id"] not in lines:
            lines[m["id"]] = [m.get("speaker"), m.get("speaker_name")]
        elif m.get("type") == "event" and m.get("kind") == "speakers":
            for i, row in lines.items():
                if i in m["lines"]:
                    row[0] = m["lines"][i]
                if row[0] in m["names"]:
                    row[1] = m["names"][row[0]]
    return {i: tuple(v) for i, v in lines.items()}


@pytest.mark.parametrize("away_for", ["same_voice", "introduced"])
def test_a_phone_that_was_away_for_a_speakers_event_learns_of_it_on_resume(tmp_path, monkeypatch, away_for):
    """The connection drops while speech-to-text is a moment behind: a `speakers` event goes out to no one. When the
    phone resumes it is sent every correction of the session at once (`why: "resumed"`), so the lines it kept end
    as the files say; sent twice (a second resume), it changes nothing, and it is never written."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    (tmp_path / "people.json").write_text(json.dumps({"people": PEOPLE}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    kept = Kept()

    async def scenario() -> list[dict]:
        hub = server.Hub(None, lambda info: flistener.SessionListener(kept))
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            sid = (await next_of(ws, "started", seen))["session_id"]
            live = hub.live[sid]
            say = {"final": True, "audio_start": 0.0, "audio_end": 1.0}
            await live.emit_line(say | {"text": "Hi, I'm Atin.", "speaker": "atin", "speaker_name": "Atin"})
            await live.emit_line(say | {"text": "Good to meet you.", "speaker": "s2", "speaker_name": "Speaker 2"})
            await live.emit_line(say | {"text": "It starts at two.", "speaker": "s3", "speaker_name": "Speaker 3"})
            await next_of(ws, "transcript", seen, text="It starts at two.")
            await ws.close()                                  # the phone's connection drops ...
            await asyncio.sleep(0.1)
            if away_for == "same_voice":                      # ... and what comes next goes out to no one
                await live.emit_line(say | {"text": "Through Sunday.", "speaker": "atin", "speaker_name": "Atin",
                                            "same": {"s3": "s2"}})
            else:
                await live.emit_line(say | {"text": "I'm Mara Quillfeather.", "speaker": "s2",
                                            "speaker_name": "Speaker 2"})
            for _ in range(2):                                # back, and back again
                ws = await client.ws_connect("/ws")
                await ws.send_json({"type": "resume", "session_id": sid})
                await next_of(ws, "status", seen)
                await asyncio.sleep(0.2)
                if _ == 0:
                    await ws.close()
                    await asyncio.sleep(0.1)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", seen)
            return seen

    seen = asyncio.run(scenario())
    d = next((tmp_path / "home" / "personal" / "sessions").glob("*/*"))
    rows = [json.loads(x) for x in (d / "transcript.jsonl").read_text().splitlines()]
    events = [json.loads(x) for x in (d / "events.jsonl").read_text().splitlines()]
    truth = {r["id"]: (r.get("speaker"), r.get("speaker_name")) for r in speakers.resolved(rows, events)}
    phone = as_the_protocol_says(seen)
    assert len(phone) == 3 and {i: truth[i] for i in phone} == phone
    assert truth["t2"] == ("s2", "Mara Quillfeather" if away_for == "introduced" else "Speaker 2")
    assert truth["t3"][0] == ("s2" if away_for == "same_voice" else "s3")
    assert [e["why"] for e in events if e.get("kind") == "speakers"] == [away_for]   # the snapshot is not written
    assert [e["why"] for e in seen if e["type"] == "event" and e.get("kind") == "speakers"] == ["resumed", "resumed"]


def test_one_message_tells_a_client_where_every_voice_stands_now():
    """`Names.now`: applied to lines as first told, or as any earlier event left them, it gives what the events in
    order give; a session no event ever changed has none; a revived session gives the same."""
    names = speakers.Names(None)
    rows, events = [], []

    def hear(tid: str, voice: str, text: str, same: dict | None = None) -> None:
        details = names.same(same or {}) if same else []
        who, said = names.hear(tid, voice, "Atin" if voice == "atin" else f"Speaker {voice[1:]}", text)
        events.extend({"type": "event", "kind": "speakers", **d} for d in details + said)
        rows.append({"type": "transcript", "id": tid, **who})

    hear("t1", "atin", "Hello.")
    hear("t2", "s2", "Hello there.")
    assert names.now() is None
    hear("t3", "s3", "It starts at two.")
    hear("t4", "s2", "My name is Bo Diaz.")
    hear("t5", "s4", "Is it far?")
    hear("t6", "atin", "No.", same={"s3": "s2", "s4": "atin"})
    truth = [(r["speaker"], r["speaker_name"]) for r in speakers.resolved(rows, events)]
    assert truth == [("atin", "Atin"), ("s2", "Bo Diaz"), ("s2", "Bo Diaz"), ("s2", "Bo Diaz"), ("atin", "Atin"),
                     ("atin", "Atin")]
    now = {"type": "event", "kind": "speakers", **names.now()}
    assert (now["why"], now["lines"]) == ("resumed", {"t3": "s2", "t5": "atin"})
    for had in range(len(events) + 1):                       # a client that had the first `had` events, then this one
        assert list(as_the_protocol_says(rows + events[:had] + [now]).values()) == truth, had
    revived = speakers.Names(None)
    revived.restore(rows, events)
    assert revived.now() == names.now()


def test_the_gated_listener_reads_who_spoke_and_forgets_a_claimed_line_under_its_name():
    """(W13 Jev and this together) With the gate on, the models read `Name: text` and the notes as the plain listener
    does, Jev reads the words alone, and a line his words to the app claim, which the server keeps as the models
    hold it, leaves all three."""
    rig = Rig("jev")
    listener = rig.listener
    listener.set_mode("talk")
    note = "(the voice labeled Speaker 2 above gave its name: it is Mara Quillfeather from here on)"
    claimed = (GATE_TALK[3][0], speakers.labeled(GATE_TALK[3][2], "Mara Quillfeather"))

    async def go() -> None:
        for k, (start, end, text) in enumerate(GATE_TALK[:4]):
            line = {"text": text, "audio_start": start, "audio_end": end, "final": True, "speaker": "s2",
                    "speaker_name": "Speaker 2" if k < 2 else "Mara Quillfeather"}
            await listener.heard(line | ({"voices": [note]} if k == 2 else {}), end)
        await listener.heard(server.voice_notes(GATE_TALK[3][1], ["(a note that comes with no line)"]), 50.0)
        await listener.settle()
        listener.forget([claimed])
        await listener.finish()

    asyncio.run(go())
    assert [text for _, _, text in listener.lines] == [t[2] for t in GATE_TALK[:3]]          # Jev: the words alone
    for engine in (rig.engine, listener.shadow):
        read = json.dumps(engine.messages) + json.dumps(engine.lines)
        assert f"Speaker 2: {GATE_TALK[0][2]}" in read and f"Mara Quillfeather: {GATE_TALK[2][2]}" in read
        assert note in read and "(a note that comes with no line)" in read
        assert GATE_TALK[3][2] not in read


def test_where_a_line_may_be_giving_a_name():
    """`speakers.naming`: each sentence that holds a first-person phrase before something that reads as a name, wider
    than the rule that names (a report, a second name): those are heard again by their sound too."""
    text = "It gets names wrong. Hi, I'm Mara Quillfeather. He says I'm Bo Diaz, and I'm tired. My name is Ana."
    assert [text[a:b] for a, b in speakers.naming(text)] == [
        "Hi, I'm Mara Quillfeather", "He says I'm Bo Diaz, and I'm tired", "My name is Ana."]
    assert speakers.naming("I'm tired of it. So am I.") == []
    for whole in ("Hi, I'm Dr. Mara Quill. And you?", "I'm Petra J. Brandt. Hello."):   # a full stop inside the name
        (a, b), = speakers.naming(whole)
        assert whole[a:b] in ("Hi, I'm Dr. Mara Quill", "I'm Petra J. Brandt"), whole[a:b]
    assert speakers.naming("") == []


def test_a_stretch_vouches_for_its_words_only_by_its_own_sound(monkeypatch):
    """`Diarizer.own_words`: a second of sound at least, close to the voice as it stood before the chunk and to the
    rest of its own line; a stretch that is someone else's, or mostly so, or too short to tell, vouches for nothing."""
    level = {"anna": 0.20, "mara": 0.40}
    eye = np.eye(8)
    vec = {"anna": eye[1], "mara": voices.unit(0.32 * eye[1] + np.sqrt(1 - 0.32 ** 2) * eye[2])}

    def sound(who: str, seconds: float) -> np.ndarray:
        rng = np.random.default_rng(len(who))
        return (level[who] * np.sign(rng.standard_normal(int(seconds * RATE)))).astype(np.float32)

    def embed(samples: np.ndarray) -> np.ndarray | None:
        if len(samples) < voices.MIN_SAMPLES:
            return None
        loud = np.abs(np.asarray(samples))
        mix = sum(float(np.mean(np.isclose(loud, lv, atol=0.01))) * vec[w] for w, lv in level.items())
        return voices.unit(mix) if np.any(mix) else None

    def sec(a: float, b: float) -> tuple[int, int]:
        return int(a * RATE), int(b * RATE)

    d = diarize.Diarizer(embed, [])
    first = np.concatenate([sound("anna", 6.0)])
    assert [s.speaker for s in d.spans(first, 0.0)] == ["s1"]
    assert d.own_words(first, "s1", sec(0.0, 6.0), sec(0.0, 6.0))        # all the session has heard of the voice
    chunk = np.concatenate([sound("anna", 5.0), sound("mara", 1.5)])
    assert [s.speaker for s in d.spans(chunk, 6.0)] == ["s1"]             # one span, hers at its edge
    whole = sec(0.0, 6.5)
    assert d.own_words(chunk, "s1", sec(1.0, 3.0), whole)                 # Anna, in Anna's line
    assert not d.own_words(chunk, "s1", sec(5.0, 6.5), whole)             # Mara: not the voice of the line
    assert not d.own_words(chunk, "s1", sec(4.77, 6.5), whole)            # ... nor with a word of Anna's before her
    assert not d.own_words(chunk, "s1", sec(2.0, 2.9), whole)             # under a second: too short to tell
    assert not d.own_words(chunk, "s1", sec(9.0, 12.0), whole)            # outside the chunk: nothing to hear
    # a voice with nothing before this chunk is vouched by the rest of its line alone
    fresh = diarize.Diarizer(embed, [])
    fresh.spans(chunk, 0.0)
    assert fresh.before == {} and not fresh.own_words(chunk, "s1", sec(5.0, 6.5), whole)
    assert fresh.own_words(chunk, "s1", sec(1.0, 3.0), whole)
    # and speech-to-text asks only where a name could be given, and never without the sound
    said = "It gets names wrong all the time in my experience honestly. Hi, I'm Mara Quillfeather."
    engine = Words(said, fresh)                                           # her sentence falls on her sound
    part = diarize.Piece(said, 0.0, 6.5, "s1", engine._run(chunk)[0]["words"])
    assert engine._own(part, None, 0.0) is False and engine._own(part, chunk, 0.0) is False
    hers = "Hi, I'm Anna Lindqvist. " + said.split(". ")[0] + "."         # and Anna's own, on Anna's: it may name her
    part = diarize.Piece(hers, 0.0, 5.0, "s1", Words(hers, fresh)._run(chunk[:5 * RATE])[0]["words"])
    assert engine._own(part, chunk, 0.0) is True
    # it is heard on the voice thread, like every embedding; a voice thread still busy vouches for nothing
    on: list[str] = []
    heard = fresh.own_words
    monkeypatch.setattr(fresh, "own_words", lambda *a: (on.append(threading.current_thread().name), heard(*a))[1])
    assert engine._own(part, chunk, 0.0) is True and on[0].startswith(voices.VOICE_THREAD)
    release = threading.Event()
    busy = voices.VOICE.submit(release.wait, 5.0)
    monkeypatch.setattr(stt, "VOUCH_WAIT_S", 0.05)
    try:
        assert engine._own(part, chunk, 0.0) is False and len(on) == 1
    finally:
        release.set()
        busy.result(timeout=5.0)
    assert engine._own(diarize.Piece("It gets names wrong.", 0.0, 6.5, "s1"), None, 0.0) is True
    assert engine._own(diarize.Piece("I'm Bo Diaz.", 0.0, 6.5, "atin"), None, 0.0) is True   # never renamed anyway


# --- the fresh review of those repairs (Dec 3, 4:28 AM): more ways to a wrong name, and a crash --------------------

class StandIn:
    """A stand-in room: Atin (enrolled), Anna and Mara, told apart by loudness; Mara's voice is `cos` close to
    Anna's. `say` runs one chunk through the engine and the names, and returns its lines as (text, voice, own)."""

    LEVEL = {"atin": 0.10, "anna": 0.20, "mara": 0.40}

    def __init__(self, tmp_path, cos: float = 0.32) -> None:
        eye = np.eye(8)
        self.vec = {"atin": eye[0], "anna": eye[1],
                    "mara": voices.unit(cos * eye[1] + np.sqrt(1 - cos ** 2) * eye[2])}
        (tmp_path / "people.json").write_text(json.dumps({"people": PEOPLE}))
        self.names = speakers.Names(fp.load(tmp_path / "people.json"))
        self.diarizer = diarize.Diarizer(self.embed, [voices.Voice("atin", "Atin", eye[0])])
        self.count = 0

    def sound(self, who: str, seconds: float, seed: int = 0) -> np.ndarray:
        rng = np.random.default_rng(seed + len(who))
        return (self.LEVEL[who] * np.sign(rng.standard_normal(int(seconds * RATE)))).astype(np.float32)

    def embed(self, samples: np.ndarray) -> np.ndarray | None:
        if len(samples) < voices.MIN_SAMPLES:
            return None
        loud = np.abs(np.asarray(samples))
        mix = sum(float(np.mean(np.isclose(loud, lv, atol=0.01))) * self.vec[w] for w, lv in self.LEVEL.items())
        return voices.unit(mix) if np.any(mix) else None

    def say(self, segments: list[dict], *parts: np.ndarray) -> list[tuple[str, str | None, bool]]:
        engine = Segments(segments, self.diarizer)
        chunk = chunk_of(*parts)
        self.count += 1
        lines = engine.transcribe(chunk, done(engine.spans(chunk)))
        for k, ln in enumerate(lines):
            self.names.hear(f"t{self.count}.{k}", ln.speaker, self.diarizer.roster.name(ln.speaker), ln.text,
                            own=ln.own)
        return [(ln.text, ln.speaker, ln.own) for ln in lines]

    def shown(self) -> set[str]:
        return {self.names.names[v] for v in self.names.lines.values()}


def timed(text: str, a: float, b: float) -> dict:
    """A segment whose words are spread evenly from `a` to `b` seconds of its chunk."""
    words = text.split()
    step = (b - a) / len(words)
    return {"text": " " + text, "start": a, "end": b, "words": [
        {"word": " " + w, "start": a + i * step, "end": a + (i + 1) * step} for i, w in enumerate(words)]}


def test_a_voice_first_heard_in_this_chunk_is_named_only_by_the_span_that_opened_it(tmp_path):
    """Anna is new in this chunk; Atin speaks; then Mara, whose second and a half is close enough to be given Anna's
    voice (0.46, over SAME) and stands as a line of its own. The voice has nothing from before the chunk and the
    line has no other words, and still "Hi, I'm Mara Quillfeather." must not name Anna: all the session has heard
    of the voice is the span that opened it, and only words inside that span may name it."""
    room = StandIn(tmp_path, cos=0.46)
    lines = room.say([timed("We ran the numbers twice and it held.", 0.0, 3.5), timed("Oh and who is this?", 3.5, 5.5),
                      timed("Hi, I'm Mara Quillfeather.", 5.5, 7.0)],
                     room.sound("anna", 3.5), room.sound("atin", 2.0), room.sound("mara", 1.5))
    assert [(v, own) for _, v, own in lines] == [("s2", True), ("atin", True), ("s2", False)], lines
    assert room.shown() == {"Speaker 2", "Atin"}
    # a voice opened by the very stretch that says its name is all the session has heard of it: it is named
    fresh = StandIn(tmp_path)
    lines = fresh.say([timed("Hi, I'm Mara Quillfeather and I work on shared memory.", 0.0, 4.0)],
                      fresh.sound("mara", 4.0))
    assert lines[0][1:] == ("s2", True) and fresh.shown() == {"Mara Quillfeather"}
    # and a voice the diarizer has never opened vouches for nothing
    assert not fresh.diarizer.own_words(fresh.sound("mara", 4.0), "s9", (0, 3 * RATE), (0, 4 * RATE))


def test_a_voice_that_took_in_a_newcomer_is_still_heard_as_it_first_was(tmp_path):
    """Mara's short turns are close enough to Anna's to be read inside Anna's spans, twice, and Anna's voice drifts
    toward hers. When Mara then says who she is, alone on her line, the voice as it stands would vouch for her; the
    span that first opened it does not (it must be at least FOUNDED close: a voice the opening span itself would
    not take as the same is not the voice's)."""
    room = StandIn(tmp_path, cos=0.41)
    room.say([timed("And you trust what it tells you about people? I would not.", 0.0, 6.0)], room.sound("anna", 6.0))
    for n in (2, 3):
        room.say([timed("We tried it last spring and the names were fine. Right, mostly fine.", 0.0, 5.0)],
                 room.sound("anna", 3.0, n), room.sound("mara", 2.0, n))
    drifted = float(room.diarizer.roster.speakers["s2"].centroid() @ room.vec["mara"])
    assert drifted >= diarize.VOUCH and diarize.FOUNDED > float(room.diarizer.founded["s2"] @ room.vec["mara"]), drifted
    room.names.hear("t9", "atin", "Atin", "And who is this?")
    lines = room.say([timed("Hi, I'm Mara Quillfeather.", 0.0, 1.6)], room.sound("mara", 1.6, 9))
    assert lines == [("Hi, I'm Mara Quillfeather.", "s2", False)] and "Mara Quillfeather" not in room.shown()


def test_a_segment_whisper_timed_no_word_of_vouches_for_nothing(tmp_path):
    """Whisper sometimes times no word of a segment: it is cut as one word as long as the segment, so there is no
    telling where in it the "I'm ..." was said. It is not heard again, and names no one."""
    room = StandIn(tmp_path)
    room.say([timed("And you trust what it tells you about people? I would not.", 0.0, 6.0)], room.sound("anna", 6.0))
    text = "It gets names wrong all the time in my experience honestly. Hi, I'm Mara Quillfeather."
    room.names.hear("t9", "atin", "Atin", "Does it?")
    lines = room.say([{"text": " " + text, "start": 0.0, "end": 6.5, "words": []}],
                     room.sound("anna", 5.0, 1), room.sound("mara", 1.5))
    assert lines == [(text, "s2", False)] and room.shown() == {"Speaker 2", "Atin"}
    # the same with Anna's own untimed introduction: still not vouched (a name missed, never a wrong one)
    room.names.hear("t10", "atin", "Atin", "And you are?")
    lines = room.say([{"text": " My name is Anna Lindqvist.", "start": 0.0, "end": 3.0, "words": []}],
                     room.sound("anna", 3.0, 2))
    assert lines == [("My name is Anna Lindqvist.", "s2", False)] and "Anna Lindqvist" not in room.shown()


def test_a_name_is_given_only_at_the_start_of_a_turn(tmp_path):
    """A story may be told in one line and quoted in the next ("He walks up and says." then "I'm Marlow Prentice."), so
    a voice names itself only where it has said nothing but greetings since another voice spoke."""
    ppl = file_of(tmp_path, {"slug": "marlow-prentice", "name": "Marlow Prentice"}, *PEOPLE)

    def told(names: speakers.Names, n: int, voice: str, text: str) -> str:
        label = "Atin" if voice == "atin" else f"Speaker {voice[1:]}"
        return names.hear(f"t{n}", voice, label, text)[0]["speaker_name"]

    names = speakers.Names(ppl)
    assert told(names, 1, "s2", "So he walks up to me and says.") == "Speaker 2"
    assert told(names, 2, "s2", "I'm Marlow Prentice.") == "Speaker 2"              # the story's next line
    assert told(names, 3, "atin", "Mm. Yeah.") == "Atin"                           # a greeting hands over no turn
    assert told(names, 4, "s2", "Hi, I'm Marlow Prentice.") == "Speaker 2"
    names.hear("t5", None, None, "What?")                                          # nor a line of no known voice
    assert told(names, 6, "s2", "My name is Marlow Prentice.") == "Speaker 2"
    again = speakers.Names(ppl)                          # a line with no voice holds back even a voice's first words
    again.hear("t1", None, None, "So he walks up to me and says.")
    assert told(again, 2, "s2", "I'm Marlow Prentice.") == "Speaker 2"
    # a newcomer's greeting, then the name: the turn is still at its start
    assert told(names, 7, "s3", "Oh, hello there.") == "Speaker 3"
    assert told(names, 8, "s3", "I'm Mara Quillfeather.") == "Mara Quillfeather"
    # asked, a voice answers at the start of its turn
    names = speakers.Names(ppl)
    told(names, 1, "s2", "We met last year in Lisbon.")
    assert told(names, 2, "s2", "I'm Marlow Prentice.") == "Speaker 2"
    told(names, 3, "atin", "Sorry, what was your name?")
    assert told(names, 4, "s2", "I'm Marlow Prentice.") == "Marlow Prentice"
    # the turn follows a voice through a join
    names = speakers.Names(ppl)
    told(names, 1, "s3", "So he walks up to me and says.")
    names.same({"s3": "s2"}, {"s2": "Speaker 2"})
    assert told(names, 2, "s2", "I'm Marlow Prentice.") == "Speaker 2"


def test_two_voices_that_gave_different_names_are_not_joined(tmp_path):
    """The voice model finds two voices to be one after each has said who it is, differently. The words and the
    voice model cannot both be right, so neither is shown: the lines keep their voices, both go back to their
    numbers for good, and a `speakers` event (`apart`) says so. An earlier wrong name does not outlive it."""
    names = speakers.Names(None)
    names.hear("t1", "s2", "Speaker 2", "My name is Ann Lee.")
    names.hear("t2", "s3", "Speaker 3", "My name is Bo Diaz.")
    names.hear("t3", "s3", "Speaker 3", "I work on boats.")
    before = dict(names.names)
    rows = [{"id": t, "speaker": v, "speaker_name": n} for t, v, n in (
        ("t1", "s2", "Ann Lee"), ("t2", "s3", "Bo Diaz"), ("t3", "s3", "Bo Diaz"))]
    told = names.same({"s3": "s2"})
    assert [(e["why"], e["speaker"], e["was"], e["lines"], e["names"]) for e in told] == [
        ("apart", "s2", "s3", {}, {"s2": "Speaker 2", "s3": "Speaker 3"})]
    assert names.take_apart() == [("s3", "s2")] and names.take_apart() == []
    assert names.lines == {"t1": "s2", "t2": "s3", "t3": "s3"}
    assert speakers.notes(told, before) == [
        "(a name above is no longer sure, the voice model heard two voices as one: Bo Diaz is Speaker 3 and Ann Lee "
        "is Speaker 2 from here on)"]
    names.hear("t4", "atin", "Atin", "Which of you is which?")
    who, said = names.hear("t5", "s2", "Speaker 2", "My name is Ann Lee.")   # it may hold two people: never named again
    assert (who["speaker_name"], said) == ("Speaker 2", [])
    events = [{"type": "event", "kind": "speakers", **e} for e in told]
    assert [(r["speaker"], r["speaker_name"]) for r in speakers.resolved(rows, events)] == [
        ("s2", "Speaker 2"), ("s3", "Speaker 3"), ("s3", "Speaker 3")]
    revived = speakers.Names(None)
    revived.restore(rows, events)
    revived.hear("t4", "atin", "Atin", "Which of you is which?")
    assert revived.hear("t5", "s2", "Speaker 2", "My name is Ann Lee.")[0]["speaker_name"] == "Speaker 2"
    # a voice that gave a name and is then heard as the enrolled voice: its lines stay its own, under its number
    names = speakers.Names(None)
    names.hear("t1", "atin", "Atin", "Morning.")
    names.hear("t2", "s3", "Speaker 3", "My name is Bo Diaz.")
    told = names.same({"s3": "atin"}, {"atin": "Atin"})
    assert [(e["why"], e["lines"], e["names"]) for e in told] == [("apart", {}, {"atin": "Atin", "s3": "Speaker 3"})]
    assert names.lines == {"t1": "atin", "t2": "s3"}
    # the same name twice is one person: a first name alone, the whole name, the people file's person
    ppl = file_of(tmp_path, *PEOPLE)
    names = speakers.Names(ppl)
    names.hear("t1", "s2", "Speaker 2", "I'm Mara.")
    names.hear("t2", "s3", "Speaker 3", "Hi, I'm Mara Quillfeather.")
    assert (names.names, names.person) == ({"s2": "Mara", "s3": "Mara Quillfeather"},
                                           {"s2": "", "s3": "mara-quillfeather"})
    told = names.same({"s3": "s2"})
    assert [(e["why"], e["lines"], e["names"]) for e in told] == [
        ("same_voice", {"t2": "s2"}, {"s2": "Mara Quillfeather"})]
    assert names.person == {"s2": "mara-quillfeather"} and names.take_apart() == []
    # a voice with no name of its own still joins a named one, and a named one takes its name into an unnamed one
    names = speakers.Names(None)
    names.hear("t1", "s2", "Speaker 2", "My name is Ann Lee.")
    names.hear("t2", "s3", "Speaker 3", "It ran long.")
    names.hear("t3", "s4", "Speaker 4", "Hello.")
    assert [e["lines"] for e in names.same({"s3": "s2"})] == [{"t2": "s2"}]
    assert [e["names"] for e in names.same({"s2": "s4"})] == [{"s4": "Ann Lee"}]
    assert {names.names[v] for v in names.lines.values()} == {"Ann Lee"} and names.take_apart() == []


def test_a_supposition_after_a_greeting_names_no_one(tmp_path):
    """Whisper capitalises the first word of every sentence, so a capital after a greeting is not a name: "Okay. If
    I'm Sam Altman, ..." is a supposition. Only right after a greeting, in the same sentence, is a capitalised word
    the name of whoever is greeted."""
    ppl = file_of(tmp_path, {"slug": "sam-altman", "name": "Sam Altman"}, *PEOPLE)
    for said in ("Okay. If I'm Sam Altman, what do I do next?", "Thank you. If I'm Sam Altman, I raise.",
                 "Yeah. Imagine I'm Sam Altman.", "Okay. Suppose I'm Sam Altman.", "So. Say I'm Sam Altman.",
                 "Hey. Pretend I'm Sam Altman.", "Well, Because I'm Sam Altman.", "Hi Imagine, I'm Sam Altman.",
                 "Oh Bob. I'm Sam Altman.", "And so Then I'm Sam Altman."):
        assert speakers.says_who(said, ppl) is None, said
    sam = ("Sam Altman", "sam-altman")
    for said in ("Hi Atin, I'm Sam Altman.", "Thank you, Mara Lopez. I'm Sam Altman.",
                 "Good morning Atin. I'm Sam Altman.",
                 "Nice to meet you, Atin. I am Sam Altman.", "Okay. Hello. I'm Sam Altman."):
        assert speakers.says_who(said, ppl) == sam, said


def test_a_listeners_noise_ends_no_turn_and_an_untold_line_may_be_anyones(tmp_path):
    """Between a story and its quote the listener says "Mm-hmm."; or the story's own line went out with no voice.
    Neither gives the storyteller a new turn."""
    ppl = file_of(tmp_path, {"slug": "marlow-prentice", "name": "Marlow Prentice"}, *PEOPLE)

    def told(names: speakers.Names, n: int, voice: str | None, text: str) -> str | None:
        label = None if voice is None else "Atin" if voice == "atin" else f"Speaker {voice[1:]}"
        return names.hear(f"t{n}", voice, label, text)[0].get("speaker_name")

    for noise in ("Mm-hmm.", "Uh-huh.", "Mhm.", "Hmm.", "Huh.", "Wow.", "Oh wow.", "Really?", "Ha ha.", "Exactly.",
                  "Totally.", "True.", "Yeah, yeah.", "Okay."):
        names = speakers.Names(ppl)
        told(names, 1, "s2", "So he walks up to me at the bar and says.")
        told(names, 2, "atin", noise)
        assert told(names, 3, "s2", "I'm Marlow Prentice.") == "Speaker 2", noise
    names = speakers.Names(ppl)
    told(names, 1, "atin", "What happened at the party?")
    assert told(names, 2, None, "So he walks up to me and says.") is None       # no voice was told for the frame
    assert told(names, 3, "s2", "I'm Marlow Prentice.") == "Speaker 2"
    told(names, 4, None, "Mm.")                                                  # an untold noise changes nothing
    told(names, 5, "atin", "Wait, and what is your name?")
    assert told(names, 6, "s2", "I'm Marlow Prentice.") == "Marlow Prentice"
    # a word of its own keeps a voice in its turn, and ends no one else's
    names = speakers.Names(ppl)
    told(names, 1, "s2", "Quote.")
    assert told(names, 2, "s2", "I'm Marlow Prentice.") == "Speaker 2"
    # a line with no words at all is read as no words
    assert speakers.Names(ppl).hear("t1", "s2", "Speaker 2", None) == (
        {"speaker": "s2", "speaker_name": "Speaker 2"}, [])


def test_a_voice_that_has_spoken_is_named_only_in_answer(tmp_path):
    """Between a story and its quote a listener may say anything ("Oh my God.", "Go on.", "Then what?"), so for a
    voice that has already spoken, the start of a turn is not enough: the line before it must ask who someone is,
    or be an introduction. A voice's first words need no asking."""
    ppl = file_of(tmp_path, {"slug": "marlow-prentice", "name": "Marlow Prentice"}, *PEOPLE)

    def told(names: speakers.Names, n: int, voice: str, text: str) -> str:
        label = "Atin" if voice == "atin" else f"Speaker {voice[1:]}"
        return names.hear(f"t{n}", voice, label, text)[0]["speaker_name"]

    for reaction in ("Oh my God.", "Go on.", "Mm-hmm, go on.", "Of course.", "Then what?", "And then what?",
                     "You're kidding.", "For real?", "Makes sense.", "Is that right?", "That's hilarious.",
                     "No way, what did you do then?", "Say that again?", "What was his name?"):
        names = speakers.Names(ppl)
        told(names, 1, "s2", "So this guy walks up to me at the bar and says.")
        told(names, 2, "atin", reaction)
        assert told(names, 3, "s2", "I'm Marlow Prentice.") == "Speaker 2", reaction
    for ask in ("What's your name?", "Sorry, what was your name again?", "And you are?", "Who are you?",
                "Sorry, I didn't catch your name.", "Could you introduce yourself?", "What should I call you?",
                "I'm Atin, by the way.", "Hi, I'm Atin."):
        names = speakers.Names(ppl)
        told(names, 1, "s2", "I liked that talk a lot.")
        told(names, 2, "atin", ask)
        assert told(names, 3, "s2", "I'm Marlow Prentice.") == "Marlow Prentice", ask
    # a round of introductions: each answers the one before, whoever has spoken already
    names = speakers.Names(ppl)
    told(names, 1, "s2", "Shall we start?")
    told(names, 2, "s3", "Sure, I can go first.")
    assert told(names, 3, "s3", "I'm Mara Quillfeather.") == "Speaker 3"      # the middle of its turn
    told(names, 4, "atin", "Let's do introductions.")
    assert told(names, 5, "s3", "I'm Mara Quillfeather. I study shared memory.") == "Mara Quillfeather"
    assert told(names, 6, "s2", "I'm Marlow Prentice.") == "Marlow Prentice"
    # the answer may wait behind a listener's noise, not behind another line of its own
    names = speakers.Names(ppl)
    told(names, 1, "s2", "I liked that talk a lot.")
    told(names, 2, "atin", "What's your name?")
    told(names, 3, "s3", "Wow.")
    assert told(names, 4, "s2", "I'm Marlow Prentice.") == "Marlow Prentice"
    names = speakers.Names(ppl)
    told(names, 1, "s2", "I liked that talk a lot.")
    told(names, 2, "atin", "What's your name?")
    told(names, 3, "s3", "He asked me the same thing yesterday.")
    assert told(names, 4, "s2", "I'm Marlow Prentice.") == "Speaker 2"
    # quotation marks, where speech-to-text writes them, are its own word that the words are someone's
    for said in ('So, "Hi, I\'m Marlow Prentice."', 'Yeah, "Hi, I\'m Marlow Prentice."', '"Hi, I\'m Marlow Prentice."',
                 "“I'm Marlow Prentice.”"):
        assert speakers.says_who(said, ppl) is None, said


def test_a_voice_kept_apart_is_never_named_again_whatever_joins_it(tmp_path):
    """After the voice model and the voices' own words disagreed, neither voice is named again: not by its own
    words, not by a later voice that gives the same name and is joined into it, and not after a restart."""
    ppl = file_of(tmp_path, {"slug": "sam-altman", "name": "Sam Altman"}, *PEOPLE)
    names = speakers.Names(ppl)
    names.hear("t1", "s2", "Speaker 2", "Hi, I'm Petra J. Brandt.")
    names.hear("t2", "s3", "Speaker 3", "I'm Sam Altman.")
    assert (names.names["s2"], names.names["s3"]) == ("Petra J. Brandt", "Sam Altman")
    events = [{"type": "event", "kind": "speakers", **e} for e in names.same({"s3": "s2"})]
    assert [e["why"] for e in events] == ["apart"] and names.unsure == {"s2", "s3"}
    names.hear("t3", "s2", "Speaker 2", "We should raise more.")            # the voice model: s2; maybe Sam's words
    assert names.hear("t4", "s4", "Speaker 4", "Hi, I'm Petra J. Brandt.")[0]["speaker_name"] == "Petra J. Brandt"
    joined = names.same({"s4": "s2"})
    events += [{"type": "event", "kind": "speakers", **e} for e in joined]
    assert [(e["why"], e["lines"], e["names"]) for e in joined] == [
        ("same_voice", {"t4": "s2"}, {"s2": "Speaker 2", "s3": "Speaker 3"})]
    assert {names.names[v] for v in names.lines.values()} == {"Speaker 2", "Speaker 3"} and "s2" in names.unsure
    # both in one call, and a voice kept apart that is joined into another takes that one's name away too
    names = speakers.Names(ppl)
    names.hear("t1", "s2", "Speaker 2", "Hi, I'm Petra J. Brandt.")
    names.hear("t2", "s3", "Speaker 3", "I'm Sam Altman.")
    names.hear("t3", "s4", "Speaker 4", "Hi, I'm Petra J. Brandt.")
    names.same({"s3": "s2", "s4": "s2"})
    assert {names.names[v] for v in names.lines.values()} == {"Speaker 2", "Speaker 3"}
    names.hear("t5", "s5", "Speaker 5", "Hello, my name is Ann Lee.")
    assert names.names["s5"] == "Ann Lee"
    assert [(e["why"], e["names"]["s5"]) for e in names.same({"s3": "s5"})] == [("same_voice", "Speaker 5")]
    assert "s5" in names.unsure and names.hear("t6", "atin", "Atin", "What's your name?")
    assert names.hear("t7", "s5", "Speaker 5", "My name is Ann Lee.")[0]["speaker_name"] == "Speaker 5"
    # heard as the enrolled voice after that: no line of it moves to him
    assert names.same({"s5": "atin"}, {"atin": "Atin"}) == [] and names.take_apart()[-1] == ("s5", "atin")
    assert names.lines["t5"] == "s5" and names.names["s5"] == "Speaker 5"
    # the files say the same after a restart
    rows = [{"id": "t1", "speaker": "s2", "speaker_name": "Petra J. Brandt"},
            {"id": "t2", "speaker": "s3", "speaker_name": "Sam Altman"},
            {"id": "t3", "speaker": "s2", "speaker_name": "Speaker 2"},
            {"id": "t4", "speaker": "s4", "speaker_name": "Petra J. Brandt"}]
    assert [r["speaker_name"] for r in speakers.resolved(rows, events)] == ["Speaker 2", "Speaker 3", "Speaker 2",
                                                                           "Speaker 2"]
    revived = speakers.Names(ppl)
    revived.restore(rows, events)
    assert revived.unsure >= {"s2", "s3"}
    revived.hear("t8", "atin", "Atin", "What's your name?")
    assert revived.hear("t9", "s2", "Speaker 2", "I'm Petra J. Brandt.")[0]["speaker_name"] == "Speaker 2"
    revived.hear("t10", "s6", "Speaker 6", "Hi, I'm Petra J. Brandt.")
    revived.same({"s6": "s2"})
    assert {revived.names[v] for v in revived.lines.values()} == {"Speaker 2", "Speaker 3", "Atin"}


def test_a_voice_this_chunk_opened_is_heard_against_all_of_the_span_that_opened_it(tmp_path):
    """Anna makes two and a half seconds of sound speech-to-text writes no word for, then Mara says "Hi, I'm Mara
    Quillfeather.", and the voice model takes both for one span, which opens a voice. The line holds only Mara's
    words; the sound of the rest of the span is still asked, and it is not hers."""
    room = StandIn(tmp_path, cos=0.45)
    lines = room.say([timed("Hi, I'm Mara Quillfeather.", 2.6, 4.2)], room.sound("anna", 2.6), room.sound("mara", 1.6))
    assert len(room.diarizer.opened) == 1, room.diarizer.opened            # one span, one new voice
    assert [(v, own) for _, v, own in lines] == [("s2", False)], lines
    assert room.shown() == {"Speaker 2"}
    # the same span with all of it hers: it names her
    room = StandIn(tmp_path, cos=0.45)
    lines = room.say([timed("Hi, I'm Mara Quillfeather.", 2.6, 4.2)], room.sound("mara", 2.6),
                     room.sound("mara", 1.6, 1))
    assert [(v, own) for _, v, own in lines] == [("s2", True)] and room.shown() == {"Mara Quillfeather"}


def test_a_join_the_voices_own_names_contradict_reaches_everyone_as_no_name(tmp_path, monkeypatch, capsys):
    """Through the server: two voices each say who they are, then the voice model calls them one. The phone and the
    panel are sent the `speakers` event that takes both names back (`apart`), the listener is told in words, the
    log says so, and the files resolve to the same."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    (tmp_path / "people.json").write_text(json.dumps({"people": PEOPLE}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": [
        {"start": 0.0, "end": 0.4, "text": "My name is Ann Lee.", "voice": "s2", "voice_name": "Speaker 2"},
        {"start": 0.4, "end": 0.8, "text": "My name is Bo Diaz.", "voice": "s3", "voice_name": "Speaker 3"},
        {"start": 0.8, "end": 1.2, "text": "It ran long.", "voice": "s2", "voice_name": "Speaker 2",
         "same": {"s3": "s2"}},
        {"start": 1.2, "end": 1.6, "text": "My name is Ann Lee.", "voice": "s2", "voice_name": "Speaker 2"}]}))
    Heard.lines = []

    async def scenario() -> list[dict]:
        hub = server.Hub(engines.stt_factory(f"script:{ref}"), Heard)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            await next_of(ws, "started", seen)
            await ws.send_bytes(b"\0\0" * int(1.7 * 16000))
            await next_of(ws, "transcript", seen, id="t4")
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", seen)
            return seen

    seen = asyncio.run(scenario())
    told = [m for m in seen if m["type"] == "transcript" or (m["type"] == "event" and m.get("kind") == "speakers")]
    assert [(m["type"], m.get("why"), m.get("speaker"), m.get("speaker_name")) for m in told] == [
        ("event", "introduced", "s2", None), ("transcript", None, "s2", "Ann Lee"),
        ("event", "introduced", "s3", None), ("transcript", None, "s3", "Bo Diaz"),
        ("event", "apart", "s2", None), ("transcript", None, "s2", "Speaker 2"),
        ("transcript", None, "s2", "Speaker 2")]                   # and it is never named again
    apart = told[4]
    assert (apart["was"], apart["lines"], apart["names"]) == ("s3", {}, {"s2": "Speaker 2", "s3": "Speaker 3"})
    assert Heard.lines[2]["voices"] == ["(a name above is no longer sure, the voice model heard two voices as one: "
                                        "Bo Diaz is Speaker 3 and Ann Lee is Speaker 2 from here on)"]
    logged = [json.loads(x) for x in capsys.readouterr().err.splitlines() if x.startswith("{")]
    assert [(x["was"], x["speaker"]) for x in logged if x["event"] == "speakers_kept_apart"] == [("s3", "s2")]
    d = next((tmp_path / "home" / "personal" / "sessions").glob("*/*"))
    rows = [json.loads(x) for x in (d / "transcript.jsonl").read_text().splitlines()]
    events = [json.loads(x) for x in (d / "events.jsonl").read_text().splitlines()]
    assert [(r["speaker"], r["speaker_name"]) for r in speakers.resolved(rows, events)] == [
        ("s2", "Speaker 2"), ("s3", "Speaker 3"), ("s2", "Speaker 2"), ("s2", "Speaker 2")]


def test_a_revived_session_gives_no_name_before_a_told_line_of_its_own(tmp_path):
    """The server restarts in the middle of a story. The storyteller comes back as a new voice, and the quote it
    was about to say ("I'm Marlow Prentice.") would open that voice's first turn: after a restart no voice is named
    until a told line that is more than a greeting has gone by."""
    ppl = file_of(tmp_path, {"slug": "marlow-prentice", "name": "Marlow Prentice"}, *PEOPLE)
    rows = [{"id": "t1", "speaker": "s2", "speaker_name": "Speaker 2", "text": "So he walks up to me and says."}]
    names = speakers.Names(ppl)
    names.restore(rows, [])
    assert names.hear("t2", "s3", "Speaker 3", "I'm Marlow Prentice.")[0]["speaker_name"] == "Speaker 3"
    names.hear("t3", "atin", "Atin", "And who are you, then?")
    assert names.hear("t4", "s4", "Speaker 4", "I'm Marlow Prentice.")[0]["speaker_name"] == "Marlow Prentice"
    heard = speakers.Names(ppl).hear("t1", "s2", "Speaker 2", "I'm Marlow Prentice.")
    assert heard[0]["speaker_name"] == "Marlow Prentice"


def test_a_phone_resumes_a_session_the_server_revived(tmp_path, monkeypatch):
    """The server restarts (or the phone comes back past the grace stop): the session is revived from its files, and
    the phone that resumes it is told where the voices stand, then its status, with no error."""
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    (tmp_path / "people.json").write_text(json.dumps({"people": PEOPLE}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))

    async def scenario() -> list[dict]:
        hub = server.Hub(None, None)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            sid = (await next_of(ws, "started", []))["session_id"]
            say = {"final": True, "audio_start": 0.0, "audio_end": 1.0, "speaker": "s2", "speaker_name": "Speaker 2"}
            await hub.live[sid].emit_line(say | {"text": "Good to meet you."})
            await hub.live[sid].emit_line(say | {"text": "I'm Mara Quillfeather."})
            await ws.close()
        again = server.Hub(None, None)                         # the server, restarted
        async with TestClient(TestServer(server.build_app(again))) as client:
            seen: list[dict] = []
            for _ in range(2):                                 # and a second resume of the revived session
                ws = await client.ws_connect("/ws")
                await ws.send_json({"type": "resume", "session_id": sid})
                await next_of(ws, "status", seen)
                await ws.close()
                await asyncio.sleep(0.1)
            live = again.live[sid]
            assert live.counters["v"] == 2                     # a revived session counts its resume events
            del live.counters["v"]                             # and an id of a kind it has no count for is still made
            assert live.new_id("v") == "v1"
            return seen

    seen = asyncio.run(scenario())
    assert not [m for m in seen if m["type"] == "error"], seen
    told = [m for m in seen if m["type"] == "event" and m.get("kind") == "speakers"]
    assert [(m["why"], m["names"], m["lines"]) for m in told] == [("resumed", {"s2": "Mara Quillfeather"}, {})] * 2


# --- the Merge Captain's follow-ups on 5bc2b22 -----------------------------------------------------------------------

def test_a_question_that_only_begins_like_who_are_you_asks_for_no_name(tmp_path):
    """`Who are you rooting for?` asks for a name, but not the speaker's: `I'm Mara Quillfeather, all the way.` after
    it names no voice. `Who are you?` does ask, and a bare `And you?` asks whatever the line before it asked."""
    def heard(*turns: tuple[str, str]) -> str:
        names = speakers.Names(people(tmp_path))
        names.hear("t0", "s2", "Speaker 2", "I have been following the race closely this year.")
        for i, (who, text) in enumerate(turns, 1):
            names.hear(f"t{i}", who, "Atin" if who == "atin" else "Speaker 2", text)
        return names.names["s2"]

    for asked in ("Who are you rooting for?", "Who are you voting for this year?", "Who are you with tonight?",
                  "So who are you going to pick?"):
        assert heard(("atin", asked), ("s2", "I'm Mara Quillfeather, all the way.")) == "Speaker 2", asked
    for asked in ("Who are you?", "Sorry, who are you again?", "And who are you, by the way?", "Who are you",
                  "Wait. Who are you exactly?"):
        assert heard(("atin", asked), ("s2", "I'm Mara Quillfeather.")) == "Mara Quillfeather", asked
    assert heard(("atin", "I'm Atin."), ("atin", "And you?"), ("s2", "I'm Mara Quillfeather.")) == "Mara Quillfeather"
    assert heard(("atin", "I'm Atin. And you?"), ("s2", "I'm Mara Quillfeather.")) == "Mara Quillfeather"
    assert heard(("atin", "I'm for the Giants this year."), ("atin", "And you?"),
                 ("s2", "I'm Mara Quillfeather all the way.")) == "Speaker 2"
    assert heard(("atin", "I'm backing Petra J. Brandt this year. And you?"),
                 ("s2", "I'm Mara Quillfeather all the way.")) == "Speaker 2"


def test_a_name_given_by_words_that_were_his_to_the_app_is_taken_back(tmp_path):
    """A line a label then claims ("App question.") was never the room's: the name it gave its voice goes with it."""
    names = speakers.Names(people(tmp_path))
    names.hear("t1", "s2", "Speaker 2", "That sounds like a lot of work for a phone.")
    names.hear("t2", "atin", "Atin", "What's your name, by the way?")
    who, events = names.hear("t3", "s2", "Speaker 2", "I'm Mara Quillfeather, how do I end a session?")
    assert who["speaker_name"] == "Mara Quillfeather" and events[0]["why"] == "introduced"
    before = dict(names.names)
    back = names.withdraw("t3")
    assert [(d["why"], d["speaker"], d["names"]["s2"], d["lines"]) for d in back] == [
        ("withdrawn", "s2", "Speaker 2", {})]
    assert "s2" not in names.person and names.names["s2"] == "Speaker 2"
    assert speakers.notes(back, before) == [
        "(the name Mara Quillfeather above came from words that were Atin's to the app, not the room's: that voice is "
        "Speaker 2 from here on)"]
    assert names.withdraw("t3") == [] and names.withdraw("t1") == [] and names.withdraw("never") == []
    names.hear("t4", "atin", "Atin", "Sorry, what was your name?")
    assert names.hear("t5", "s2", "Speaker 2", "I'm Mara Quillfeather.")[0]["speaker_name"] == "Mara Quillfeather"
    # the files give the same back: a name withdrawn is no person's, and the voice may say who it is again
    rows = [{"id": "t1", "speaker": "s2", "speaker_name": "Speaker 2", "text": "x"},
            {"id": "t3", "speaker": "s2", "speaker_name": "Mara Quillfeather", "text": "y"}]
    events = [{"kind": "speakers", **events[0]}, {"kind": "speakers", **back[0]}]
    again = speakers.Names(people(tmp_path))
    again.restore(rows, events)
    assert again.names == {"s2": "Speaker 2"} and again.person == {}
    assert [r["speaker_name"] for r in speakers.resolved(rows, events)] == ["Speaker 2", "Speaker 2"]
    # a name the voice model has since found unsure, or the voice gave again itself, is not this line's to take back
    names = speakers.Names(people(tmp_path))
    names.hear("t1", "s2", "Speaker 2", "I'm Mara Quillfeather.")
    names.names["s2"] = "Mara Q."
    assert names.withdraw("t1") == [] and names.names["s2"] == "Mara Q."


def test_the_server_takes_back_a_name_a_claimed_line_gave_and_tells_everyone(tmp_path, monkeypatch):
    monkeypatch.setenv("FAMILIAR_HOME", str(tmp_path / "home"))
    (tmp_path / "people.json").write_text(json.dumps({"people": PEOPLE}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(tmp_path / "people.json"))
    turns = [{"start": 0.0, "end": 0.5, "text": "So the phone listens and puts cards up.", "voice": "atin",
              "voice_name": "Atin"},
             {"start": 0.5, "end": 1.0, "text": "That sounds like a lot of work for a phone.", "voice": "s2",
              "voice_name": "Speaker 2"},
             {"start": 1.0, "end": 1.5, "text": "What's your name, by the way?", "voice": "atin", "voice_name": "Atin"},
             {"start": 1.5, "end": 2.0, "text": "I'm Mara Quillfeather, how do I end a session?", "voice": "s2",
              "voice_name": "Speaker 2"},
             {"start": 2.0, "end": 2.5, "text": "App question.", "voice": "atin", "voice_name": "Atin"}]
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"turns": turns}))
    Heard.lines = []

    async def scenario() -> list[dict]:
        hub = server.Hub(engines.stt_factory(f"script:{ref}"), Heard)
        async with TestClient(TestServer(server.build_app(hub))) as client:
            ws = await client.ws_connect("/ws")
            await ws.send_json(START)
            seen: list[dict] = []
            await next_of(ws, "started", seen)
            await ws.send_bytes(b"\0\0" * int(3.0 * 16000))
            await next_of(ws, "transcript", seen, id="t5")
            await asyncio.sleep(0.3)
            await ws.send_json({"type": "stop"})
            await next_of(ws, "stopped", seen)
            return seen

    seen = asyncio.run(scenario())
    told = [m for m in seen if m.get("kind") == "speakers"]
    assert [(m["why"], m["names"]["s2"]) for m in told] == [("introduced", "Mara Quillfeather"),
                                                             ("withdrawn", "Speaker 2")]
    d = next((tmp_path / "home" / "personal" / "sessions").glob("*/*"))
    rows = [r for r in digest.session_rows(d) if "(your card" not in r]
    assert [r.split("] ", 1)[1] for r in rows] == [
        "Atin: So the phone listens and puts cards up.", "Speaker 2: That sounds like a lot of work for a phone.",
        "Atin: What's your name, by the way?"]
    last = [h for h in Heard.lines if h.get("voices")][-1]               # and the room's listener is told so
    assert "came from words that were Atin's to the app" in last["voices"][-1] and not last.get("text")


def test_a_naming_sentence_timed_into_the_voice_beside_it_does_not_vouch():
    """Speech-to-text times words a few tenths of a second off where the voice changes. Mara's `I'm Mara Quillfeather.`
    after three seconds of Anna, in one span given to Anna's voice: timed early, its stretch begins in the last of
    Anna, and here (a stand-in that mixes voices by time) that much of her is enough to vouch for it as a whole.
    Heard again without its edge, what is left is not Anna's voice by the bar a span is. Two voices the model itself
    scores over that bar are one voice to it, and no hearing tells them apart: the limit the note states."""
    close = 0.32
    level = {"anna": 0.20, "mara": 0.40}
    eye = np.eye(8)
    vec = {"anna": eye[1], "mara": voices.unit(close * eye[1] + np.sqrt(1 - close ** 2) * eye[2])}

    def sound(who: str, seconds: float, seed: int = 0) -> np.ndarray:
        rng = np.random.default_rng(seed + len(who))
        return (level[who] * np.sign(rng.standard_normal(int(seconds * RATE)))).astype(np.float32)

    def embed(samples: np.ndarray) -> np.ndarray | None:
        if len(samples) < voices.MIN_SAMPLES:
            return None
        loud = np.abs(np.asarray(samples))
        mix = sum(float(np.mean(np.isclose(loud, lv, atol=0.01))) * vec[w] for w, lv in level.items())
        return voices.unit(mix) if np.any(mix) else None

    def sec(a: float, b: float) -> tuple[int, int]:
        return int(a * RATE), int(b * RATE)

    d = diarize.Diarizer(embed, [])
    d.spans(sound("anna", 6.0), 0.0)
    after = np.concatenate([sound("anna", 3.0, 1), sound("mara", 1.2)])    # she speaks after Anna
    d.spans(after, 6.0)
    for slop in (0.0, 0.15, 0.3, 0.45):
        assert not d.own_words(after, "s1", sec(3.0 - slop, 4.2), sec(0.0, 4.2)), slop
    assert d.own_words(after, "s1", sec(0.5, 2.0), sec(0.0, 4.2))          # Anna's own words, in the middle of hers
    before = np.concatenate([sound("mara", 1.2), sound("anna", 3.0, 2)])   # or before her, timed late
    d.spans(before, 12.0)
    for slop in (0.0, 0.15, 0.3, 0.45):
        assert not d.own_words(before, "s1", sec(0.0, 1.2 + slop), sec(0.0, 4.2)), slop
    assert d.own_words(before, "s1", sec(1.8, 3.4), sec(0.0, 4.2))
    alone = sound("anna", 1.3, 3)                                          # a line that is all the stretch: no edges
    d.spans(alone, 18.0)
    assert d.own_words(alone, "s1", sec(0.0, 1.3), sec(0.0, 1.3))



def test_the_sentence_without_its_edge_answers_to_the_span_that_opened_the_voice():
    """A voice opened by Anna that later took Mara in stands between the two. Anna's last 0.4 s and then Mara's
    `I'm Mara Quillfeather.`, timed from inside Anna: the whole stretch is close enough to the span that opened the
    voice, and what is left without its edge (Mara alone) is close to where the voice stands now. It is not close
    to the span that opened the voice, and that is asked of it too."""
    anna, mara = np.array([1.0, 0.0]), np.array([0.2, np.sqrt(1 - 0.04)])

    def embed(samples: np.ndarray) -> np.ndarray | None:
        if len(samples) == 0:
            return None
        mix = float(np.mean(samples == 1.0)) * anna + float(np.mean(samples == 2.0)) * mara
        return mix if np.linalg.norm(mix) > 0 else None

    d = diarize.Diarizer(embed)
    d.founded["s1"], d.before["s1"] = anna, voices.unit(anna + mara)
    line = np.concatenate([np.full(int(0.8 * RATE), 1.0), np.full(int(1.2 * RATE), 2.0)]).astype(np.float32)
    assert not d.own_words(line, "s1", (int(0.4 * RATE), int(2.0 * RATE)), (0, int(2.0 * RATE)))
    d.founded["s1"] = voices.unit(anna + mara)                            # were that span the two of them, it would
    assert d.own_words(line, "s1", (int(0.4 * RATE), int(2.0 * RATE)), (0, int(2.0 * RATE)))
