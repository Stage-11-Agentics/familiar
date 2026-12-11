"""(d3; Astra on 9ea22921, item 11) A strike is kept in session.json (what it takes, as ids and times) before any file
is touched; one whose files could not all be written is finished by its retry, at the stop, or before a session
revived after a crash is read, never undone and never needing his tap again. Every line is made up."""
import asyncio
import json
from pathlib import Path

from test_d3_strike_inflight import run
from test_d3_strike_span import an_offer

from familiar import server, store
from familiar import strike as fstrike

STORY = "The brass lamp crossed the river in a coat."


def meta(live: server.Live) -> dict:
    return json.loads((live.session.path / "session.json").read_text())


def with_dependents(live: server.Live) -> None:
    """A mark and a person met resting on the story's line, and its audio."""
    live.session.append(store.MARKS, {"at": "2026-12-06T13:00:05.000-08:00", "audio": 5.0, "line": {"id": "t1"}})
    live.session.append("met.jsonl", {"line_ids": ["t1"], "quote": "the lamp"})
    (live.session.path / "audio.pcm").write_bytes(b"\x07\x00" * 16000 * 70)


def struck_whole(folder: Path) -> None:
    assert STORY.encode() not in b"".join(p.read_bytes() for p in folder.iterdir() if p.is_file())
    assert (folder / "audio.pcm").read_bytes()[:55 * 16000 * 2] == bytes(55 * 16000 * 2)
    assert not (folder / "marks.jsonl").read_text().strip() and not (folder / "met.jsonl").read_text().strip()


def test_a_strike_whose_files_fail_partway_is_finished_by_its_retry_and_says_so(tmp_path, monkeypatch):
    live, phone, oid = an_offer(tmp_path)
    with_dependents(live)
    real = fstrike.zero_audio

    def full_disk(*args, **kwargs):                       # the last step of the files fails, once
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(fstrike, "zero_audio", full_disk)
    run(live, lambda: live.take_strike(phone, oid))
    [entry] = meta(live)["strikes"]
    assert entry["pending"]["lines"] == ["t1", "t2"] and STORY not in json.dumps(entry), "ids and times, no words"
    notices = [m["text"] for m in phone.sent if m.get("kind") == "notice"]
    assert notices[-1].startswith("Struck ") and notices[-1].endswith(fstrike.UNWRITTEN)
    assert [m["kind"] for m in phone.sent if m.get("type") == "event"] == ["strike"], "the phone strikes its copy now"
    monkeypatch.setattr(fstrike, "zero_audio", real)
    monkeypatch.setattr(fstrike, "RETRY_S", 0.0)
    run(live, live.strike_retry)
    assert "pending" not in meta(live)["strikes"][0] and live.strikes == [(0.0, 55.0)]
    struck_whole(live.session.path)
    assert phone.sent[-1]["text"].startswith("The strike of ") and phone.sent[-1]["text"].endswith("now.")


def test_a_strike_a_crash_left_unwritten_is_written_before_the_revived_session_is_read(tmp_path, monkeypatch):
    live, phone, oid = an_offer(tmp_path)
    with_dependents(live)

    def crashed(*args, **kwargs):                         # as a crash before the first file was written
        raise OSError(5, "Input/output error")
    monkeypatch.setattr(fstrike, "apply_strike", crashed)
    run(live, lambda: live.take_strike(phone, oid))
    assert "pending" in meta(live)["strikes"][0] and STORY in (live.session.path / "transcript.jsonl").read_text()
    monkeypatch.undo()
    s = store.Session.open(live.session.path)

    async def revived() -> list[str]:
        back = server.Hub(None, None).revive(s)
        try:
            return [str(m.get("text")) for m in back.history]
        finally:
            for t in back.tasks:
                t.cancel()
    assert STORY not in asyncio.run(revived())
    assert "pending" not in json.loads((s.path / "session.json").read_text())["strikes"][0]
    struck_whole(s.path)


def test_a_copy_a_strike_could_not_change_is_named_in_its_notice_never_said_struck(tmp_path, monkeypatch):
    # (Astra on 1a756d96, item 9; the Captain's ruling: a notice never says gone while a copy remains) the day's digest
    # could not be written over: the done-notice names it as still kept
    live, phone, oid = an_offer(tmp_path)

    def locked(*args, **kwargs):
        raise OSError("the digests folder stayed locked for 2 s")
    monkeypatch.setattr(server.fdigest, "strike_day", locked)
    run(live, lambda: live.take_strike(phone, oid))
    notice = [m["text"] for m in phone.sent if m.get("kind") == "notice"][-1]
    assert notice.startswith("Struck ") and notice.endswith(" Not reached, so still kept: the day's digest."), notice


def test_the_realms_copies_on_vela_are_said_to_take_the_strike_at_the_nightly_copy(tmp_path, monkeypatch):
    # (Astra on 1a756d96, item 13) the strike sends the session's own copy at once; the realm's (here the day's digest,
    # written over) go at the nightly copy, and the notice says so
    live, phone, oid = an_offer(tmp_path)
    shipped: list[str] = []

    class Archive:
        def ship(self, path, sid, why) -> None:
            shipped.append(why)
    live.hub.archive = Archive()
    monkeypatch.setattr(server.fdigest, "strike_day", lambda *args, **kwargs: True)
    run(live, lambda: live.take_strike(phone, oid))
    notice = [m["text"] for m in phone.sent if m.get("kind") == "notice"][-1]
    assert notice.endswith(" Vela's copy of the day's digest takes it at tonight's copy."), notice
    assert shipped == ["struck"]


def test_a_struck_line_sent_again_by_a_phone_that_missed_the_strike_is_taken_nowhere(tmp_path):
    # (Astra on f5fcb1bc, item 3) a phone that missed the strike event sends its unanswered line again on its next
    # link, before the event it is sent again: the strike took its ref, so it is not written or asked again, and a
    # session revived after a restart still knows the ref
    live, phone, oid = an_offer(tmp_path)
    run(live, lambda: live.say("Is the brass lamp worth much?", ref="q-in", conn=phone, sample=30 * 16000))
    run(live, lambda: live.take_strike(phone, oid))
    assert not [e for e in live.session.rows(store.EVENTS) if e.get("kind") == "say"], "the strike took it"
    run(live, lambda: live.say("Is the brass lamp worth much?", ref="q-in", conn=phone, sample=30 * 16000))
    assert not [e for e in live.session.rows(store.EVENTS) if e.get("kind") == "say"], "the resend is taken nowhere"
    assert "brass lamp worth" not in (live.session.path / "events.jsonl").read_text()

    async def revived() -> set[str]:
        back = server.Hub(None, None).revive(store.Session.open(live.session.path))
        try:
            return back.struck_refs
        finally:
            for t in back.tasks:
                t.cancel()
    assert asyncio.run(revived()) == {"q-in"}


def test_kept_afterglows_the_strike_changed_are_said_to_take_it_on_vela_tonight(tmp_path, monkeypatch):
    # (Astra on f5fcb1bc, item 7) a struck afterglow card he had kept leaves the day folder's kept.jsonl, which the
    # nightly copy sends to Vela; the notice says so
    live, phone, oid = an_offer(tmp_path)

    class Archive:
        def ship(self, path, sid, why) -> None:
            pass
    live.hub.archive = Archive()
    monkeypatch.setattr(server.fstrike, "strike_kept", lambda *args, **kwargs: 1)
    run(live, lambda: live.take_strike(phone, oid))
    notice = [m["text"] for m in phone.sent if m.get("kind") == "notice"][-1]
    assert notice.endswith(" Vela's copy of your kept afterglows takes it at tonight's copy."), notice


def test_the_notes_lookup_before_a_strikes_event_waits_a_second_at_most_for_the_store(tmp_path):
    # (Astra on f5fcb1bc, item 1) `typed` runs on the server's loop under the session's lock: a note writer holding
    # the store's lock (waiting on notes.jsonl's flock) would stop every session's audio: a second, then OSError
    import threading
    import time

    from familiar import notes as N
    store_ = N.Store(tmp_path / "notes.jsonl")
    held, done = threading.Event(), threading.Event()

    def holder() -> None:
        with store_._lock:
            held.set()
            done.wait(10)
    threading.Thread(target=holder, daemon=True).start()
    held.wait(5)
    got: list[object] = []

    def lookup() -> None:
        try:
            got.append(store_.typed("s1", {"e3"}))
        except OSError as e:
            got.append(e)
    t0 = time.monotonic()
    worker = threading.Thread(target=lookup, daemon=True)
    worker.start()
    worker.join(4)
    took = time.monotonic() - t0
    done.set()
    worker.join(5)
    assert took < 3 and len(got) == 1 and isinstance(got[0], OSError), (took, got)
