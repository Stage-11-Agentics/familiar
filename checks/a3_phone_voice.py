"""A3 No voice on the phone: a line to say arrives as a card.

Atin, Dec 5: Familiar never speaks through the phone. The server sends no `proposal` and no `speak`; every line an agent
would have said is an ordinary card carrying `would_say: true`. So the accept, the held `speak`, the utterance, its
`spoken` receipt and the proposals' closes and expiry are no longer proved here.

The fake listener (`--listener fake`) returns such a line on every fourth trigger that is not a card's (the first is
trigger 4); a viewer the check opens sends `say` every second until the session's cards hold one, then only watches.
FAMILIAR_SPEECH=silent throughout, so anything the app voiced would be in its speech log
(`Library/Application Support/Familiar/speech.jsonl`). Both sessions run `--stt off`, so the app's file input is a
generated 45 s tone (lib's `write_wav`), not speech.

In a casual session (no FAMILIAR_MODE: casual is the default since Atin's Nov 30 feedback) and in a talk session
(FAMILIAR_MODE=talk):

- the viewer receives the line as a `card` with `would_say`, kind comment, and the session's cards.jsonl holds it;
- the phone shows it as `card.<id>`, its `.text` labelled with the server's text, and sends `rendered` for it;
- no `proposal.` element ever shows, the card has no SAY OUT LOUD (`card.<id>.say`), and the top line's STOP key
  (`speech.stop`) never reads `speaking`; the card is still on screen CHECK_WATCH_SECONDS later;
- the viewer receives no `proposal` and no `speak`, proposals.jsonl stays empty, the events hold no `speak`, `spoken`
  or `proposal_closed`, and the phone logs no utterance.

In the casual session the UI test also gives the card the feedback `like` then its reason `useful` (*(w6)*
`feedback.<id>.like`, `feedback.<id>.useful`): one `react`, useful, `via` phone, and nothing is spoken after it.

Run: `checks/on_atlas.sh a3_phone_voice.py` or `uv run --frozen python checks/a3_phone_voice.py` on Atlas.
Budget: about 100 s plus the build (cold on every on_atlas.sh run).
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, UiResult, app_env, drive_says, events, find_session, session_meta, ts
from lib import check_env, fail, passed, read_jsonl, server, write_wav

CHECK = "a3_phone_voice.py"
LINE_PREFIX = "fake proposal "      # the fake listener's line to say (familiar/engines.py)
WATCH_S = 10.0                      # how long the phone is watched once the line is on screen
SPEECH_LOG = "Library/Application Support/Familiar/speech.jsonl"


def norm(text: str) -> str:
    return " ".join(str(text).split())


def lines_to_say(d: Path) -> list[dict]:
    """The session's cards that carry `would_say`."""
    return [c for c in read_jsonl(d / "cards.jsonl") if c.get("would_say")]


def speech_rows(run: IosRun, since: float) -> list[dict]:
    """The app's speech log rows of utterances that started at or after `since`."""
    path = run.sim.data_container() / SPEECH_LOG
    rows = read_jsonl(path) if path.exists() else []
    return [r for r in rows if ts(r["started_at"]) >= since - 0.05]


def drive(run: IosRun, clip: Path, mode: str, test: str, **extra) -> tuple[UiResult, Path, dict]:
    """One session of `mode`: the UI test `test`, with a viewer saying until the session holds a line to say."""
    home = run.home(mode)
    drove: dict = {}
    with server(check_env(home), "--stt", "off", "--listener", "fake", "--host", "127.0.0.1") as srv:
        def during(ui) -> None:
            drove.update(asyncio.run(drive_says(srv["ws"], home, every=1.0, enough=lambda d: bool(lines_to_say(d)),
                                                max_says=14, alive=ui.running, stop_after=30)))

        ui = run.ui_test("A3PhoneVoice", test,
                         app_env(srv["ws"], clip, CHECK_LINE_PREFIX=LINE_PREFIX, CHECK_WATCH_SECONDS=WATCH_S, **extra),
                         timeout=180, during=during)
    if not ui.ok:
        fail(f"{mode} session: {ui.why()} (the viewer sent {drove.get('says')} says)")
    d = find_session(home)
    if d is None:
        fail(f"{mode} session: the server holds no session")
    if session_meta(d).get("mode") != mode:
        fail(f"the {mode} session is {session_meta(d).get('mode')!r} (with no FAMILIAR_MODE it is casual)")
    return ui, d, drove


def judge(run: IosRun, mode: str, ui: UiResult, d: Path, drove: dict) -> dict:
    """The line to say reached the viewer and the phone as a card, and nothing was proposed, spoken or voiced."""
    rows = {c["id"]: c for c in lines_to_say(d)}
    if not rows:
        fail(f"{mode}: no card with `would_say` after {drove.get('says')} says")
    seen = ui.need("line", "the line to say on screen")
    cid = seen.get("id")
    if cid not in rows:
        fail(f"{mode}: the phone showed {cid!r} as the line to say; cards with `would_say`: {list(rows)}")
    row = rows[cid]
    if row.get("kind") != "comment" or not str(row.get("text", "")).startswith(LINE_PREFIX):
        fail(f"{mode}: the line to say is {row.get('kind')!r} {row.get('text')!r}; want a comment card of the fake's")
    if norm(seen.get("text", "")) != norm(row["text"]):
        fail(f"{mode}: `card.{cid}.text` was labelled {seen.get('text')!r}; the server sent {row['text']!r}")
    sent = [m for m in drove.get("seen", []) if m.get("type") == "card" and m.get("id") == cid]
    if not sent or sent[0].get("would_say") is not True:
        fail(f"{mode}: the viewer's card {cid}: {sent}; want it with would_say")
    if cid not in {r["id"] for r in read_jsonl(d / "renders.jsonl")}:
        fail(f"{mode}: no `rendered` receipt for {cid}")

    watched = ui.need("watched", "the watch with the line on screen")
    if watched.get("proposals") or watched.get("say") or watched.get("speaking") or not watched.get("card"):
        fail(f"{mode}: over the watch, `proposal.` elements {watched.get('proposals')}, SAY OUT LOUD "
             f"{watched.get('say')}, `speech.stop` speaking {watched.get('speaking')}, the card still there "
             f"{watched.get('card')} (want none, no, no, yes)")
    wrong = [m.get("type") for m in drove.get("seen", []) if m.get("type") in ("proposal", "speak")]
    if wrong:
        fail(f"{mode}: the viewer received {wrong}")
    if read_jsonl(d / "proposals.jsonl"):
        fail(f"{mode}: proposals.jsonl holds {read_jsonl(d / 'proposals.jsonl')}")
    spoke = [e.get("kind") for e in events(d) if e.get("kind") in ("speak", "spoken", "proposal_closed")]
    if spoke:
        fail(f"{mode}: the session's events hold {spoke}")
    utterances = speech_rows(run, ui.at("launching"))
    if utterances:
        fail(f"{mode}: the phone logged utterances: {[(r.get('id'), r.get('text')) for r in utterances]}")
    return row


def casual(run: IosRun, clip: Path) -> str:
    ui, d, drove = drive(run, clip, "casual", "testCasualLineIsACard")
    row = judge(run, "casual", ui, d, drove)
    reacts = [(e.get("verdict"), e.get("via")) for e in events(d, "react") if e.get("target_id") == row["id"]]
    if reacts != [("useful", "phone")]:             # w7: sent once, with its reason
        fail(f"the phone's reacts on {row['id']}: {reacts}; want useful via phone, once")
    print(f"casual {d.name}: {row['id']} ({row['text']!r}) shown as a card, liked (useful), nothing spoken; "
          f"{drove.get('says')} says")
    return f"casual showed the line as card {row['id']}, liked it (useful) and spoke nothing"


def talk(run: IosRun, clip: Path) -> str:
    ui, d, drove = drive(run, clip, "talk", "testTalkNeverProposes", FAMILIAR_MODE="talk")
    row = judge(run, "talk", ui, d, drove)
    if events(d, "react"):
        fail(f"talk: the phone reacted: {events(d, 'react')}")
    print(f"talk {d.name}: {row['id']} ({row['text']!r}) shown as a card, nothing proposed or spoken; "
          f"{drove.get('says')} says")
    return f"talk showed it as card {row['id']} with no proposal"


def main() -> None:
    with IosRun(CHECK) as run:
        clip = write_wav(run.dir / "a3-clip.wav", 45)       # a tone: speech-to-text is off in both sessions
        voice = casual(run, clip)
        quiet = talk(run, clip)
        print(run.summary())
    passed(f"A3 a line to say is a card, never voiced: {voice}; {quiet}")


if __name__ == "__main__":
    main()
