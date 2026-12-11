"""Fast checks of the chunker, the async wrapper and the names prompt; no model."""
import asyncio
import json
import sys
import types

import numpy as np
import pytest

from familiar import people as fp
from familiar.stt import (
    RATE,
    Chunk,
    Line,
    WhisperEngine,
    WhisperStt,
    clean_segments,
    echoes,
    find_cut,
    is_speech,
    make_stt,
    names_prompt,
    prompt_names,
)


def tone(seconds: float, amp: float = 0.2):
    t = np.arange(int(seconds * RATE)) / RATE
    return (amp * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def silence(seconds: float):
    return np.zeros(int(seconds * RATE), dtype=np.float32)


def pcm(samples) -> bytes:
    return (samples * 32767).astype("<i2").tobytes()


def test_cut_waits_for_minimum_length():
    assert find_cut(tone(3.0)) is None


def test_cut_lands_in_silence():
    audio = np.concatenate([tone(5.0), silence(0.6), tone(3.0)])
    cut = find_cut(audio)
    assert cut is not None and 5.0 * RATE < cut < 5.6 * RATE


def test_cut_forced_at_max_without_silence():
    cut = find_cut(tone(13.0))
    assert cut is not None and cut <= 12.0 * RATE


def test_final_takes_everything():
    assert find_cut(tone(1.0), final=True) == RATE
    assert find_cut(tone(0.0), final=True) is None


def test_silence_is_not_speech():
    assert not is_speech(silence(5.0))
    assert is_speech(np.concatenate([silence(1.0), tone(3.0)]))


def test_clean_segments_drops_hallucinations():
    assert clean_segments([{"text": " Thank you."}]) == ""
    assert clean_segments([{"text": " no speech", "no_speech_prob": 0.9, "avg_logprob": -2.0}]) == ""
    assert clean_segments([{"text": " Hello"}, {"text": " there."}]) == "Hello there."


class StubEngine(WhisperEngine):
    """The real chunker with the model replaced by a line per chunk."""

    def transcribe(self, chunk):
        start, end = chunk.start_sample / RATE, chunk.end_sample / RATE
        return [Line(f"chunk {start}-{end}", start, end)]


def test_stt_feed_returns_lines_in_order_and_finish_flushes():
    async def run():
        stt = WhisperStt(StubEngine())
        got = []
        for i in range(24):  # 12 s in half-second frames, speech with a pause after 6 s
            frame = tone(0.5) if not 12 <= i < 14 else silence(0.5)
            got += await stt.feed(pcm(frame), i * RATE // 2)
        got += await stt.finish()
        return got

    lines = asyncio.run(run())
    assert lines and all(ln["final"] for ln in lines)
    assert lines[0]["audio_start"] == 0.0
    ends = [ln["audio_end"] for ln in lines]
    assert ends == sorted(ends) and ends[-1] == 12.0
    # contiguous: each chunk starts where the previous one ended
    assert all(b["audio_start"] == a["audio_end"] for a, b in zip(lines, lines[1:], strict=False))
    assert 6.0 <= lines[0]["audio_end"] <= 7.5  # cut inside the pause


def test_stt_rejects_other_sample_rates():
    try:
        make_stt(8000)
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_cut_ends_a_chunk_at_ai_out():
    """Audio before AI out is transcribed at the cut; audio after it starts a chunk of its own."""
    async def run():
        stt = WhisperStt(StubEngine())
        before = []
        for i in range(6):  # 3 s of speech: under the minimum chunk, so feed alone holds it
            before += await stt.feed(pcm(tone(0.5)), i * RATE // 2)
        at_cut = await stt.cut()
        after = []
        for i in range(6, 12):
            after += await stt.feed(pcm(tone(0.5)), i * RATE // 2)
        after += await stt.finish()
        return before, at_cut, after

    before, at_cut, after = asyncio.run(run())
    assert before == []
    assert [(ln["audio_start"], ln["audio_end"]) for ln in at_cut] == [(0.0, 3.0)]
    assert after[0]["audio_start"] == 3.0 and after[-1]["audio_end"] == 6.0


# --- w5: the names prompt ---------------------------------------------------------------------------------------------

NAMES = [{"name": "Marlow Prentice"}, {"name": "Petra  J. Brandt"}, {"name": "ysolde", "speakable": False},
         {"name": "Bastian"}, {"name": "MARLOW PRENTICE"}, {"name": "Saoirse Brennan"}]


def test_prompt_names_speakable_in_file_order_once_each_and_capped():
    people = fp.People(NAMES)
    assert prompt_names(people) == ["Marlow Prentice", "Petra J. Brandt", "Bastian", "Saoirse Brennan"]
    assert names_prompt(prompt_names(people)) == "Marlow Prentice, Petra J. Brandt, Bastian, Saoirse Brennan."
    # The cap keeps the longest prefix that fits, the same every time: 15 + 2 + 15 + 1 = 33 characters with the
    # period; Bastian would make it 42.
    assert prompt_names(people, limit=41) == ["Marlow Prentice", "Petra J. Brandt"]
    assert prompt_names(people, limit=33) == ["Marlow Prentice", "Petra J. Brandt"]
    assert prompt_names(people, limit=15) == []
    assert prompt_names(None) == [] and names_prompt([]) is None


@pytest.fixture(autouse=True)
def _no_whisper_tokenizer(monkeypatch):
    """Unit tests never load mlx-whisper: its tokenizer is stood in for by the 500-character bound."""
    from familiar import stt as fstt

    def missing(prompt):
        raise ImportError("no mlx_whisper in unit tests")
    monkeypatch.setattr(fstt, "whisper_tokens", missing)


def test_prompt_names_speakers_first():
    """(w6) The lead, Nov 30: the 500 characters hold the 34 speakers before any attendee (`"kind": "other"`)."""
    people = fp.People([{"name": "Ana Attendee", "kind": "other"}, {"name": "Marlow Prentice"},
                        {"name": "Bo Other", "kind": "other"}, {"name": "Bastian"}])
    assert prompt_names(people) == ["Marlow Prentice", "Bastian", "Ana Attendee", "Bo Other"]
    assert prompt_names(people, limit=26) == ["Marlow Prentice", "Bastian"]


def test_session_names_fit_whispers_tokens_else_the_characters(tmp_path, monkeypatch):
    """(w6) Every speakable name while the prompt's tokens fit, the last dropped first; 500 characters without the
    tokenizer."""
    from familiar import stt as fstt
    many = [{"name": f"Person{i:02d} Surname{i:02d}"} for i in range(40)]      # 40 x 21 characters + separators
    path = tmp_path / "people.json"
    path.write_text(json.dumps({"people": many}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(path))
    monkeypatch.setenv("FAMILIAR_STT_NAMES_PROMPT", "1")
    monkeypatch.setattr(fstt, "whisper_tokens", lambda prompt: len(prompt.split(",")) * 5)   # 5 tokens a name
    assert fstt.session_names() == [p["name"] for p in many[:40]]             # 200 tokens: all fit
    monkeypatch.setattr(fstt, "whisper_tokens", lambda prompt: len(prompt.split(",")) * 6)
    assert fstt.session_names() == [p["name"] for p in many[:37]]             # 37 x 6 = 222 <= 223
    monkeypatch.undo()
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(path))
    monkeypatch.setenv("FAMILIAR_STT_NAMES_PROMPT", "1")
    monkeypatch.setattr(fstt, "whisper_tokens", _raise)
    names = fstt.session_names()
    assert len(fstt.names_prompt(names)) <= fstt.PROMPT_CHARS < len(fstt.names_prompt(many_names := [
        p["name"] for p in many[:len(names) + 1]]) or "")
    assert names == many_names[:-1]


def _raise(prompt):
    raise ImportError("no mlx_whisper")


def test_echoes_a_list_of_the_prompt_names_but_not_a_sentence():
    names = ["Marlow Prentice", "Petra J. Brandt", "Bastian", "Saoirse Brennan"]
    assert echoes("Marlow Prentice, Petra J. Brandt, Bastian, Saoirse Brennan", names)
    assert echoes(" marlow prentice, petra j brandt and bastian.", names)
    assert echoes("Petra J. Brandt, Bastian, Saoirse Brennan.", names)                # a run from the prompt's middle
    assert not echoes("Marlow Prentice, Bastian and Saoirse Brennan.", names)         # (w6) a list someone says: no run
    assert not echoes("Saoirse Brennan, Bastian, Petra J. Brandt, Marlow Prentice.", names)   # the prompt backwards
    assert not echoes("I met Marlow Prentice, Saoirse Brennan and Bastian today.", names)
    assert not echoes("Marlow Prentice, Saoirse Brennan", names)                    # two names: not the prompt
    assert not echoes("I hope to meet Marlow Brentice.", names)
    assert not echoes("Bastian, Bastian, Bastian", names)                           # one name, repeated
    assert not echoes("Marlow Prentice, Petra J. Brandt, Bastian", [])


def test_make_stt_names_prompt_is_opt_in_read_once_and_a_bad_file_means_none(tmp_path, monkeypatch):
    monkeypatch.delenv("FAMILIAR_PEOPLE", raising=False)
    monkeypatch.setenv("FAMILIAR_STT_NAMES_PROMPT", "1")
    assert make_stt().engine.prompt is None
    good = tmp_path / "people.json"
    good.write_text(json.dumps({"people": NAMES}))
    monkeypatch.setenv("FAMILIAR_PEOPLE", str(good))
    stt = make_stt()
    good.write_text(json.dumps({"people": [{"name": "Someone Else"}]}))   # read at make_stt, not per chunk
    assert stt.engine.prompt == "Marlow Prentice, Petra J. Brandt, Bastian, Saoirse Brennan."
    for off in (None, "0", ""):                                             # off unless asked for (measured: WER)
        if off is None:
            monkeypatch.delenv("FAMILIAR_STT_NAMES_PROMPT")
        else:
            monkeypatch.setenv("FAMILIAR_STT_NAMES_PROMPT", off)
        assert make_stt().engine.prompt is None and make_stt().engine.names == []
    monkeypatch.setenv("FAMILIAR_STT_NAMES_PROMPT", "1")
    bad = tmp_path / "bad.json"
    bad.write_text("{broken")
    for path in (bad, tmp_path / "absent.json"):
        monkeypatch.setenv("FAMILIAR_PEOPLE", str(path))
        assert make_stt().engine.prompt is None


def test_every_mlx_call_runs_on_one_thread(monkeypatch):
    """(w6, the lead, Nov 30 10:48 PM) Transcriptions of several sessions at once and the warm-up, whatever thread
    asks, all reach MLX on the one MLX thread: one Metal command queue for the server."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from familiar import stt as fstt
    threads: list[tuple[int, str]] = []

    def transcribe(samples, **kw):
        threads.append((threading.get_ident(), threading.current_thread().name))
        return {"segments": [{"text": " words", "start": 0.0, "end": 1.0}]}

    monkeypatch.setitem(sys.modules, "mlx_whisper", types.SimpleNamespace(transcribe=transcribe))

    async def sessions() -> None:
        stts = [WhisperStt(WhisperEngine()) for _ in range(4)]
        await asyncio.gather(*(s.feed(pcm(tone(13.0)), 0) for s in stts))
        await asyncio.gather(*(s.finish() for s in stts))
    asyncio.run(sessions())
    with ThreadPoolExecutor(3) as pool:                                     # the server warms from a pool thread
        list(pool.map(lambda _: fstt.warm(), range(3)))
    assert len(threads) >= 11 and len({t for t, _ in threads}) == 1
    assert threads[0][1].startswith(fstt.MLX_THREAD) and threads[0][0] != threading.get_ident()


def test_the_engine_passes_the_prompt_and_drops_an_echo(monkeypatch):
    calls = []

    def transcribe(samples, **kw):
        calls.append(kw)
        return {"segments": [{"text": " Marlow Prentice, Petra J. Brandt, Bastian, Saoirse Brennan.", "start": 0.0,
                              "end": 2.0},
                             {"text": " I hope to meet Marlow Brentice.", "start": 2.5, "end": 4.0}]}

    monkeypatch.setitem(sys.modules, "mlx_whisper", types.SimpleNamespace(transcribe=transcribe))
    engine = WhisperEngine(names=prompt_names(fp.People(NAMES)))
    chunk = Chunk(tone(5.0), RATE, 6 * RATE)
    assert engine.transcribe(chunk) == [Line("I hope to meet Marlow Brentice.", 3.5, 5.0)]
    assert calls[-1]["initial_prompt"] == "Marlow Prentice, Petra J. Brandt, Bastian, Saoirse Brennan."
    WhisperEngine().warm()
    assert calls[-1]["initial_prompt"] is None                              # warming needs no prompt
