"""The suite's own audio (`harness.pcm`): a scenario that compares `audio.pcm` with what it sent is only as good as the
sound it sent, which must give away a frame that was lost, repeated, moved or taken from the wrong place."""
from harness import RATE, pcm

FRAME = RATE // 2                      # what `Phone.hear` sends at a time


def frames(sound: bytes) -> list[bytes]:
    return [sound[i:i + 2 * FRAME] for i in range(0, len(sound), 2 * FRAME)]


def test_audio_that_is_reordered_repeated_or_from_another_take_is_told_apart():
    sound = pcm(0, 2 * RATE)
    first, second = sound[:2 * RATE], sound[2 * RATE:]
    assert len(sound) == 2 * 2 * RATE and pcm(0, RATE) + pcm(RATE, RATE) == sound      # unchanged audio is itself
    assert second + first != sound, "two seconds in the wrong order pass for the right one"
    assert first + first != sound, "a second stored twice passes for two seconds"
    assert pcm(0, 2 * RATE, take=1) != sound and pcm(0, RATE, take=1) not in (first, second)
    assert pcm(1, 2 * RATE) != sound, "audio one sample late passes for audio on time"


def test_no_two_frames_of_two_minutes_of_audio_are_alike():
    every = frames(pcm(0, 120 * RATE)) + frames(pcm(0, 10 * RATE, take=1))
    assert len(set(every)) == len(every) == 2 * 120 + 2 * 10
