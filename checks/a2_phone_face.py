"""A2 The phone's face.

The app's file input is a 40 s time-marked clip (0.5 s tone blocks, decodable after any resampling), so both copies
of a recording can be read back as the source blocks they hold.

Personal session (server `--stt script:<ref> --listener fake`, FAMILIAR_MODE=talk so no proposal shares the stage
with the cards, FAMILIAR_PEOPLE a synthetic people file; the reference
is ten turns over 40 s, the third an introduction, "I'm Ada Quillfeather"; another names Bram outside an
introduction). A viewer the check opens sends `say` every 2 s so the fake listener cards (every third trigger). Then:

- every transcript line and card the server emitted before the end tap was rendered on the phone within 5 s
  (renders.jsonl, from the app's `rendered`), and the UI test saw each card (and the person card) on screen within
  5.5 s of its emission; at least 5 lines, 2 cards and the person card;
- opened from the Menu (*(w13)* `menu.open`, then `transcript.open`), the transcript's `transcript.line`
  labels are the emitted lines' texts, in order, none missing that was emitted 5 s before the look;
- the person card shows as `person.ada-quillfeather`, and no other person card shows;
- *(w6)* the feedback (Atin, Nov 30: a general like and don't like, then why): `feedback.<id>.like` then the reason
  `feedback.<id>.excellent` on one card (then like and excellent read `on`, dislike `off`, and no negative reason is
  present) and `feedback.<id>.dislike` then `.miss` on another (dislike and miss `on`, like `off`, no positive
  reason present) *(w7)* are each sent once, with the reason: exactly the `react` events excellent and miss
  (`target_id`, `verdict`), in tap order, `via: phone`, each with a `ref` of its own; the phone then shows
  `feedback.<id>.state` `sent`, "Sent: Like · Excellent" and "Sent: Don't like · Miss". *(w13)* Each card is rated
  while it is the card in view (`feed`'s value), once it has been in view 1 s (rule 8's guard), and the UI test keeps
  the feed at its newest end (`feed.latest`) so each card comes into view as it arrives;
- typing on a card's page (*(w13)* CHAT on the listening page: `chat.open`, `chat.field`, `chat.send`, which makes a
  card of his own) gives a `say` event with exactly the typed text;
- `record.toggle` (accessibility value `on` -> `off` -> `on`, and *(w5)* `record.state` the same each time) gives
  `ai_out` within 1 s of the tap; neither the
  server's file nor the phone's grows until `ai_in`; both hold the same audio: the source blocks played before the
  tap and after `ai_in` (the file plays on while off), none played wholly inside the off stretch, every sample acked;
  the session ends with the app's own `stop` after the `session.end` tap.

Company session (FAMILIAR_REALM=company, `--stub`): the `consent.confirm` tap gives one `consent` event within 1 s;
before it neither the server's file nor the phone's holds a sample; afterwards both hold the same audio, one stretch
of source blocks, none played wholly before the tap and every one played between the consent and the end; the
session folder is under company/ with nothing under personal/.

Run: `checks/on_atlas.sh a2_phone_face.py` or `uv run --frozen python checks/a2_phone_face.py` on Atlas.
Budget: about 170 s plus the build (cold on every on_atlas.sh run).
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from app_audio import BLOCK_S, PhoneWatch, blocks, decode, describe, segments, t0_bound, write_marked
from ios import (
    IosRun,
    Sampler,
    app_env,
    drive_says,
    ended_by_app,
    events,
    find_session,
    local,
    phone_recording,
    session_meta,
    ts,
)
from lib import RATE, RENDER_MAX_S, audio_heard, check_env, fail, passed, read_jsonl, server

CHECK = "a2_phone_face.py"
CLIP_S = 40.0
OFF_AT, OFF_S, TAIL = 26.0, 6.0, 5.0
UI_POLL_SLACK_S = 0.5
# (w6) Each side's key, then its reasons, as the phone shows them (only the chosen side's reasons are present).
FEEDBACK_SIDES = {"like": ("like", "excellent", "right_time", "new_to_me", "right_level", "useful"),
                  "dislike": ("dislike", "not_great", "wrong_time", "too_basic", "too_technical", "miss")}
SLUG = "ada-quillfeather"
SAY_TEXT = "Check typed on the phone 4821"
TURNS = [
    "Good afternoon, and thanks for staying through lunch.",
    "We have a full panel today on storage at the edge of the grid.",
    "Hello everyone, I'm Ada Quillfeather and I build tidal batteries in Cornwall.",
    "Bram told me last week that the cells are the easy part.",
    "The hard part is the permits, and the tides do not wait for permits.",
    "We run two sites now, each about the size of a tennis court.",
    "Each one holds enough for a village through a winter night.",
    "Maintenance happens at slack water, twice a day, in a small boat.",
    "We lost a mooring in the March storm and learned a great deal.",
    "So the next site moves the inverters onshore, out of the spray.",
]
PEOPLE = {"people": [
    {"slug": SLUG, "name": "Ada Quillfeather", "one_line": "Builds tidal batteries in Cornwall.",
     "look_for": "Tall, short grey hair, a yellow oilskin.", "openers": ["What did the March storm teach you?"],
     "photos": [{"src": "photos/ada-quillfeather-1.jpg"}]},
    {"slug": "bram-okonkwo", "name": "Bram Okonkwo", "one_line": "Grid storage economist.",
     "look_for": "Round glasses, a green scarf.", "openers": ["Are the cells really the easy part?"],
     "photos": []},
]}


def write_inputs(run: IosRun) -> tuple[Path, Path, Path]:
    clip = run.dir / "a2-marked.wav"
    write_marked(clip, CLIP_S)
    step = CLIP_S / len(TURNS)
    ref = run.dir / "a2-ref.json"
    ref.write_text(json.dumps({"turns": [{"start": round(i * step, 2), "end": round((i + 1) * step - 0.2, 2),
                                          "text": t} for i, t in enumerate(TURNS)]}))
    people = run.dir / "a2-people.json"
    people.write_text(json.dumps(PEOPLE))
    return clip, ref, people


def norm(text: str) -> str:
    return " ".join(str(text).split())


def judge_blocks(what: str, phone: bytes, stored: bytes, session: Path, *, forbidden: set[int], required: set[int],
                 stretches: int) -> list[int]:
    """Both copies are one recording: the server's equals the phone's (gaps aside), and the phone's holds source
    blocks in order, each once, in at most `stretches` contiguous stretches, none of `forbidden`, all of `required`."""
    problem = audio_heard(stored, phone, events(session))   # (w16) PCM sample for sample; Opus block by block
    if problem:
        fail(f"{what}, server vs phone: {problem}")
    held, silences = blocks(decode(phone))
    if silences or held != sorted(set(held)) or len(segments(held)) > stretches:
        fail(f"{what}: the phone's file holds source blocks {describe(held)}"
             + (f" with silence from {silences[0].start:.1f} s" if silences else "")
             + f"; want at most {stretches} stretch(es) of blocks in order, each once")
    leaked = sorted(forbidden & set(held))
    if leaked:
        fail(f"{what}: both copies hold blocks {describe(leaked)} (clip {leaked[0] * BLOCK_S:.1f} s on), played "
             "where nothing may be taken")
    lost = sorted(required - set(held))
    if lost:
        fail(f"{what}: blocks {describe(lost)} (clip {lost[0] * BLOCK_S:.1f} s on) are missing; audio from the "
             "recorded stretch was lost")
    if not required:
        fail(f"{what}: the harness could not place any block surely inside the recorded stretch (timing too loose)")
    return held


def personal(run: IosRun, clip: Path, ref: Path, people: Path) -> str:
    home = run.home("personal")
    env = check_env(home, extra={"FAMILIAR_PEOPLE": str(people)})
    steer = {"FAMILIAR_MODE": "talk", "CHECK_SAY_TEXT": SAY_TEXT, "CHECK_PERSON_SLUG": SLUG, "CHECK_OFF_AT": OFF_AT,
             "CHECK_OFF_SECONDS": OFF_S, "CHECK_CLIP_SECONDS": CLIP_S, "CHECK_TAIL": TAIL}

    def reacted(d: Path) -> bool:
        kinds = {e.get("verdict") for e in events(d, "react")}
        return {"excellent", "miss"} <= kinds

    with server(env, "--stt", f"script:{ref}", "--listener", "fake", "--host", "127.0.0.1") as srv, \
            Sampler(home) as sampler, PhoneWatch(run, home) as phone_watch:
        drove: dict = {}

        def during(ui) -> None:
            drove.update(asyncio.run(drive_says(srv["ws"], home, every=2.0, enough=reacted, max_says=14,
                                                alive=ui.running, stop_after=OFF_AT - 3)))

        ui = run.ui_test("A2PhoneFace", "testPersonalSession", app_env(srv["ws"], clip, **steer),
                         timeout=CLIP_S + TAIL + 160, during=during)
    if not ui.ok:
        fail(f"personal session: {ui.why()}")
    d = find_session(home)
    if d is None:
        fail("personal session: the server holds no session")
    meta = session_meta(d)
    if meta.get("realm") != "personal" or meta.get("mode") != "talk":
        fail(f"personal session: realm {meta.get('realm')}, mode {meta.get('mode')} (want personal, the default, and "
             "talk, as launched)")
    ended = ts(ui.need("end", "the end tap")["start"])

    # Rendered on the phone within 5 s, by the app's receipts and by the UI test's own eyes.
    lines = [m for m in read_jsonl(d / "transcript.jsonl") if ts(m["emitted_at"]) < ended]
    cards = [m for m in read_jsonl(d / "cards.jsonl") if ts(m["emitted_at"]) < ended]
    renders: dict[str, float] = {}
    for r in read_jsonl(d / "renders.jsonl"):
        renders.setdefault(r["id"], ts(r["rendered_at"]))
    plain = [c for c in cards if c.get("kind") != "person"]
    persons = [c for c in cards if c.get("kind") == "person"]
    if len(lines) < 5 or len(plain) < 2 or not persons:
        fail(f"too little to judge: {len(lines)} lines, {len(plain)} cards, {len(persons)} person cards before the "
             f"end (need 5, 2, 1; the viewer sent {drove.get('says')} says)")
    worst = 0.0
    for kind, m in [("line", m) for m in lines] + [("card", m) for m in cards]:
        if m["id"] not in renders:
            fail(f"{kind} {m['id']} ({m.get('text', '')[:40]!r}) was never rendered on the phone")
        latency = renders[m["id"]] - ts(m["emitted_at"])
        worst = max(worst, latency)
        if latency > RENDER_MAX_S:
            fail(f"{kind} {m['id']} rendered {latency:.2f} s after emission (bar {RENDER_MAX_S:.0f} s)")
    watched_until = ui.at("cards")
    seen_cards = {r["id"]: ts(r["at"]) for r in ui.all("card_seen")}
    for c in plain:
        emitted = ts(c["emitted_at"])
        if emitted > watched_until - RENDER_MAX_S - UI_POLL_SLACK_S:
            continue
        if c["id"] not in seen_cards:
            fail(f"card {c['id']} ({c['text']!r}) never showed on the phone while the UI test watched, though the app "
                 "reported it rendered")
        if seen_cards[c["id"]] - emitted > RENDER_MAX_S + UI_POLL_SLACK_S:
            fail(f"card {c['id']} showed {seen_cards[c['id']] - emitted:.1f} s after emission")
    person_seen = [ts(r["at"]) for r in ui.all("person") if r["slug"] == SLUG]
    if not person_seen or person_seen[0] - ts(persons[0]["emitted_at"]) > RENDER_MAX_S + UI_POLL_SLACK_S:
        fail(f"`person.{SLUG}` did not show within {RENDER_MAX_S:.0f} s of its card's emission")

    # The transcript, read off the screen.
    look = ui.need("transcript", "the transcript look")
    shown = [norm(t) for t in look["lines"]]
    emitted = [norm(m["text"]) for m in lines]
    due = [norm(m["text"]) for m in lines if ts(m["emitted_at"]) <= ts(look["at"]) - RENDER_MAX_S]
    if shown != emitted[: len(shown)] or len(shown) < len(due):
        fail(f"the transcript shows {len(shown)} lines {shown[:3]}...; the server emitted {len(emitted)} "
             f"({len(due)} due by the look): {emitted[:3]}...")

    # The person card.
    if [c.get("person", {}).get("slug") for c in persons] != [SLUG]:
        fail(f"person cards {[c.get('person', {}).get('slug') for c in persons]}; want exactly [{SLUG!r}]")
    seen_people = {r["slug"] for r in ui.all("person")} | set(look["people"])
    if seen_people != {SLUG}:
        fail(f"the phone showed person cards {sorted(seen_people)}; want `person.{SLUG}` only")

    # The feedback, via the phone (w6): a side then its reason on one card, the other side then its reason on another.
    taps = [(t["card"], t["verdict"]) for t in ui.all("feedback")]
    if ([v for _, v in taps] != ["like", "excellent", "dislike", "miss"] or taps[0][0] != taps[1][0]
            or taps[2][0] != taps[3][0] or taps[2][0] == taps[0][0]):
        fail(f"the phone's feedback taps were {taps}; want like and excellent on one card, then dislike and miss "
             "on another")
    for shown_values, on in zip(ui.all("feedback_values"), (("like", "excellent"), ("dislike", "miss")), strict=False):
        other = FEEDBACK_SIDES["dislike" if on[0] == "like" else "like"]
        want = {v: "on" if v in on else "off" for v in FEEDBACK_SIDES[on[0]]}
        want.update({other[0]: "off", **{v: "<none>" for v in other[1:]}})
        got = {v: shown_values.get(v) for v in want}
        if got != want:
            fail(f"after {on[0]} then {on[1]} on {shown_values.get('card')}, the feedback keys read {got}; want {want}")
        line = {"like": "Sent: Like · Excellent", "dislike": "Sent: Don't like · Miss"}[on[0]]
        if (shown_values.get("state"), shown_values.get("line")) != ("sent", line):
            fail(f"after {on[0]} then {on[1]} on {shown_values.get('card')}, `feedback.<id>.state` read "
                 f"{shown_values.get('state')!r}, {shown_values.get('line')!r}; want 'sent', {line!r}")
    if len(ui.all("feedback_values")) != 2:
        fail(f"{len(ui.all('feedback_values'))} looks at the feedback keys after rating; want 2")
    phone = [e for e in events(d, "react") if e.get("via") == "phone"]
    reacts = [(e.get("target_id"), e.get("verdict")) for e in phone]
    if reacts != [taps[1], taps[3]]:                # w7: each card's feedback goes once, with its reason
        fail(f"`react` events via phone {reacts}; the phone tapped {taps}, so want only {[taps[1], taps[3]]}")
    if len({e.get("ref") for e in phone if e.get("ref")}) != len(phone):
        fail(f"each `react` needs a ref of its own: {[e.get('ref') for e in phone]}")

    # Typing.
    typed = [e for e in events(d, "say") if e.get("text") == SAY_TEXT]
    if len(typed) != 1:
        near = [e.get("text") for e in events(d, "say") if "check driver" not in str(e.get("text"))]
        fail(f"typing {SAY_TEXT!r} gave {len(typed)} exact `say` events (other says: {near})")

    # Off the record: the toggle, the events, and nothing taken on either side.
    off, on = ui.need("off", "the off tap"), ui.need("on", "the on tap")
    values = (off.get("value_before"), ui.need("off_value", "")["value"], ui.need("on_value", "")["value"])
    if values != ("on", "off", "on"):
        fail(f"record.toggle's accessibility value went {' -> '.join(map(str, values))}; want on -> off -> on")
    states = (ui.need("off_value", "")["state"], ui.need("on_value", "")["state"])
    if states != ("off", "on"):
        fail(f"record.state read {states[0]!r} off the record and {states[1]!r} back on; want off and on")
    outs, ins = events(d, "ai_out"), events(d, "ai_in")
    if len(outs) != 1 or len(ins) != 1:
        fail(f"{len(outs)} ai_out and {len(ins)} ai_in events for one off-and-on")
    out_at, in_at = ts(outs[0]["at"]), ts(ins[0]["at"])
    if not ts(off["start"]) <= out_at <= ts(off["end"]) + 1.0:
        fail(f"ai_out at {outs[0]['at']}, tap {off['start']} to {off['end']}: not within 1 s of the tap")
    if not out_at < ts(on["start"]) <= in_at:
        fail(f"ai_in at {ins[0]['at']} does not follow the second tap ({on['start']})")
    for name, rows in (("server", sampler.between(out_at + 0.25, in_at - 0.05)),
                       ("phone", phone_watch.between(out_at + 0.25, in_at - 0.05))):
        if not rows:
            fail(f"no observation of the {name}'s file while off the record (watcher error {phone_watch.error})")
        if rows[-1][1] != rows[0][1]:
            fail(f"the {name}'s file grew {(rows[-1][1] - rows[0][1]) / RATE:.2f} s while off the record")
    ended_by_app(d, ended)
    phone = phone_recording(run, meta["session_id"])
    stored = (d / "audio.pcm").read_bytes()
    # When the clip's first block played: no earlier than the launch, no later than any stored sample allows.
    t0_lo = ui.at("launching")
    before_out = [r for r in sampler.rows + phone_watch.rows if r[0] < out_at]
    t0_hi = t0_bound(before_out, lambda n: n / RATE)
    if t0_hi is None:
        fail("personal session: nothing was stored before going off the record")
    last = int(CLIP_S / BLOCK_S) - 1
    forbidden = {b for b in range(last + 1)
                 if t0_lo + b * BLOCK_S >= out_at + 0.25 and t0_hi + (b + 1) * BLOCK_S <= in_at - 0.25}
    if not forbidden:
        fail(f"personal session: the off-the-record span ({in_at - out_at:.1f} s) holds no whole source block, so the "
             "check cannot show nothing from it was kept")
    required = {b for b in range(last + 1)
                if t0_hi + (b + 1) * BLOCK_S <= ts(off["start"]) - 0.5
                or (t0_lo + b * BLOCK_S >= max(ts(on["end"]), in_at) + 0.75)}
    held = judge_blocks("personal session", phone, stored, d, forbidden=forbidden, required=required, stretches=2)
    print(f"personal {meta['session_id']}: {len(lines)} lines, {len(cards)} cards rendered, worst {worst:.2f} s; "
          f"transcript on screen {len(shown)} lines; ai_out {out_at - ts(off['end']):+.2f} s after the tap returned; "
          f"off {in_at - out_at:.1f} s; both copies hold blocks {describe(held)}, none of "
          f"{describe(sorted(forbidden))}")
    return f"{len(lines)} lines and {len(cards)} cards within {worst:.1f} s"


def company(run: IosRun, clip: Path) -> str:
    home = run.home("company")
    env = check_env(home)
    with server(env, "--stub", "--host", "127.0.0.1") as srv, Sampler(home) as sampler, \
            PhoneWatch(run, home) as phone_watch:
        ui = run.ui_test("A2PhoneFace", "testCompanyConsent",
                         app_env(srv["ws"], clip, FAMILIAR_REALM="company", CHECK_CONSENT_AFTER=6,
                                 CHECK_RECORD_SECONDS=8), timeout=150)
    if not ui.ok:
        fail(f"company session: {ui.why()}")
    sessions = sorted(home.glob("*/sessions/*/*/session.json"))
    if len(sessions) != 1 or sessions[0].relative_to(home).parts[0] != "company":
        fail(f"company session folders: {[str(p.parent.relative_to(home)) for p in sessions]}; want one under "
             "company/")
    if (home / "personal").exists() and any((home / "personal").rglob("*")):
        fail("a company session wrote under personal/")
    d = sessions[0].parent
    tap = ui.need("consent", "the consent tap")
    consents = events(d, "consent")
    if len(consents) != 1:
        fail(f"{len(consents)} consent events for one tap")
    at = ts(consents[0]["at"])
    if not ts(tap["start"]) <= at <= ts(tap["end"]) + 1.0:
        fail(f"consent at {consents[0]['at']}, tap {tap['start']} to {tap['end']}: not the tap's event")
    for name, rows in (("server", sampler.rows), ("phone", phone_watch.rows)):
        early = [n for t, n in rows if t < ts(tap["start"])]
        if not early:
            fail(f"no observation of the {name}'s file before the consent tap (watcher error {phone_watch.error})")
        if any(early):
            fail(f"the {name}'s file held {max(early) / RATE:.2f} s of audio before the consent tap")
    end = ts(ui.need("end", "the end tap")["start"])
    ended_by_app(d, end)
    stored = (d / "audio.pcm").read_bytes() if (d / "audio.pcm").exists() else b""
    phone = phone_recording(run, session_meta(d)["session_id"])
    held, _ = blocks(decode(phone))
    if not held:
        fail("company session: nothing was recorded after consent")
    first_block = held[0]
    t0_lo = ui.at("launching")
    t0_hi = t0_bound(sampler.rows + phone_watch.rows, lambda n: first_block * BLOCK_S + n / RATE)
    if t0_hi is None:
        fail("company session: no observation of stored audio after consent")
    last = int(CLIP_S / BLOCK_S) - 1
    forbidden = {b for b in range(last + 1) if t0_hi + (b + 1) * BLOCK_S <= ts(tap["start"]) - 0.25}
    required = {b for b in range(last + 1)
                if t0_lo + b * BLOCK_S >= at + 0.75 and t0_hi + (b + 1) * BLOCK_S <= end - 0.5}
    judge_blocks("company session", phone, stored, d, forbidden=forbidden, required=required, stretches=1)
    print(f"company {d.name}: consent {at - ts(tap['end']):+.2f} s after the tap returned; nothing on either side "
          f"before it; both copies hold blocks {describe(held)} ({len(stored) / 2 / RATE:.1f} s)")
    return f"company audio only after consent ({local(at)[11:19]})"


def main() -> None:
    with IosRun(CHECK) as run:
        clip, ref, people = write_inputs(run)
        face = personal(run, clip, ref, people)
        consent = company(run, clip)
        print(run.summary())
    passed(f"A2 the phone's face: {face}; feedback items, typing and off the record reach the server; {consent}")


if __name__ == "__main__":
    main()
