"""V1 Two voices, on the phone: the agent picked on the start screen puts the line it would say on the phone as a card.

Atin, Dec 5: Familiar never speaks through the phone, so the accept, the `speak`, the utterance and the two agents'
differing synthesizer voices are no longer proved here.

On Atlas, one build and one simulator (checks/ios.py), two sessions, each on its own `serve --stt off --listener fake`
(FAMILIAR_CANON_PHOSPHOR the synthetic Phosphor canon, HOME a fresh empty directory, so no real canon is reachable),
the app launched without autostart (the start screen; FAMILIAR_RESET=1, FAMILIAR_SPEECH=silent, a tone file input),
and a viewer sending `say` every second until the session's cards hold a line to say (`would_say`):

1. GregorOvich, the default: the start screen shows `agent.gregorovich` and `agent.phosphor`; the UI test taps no
   agent and taps `session.start` (casual is the default mode, with no mode choice since Atin's Nov 30 feedback),
   waits for the line's card and ends.
2. Phosphor: the UI test taps `agent.phosphor` and `session.start`, waits for the line's card and ends.

For each: the server's session began after the Start tap and its session.json says that agent and mode casual; the
phone shows the line as `card.<id>`, its `.text` the server's, a card the viewer received with `would_say` and no other
agent; no `proposal.` element shows, the viewer receives no `proposal` or `speak`, proposals.jsonl stays empty, the
events hold no `speak`, and the phone's speech log holds no utterance since the launch.

Run: `checks/on_atlas.sh v1_phone_voices.py` or `uv run --frozen python checks/v1_phone_voices.py` on Atlas.
Budget: about 90 s plus the build, within the harness's one 270 s deadline.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, app_env, drive_says, events, find_session, local, session_meta, ts
from lib import check_env, fail, passed, read_jsonl, server, write_wav

CHECK = "v1_phone_voices.py"
PHOSPHOR_CANON = Path(__file__).parent / "fixtures" / "canon-phosphor.md"
SPEECH_LOG = "Library/Application Support/Familiar/speech.jsonl"
AGENT_IDS = ("agent.gregorovich", "agent.phosphor")
LINE_PREFIX = "fake proposal "      # the fake listener's line to say (familiar/engines.py)


def norm(text: str) -> str:
    return " ".join(str(text).split())


def lines_to_say(d: Path) -> list[dict]:
    """The session's cards that carry `would_say`."""
    return [c for c in read_jsonl(d / "cards.jsonl") if c.get("would_say")]


def session(run: IosRun, clip: Path, agent: str) -> str:
    """One session on its own server, through the start screen; `phosphor` is tapped, `gregorovich` is the default
    (no tap). Returns the id of the card the phone showed its line to say as."""
    home = run.home(agent)
    (home / "home").mkdir(exist_ok=True)
    env = check_env(home, extra={"FAMILIAR_CANON_PHOSPHOR": str(PHOSPHOR_CANON), "HOME": str(home / "home")})
    drove: dict = {}
    with server(env, "--stt", "off", "--listener", "fake", "--host", "127.0.0.1") as srv:
        def during(ui) -> None:
            drove.update(asyncio.run(drive_says(srv["ws"], home, every=1.0, enough=lambda d: bool(lines_to_say(d)),
                                                max_says=16, alive=ui.running, stop_after=40)))

        tap_agent = "" if agent == "gregorovich" else agent
        ui = run.ui_test("V1PhoneVoices", "testAgentsLineIsACard",
                         app_env(srv["ws"], clip, autostart=False, CHECK_AGENT=tap_agent,
                                 CHECK_LINE_PREFIX=LINE_PREFIX), timeout=120, during=during)
    shown = (ui.get("start_screen") or {}).get("agents")
    if shown is not None and not all(a in shown for a in AGENT_IDS):
        fail(f"the start screen offers agents {shown}; PROTOCOL.md names {list(AGENT_IDS)} (GregorOvich the default)")
    if not ui.ok:
        fail(f"{agent} session: {ui.why()} (the viewer sent {drove.get('says')} says)")
    d = find_session(home)
    if d is None:
        fail(f"{agent} session: the server holds no session")
    meta = session_meta(d)
    tapped = ui.need("start", "the session.start tap")
    if ts(meta["started_at"]) < ts(tapped["start"]):
        fail(f"the {agent} session started at {meta['started_at']}, before the session.start tap "
             f"({local(ts(tapped['start']))}): no FAMILIAR_AUTOSTART was set")
    how = "picked on the start screen" if tap_agent else "the default, no agent tapped"
    if meta.get("agent") != agent or meta.get("mode") != "casual":
        fail(f"with {agent} {how} and the default mode (casual), session.json says agent {meta.get('agent')!r}, mode "
             f"{meta.get('mode')!r}")

    shown_line = ui.need("line", "the line to say on screen")
    cid = shown_line.get("id")
    row = next((c for c in lines_to_say(d) if c.get("id") == cid), None)
    if row is None:
        fail(f"the phone showed {cid!r} as the line to say; cards with `would_say`: {lines_to_say(d)}")
    if norm(shown_line.get("text", "")) != norm(row["text"]):
        fail(f"`card.{cid}.text` was labelled {shown_line.get('text')!r}; the server sent {row['text']!r}")
    sent = [m for m in drove.get("seen", []) if m.get("type") == "card" and m.get("id") == cid]
    if not sent or sent[0].get("would_say") is not True or sent[0].get("agent", agent) != agent \
            or row.get("agent", agent) != agent:
        fail(f"the {agent} session's card {cid}: the viewer received {sent}, cards.jsonl holds {row}; want it with "
             f"would_say and no other agent")
    if ui.need("watched", "the watch with the line on screen").get("proposals"):
        fail(f"a `proposal.` element showed in the {agent} session: {ui.need('watched', '')}")
    wrong = [m.get("type") for m in drove.get("seen", []) if m.get("type") in ("proposal", "speak")]
    if wrong or read_jsonl(d / "proposals.jsonl") or events(d, "speak"):
        fail(f"the {agent} session proposed or spoke: viewer {wrong}, proposals "
             f"{read_jsonl(d / 'proposals.jsonl')}, speak events {events(d, 'speak')}")

    path = run.sim.data_container() / SPEECH_LOG
    since = ui.at("launching")
    rows = [r for r in (read_jsonl(path) if path.exists() else []) if ts(r["started_at"]) >= since - 0.05]
    if rows:
        fail(f"the {agent} session's phone logged utterances {[(r.get('id'), r.get('text')) for r in rows]}")
    print(f"{agent} ({how}) {d.name}: {cid} {row['text']!r} shown as a card, nothing spoken; "
          f"{drove.get('says')} says")
    return cid


def main() -> None:
    with IosRun(CHECK) as run:
        clip = write_wav(run.dir / "v1-clip.wav", 90)
        greg = session(run, clip, "gregorovich")
        phos = session(run, clip, "phosphor")
        print(run.summary())
    passed(f"V1 two voices on the phone: GregorOvich (the default) showed its line to say as card {greg}; Phosphor, "
           f"picked on the start screen, showed its own as card {phos}; neither spoke")


if __name__ == "__main__":
    main()
