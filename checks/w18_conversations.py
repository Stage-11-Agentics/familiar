"""W18 Conversations: the conversation digest written by the real model, and what one costs (PROTOCOL.md, w18).

A synthetic personal session (no server, no audio: its files written as a stopped session leaves them) holds about 45
minutes of a conference afternoon: a speaker from the people file met and promises made both ways, a stage talk, an
app question (his words to the app, never read), a stranger not in the file who names an attendee by first name, and
an attendee met by full name with a promise of Atin's. The people file is the conference's size (2 speakers, about
300 attendees, synthetic names). `familiar conversations <folder> --write` asks FAMILIAR_DIGEST_MODEL (default
claude-opus-5-5) on the real private canon, once, and the statement is:

1. one digest row, written by the model: two conversations or more; the speaker and the attendee matched to the
   people file, the stranger kept as heard and not matched; Atin never a person; a follow-up of Atin's and one of
   theirs, each resting on words said; the card under 40 words; MORE holds no word of the app question;
2. one `requests.jsonl` row (`trigger` `digest`, ok, its card's id, a price);
3. `familiar promises --json` lists the digest's follow-ups (`source` `digest`) and `familiar met --json` the speaker.

It prints the card, its MORE, the request's tokens and price, and an estimate for 90 minutes at an evening session's
pace (11,000 words heard): the lines at about 4 characters a token, scaled by words, the rest of the user turn (the
frame and the roster) as measured, the output at this run's tokens per conversation for 5 to 15 conversations, and the
canon a cache read (low) or a cold hour write (high). One request, about $0.06; bounded by the checks' spend ledger.
Run: `checks/on_atlas.sh w18_conversations.py [--model M]`.
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).parent))
from lib import check_env, fail, familiar, passed, read_jsonl, spend_guard, spend_record, temp_home  # noqa: E402

DAY = "2026-12-05"
T0 = dt.datetime(2026, 12, 5, 14, 0, 0, tzinfo=dt.timezone(dt.timedelta(hours=-8)))
SID = "20261205-135900-c18w18"
EVENING_WORDS = 11_000            # words heard in 90 minutes at an evening session's pace (about 37,600 in 5 hours)
FIRST = ["Ada", "Bram", "Celia", "Dario", "Elin", "Faris", "Greta", "Hugo", "Ines", "Jules", "Kemal", "Lior",
         "Mira", "Niko", "Oona", "Pavel", "Quinn", "Rosa", "Silas", "Tova"]
LAST = ["Abara", "Bellweather", "Castellan", "Drummond", "Eskildsen", "Fairholm", "Gutierrez", "Halvorsen",
        "Iwasaki", "Jovanovic", "Kowalczyk", "Lindqvist", "Moreau", "Nakashima", "Oyelaran"]
SPEAKERS = [
    {"name": "Priya Halloran", "slug": "priya-halloran", "kind": "speaker",
     "one_line": "Builds robot hands that learn from play."},
    {"name": "Okonkwo Brennan", "slug": "okonkwo-brennan", "kind": "speaker",
     "one_line": "Studies how teams of agents divide work."},
]
NAMED_ATTENDEES = [{"name": "Lena Marquardt", "slug": "lena-marquardt", "kind": "attendee"},
                   {"name": "Jonah Feld", "slug": "jonah-feld", "kind": "attendee"}]
APP = "App question: can you make the card text bigger on the lock screen?"
LINES = [
    # 2:00 PM: Priya Halloran, a speaker in the file.
    (0, "Hi, sorry to jump in, I'm Priya Halloran, I saw you at the morning session."),
    (6, "Oh hey, I'm Atin. I loved your talk yesterday on the hands that learn from play."),
    (14, "Thank you. We just finished a new set of recordings where the hands teach each other a knot."),
    (24, "That's wild. I run a fleet of software agents that keep shared notes, and they teach each other too."),
    (36, "How do they share what they learned? Is it a log, or a summary, or something else?"),
    (46, "Mostly plain files. Each agent writes down a rule when it learns one, and the next one reads the file."),
    (60, "That is close to what we do with the knots. I'll send you the link to our dataset tonight, it's public now."),
    (74, "Amazing. And I'll write up how the notes work and send it to you by Sunday."),
    (84, "Perfect, my email is on the conference site. Let's talk again after the closing panel."),
    (96, "Deal. Enjoy the afternoon."),
    # 2:10 PM: a stage talk.
    (600, "Please welcome our next speaker, Okonkwo Brennan, on how teams of agents divide their work."),
    (612, "Thank you. I want to start with a puzzle: why do teams of agents duplicate so much effort?"),
    (630, "In our runs, half the work was done twice, because no agent could see what the others had claimed."),
    (652, "The fix was not smarter agents. It was a shared board where a claim is visible before the work begins."),
    (676, "Once claims were visible, duplicate work dropped from half to about a tenth."),
    (700, "The second lesson is that a claim needs an expiry, or a stalled agent blocks everyone behind it."),
    (724, "So every claim in our system lapses after ten minutes unless the agent renews it."),
    (750, "Let me end with the open question: who decides when two agents disagree about whether a job is done?"),
    (775, "Thank you all, I think we have a few minutes for questions."),
    # 2:21 PM: his words to the app.
    (1260, APP),
    # 2:25 PM: a stranger, not in the file, who names Lena (an attendee) by first name.
    (1500, "Is this seat taken? I'm Tomasz Wierzbicki, I make tools for choirs that rehearse remotely."),
    (1510, "Not at all, sit down. I'm Atin. Choirs, that's a new one for me here."),
    (1520, "Latency is the whole problem. Singers drift if they hear each other more than twenty milliseconds late."),
    (1534, "We had the same fight with live transcription this week, every second of delay changes how people talk."),
    (1548, "Lena told me you two talked about memory for agents at breakfast. She said you have a board for it."),
    (1560, "Yes, a swarm board. We should get coffee tomorrow at nine before the first talk and I'll show you."),
    (1572, "Yes, and I'll bring the prototype headset so you can hear the drift yourself."),
    (1584, "Great. Nine, by the coffee cart near the main hall."),
    # 2:40 PM: Jonah Feld, an attendee in the file, by full name.
    (2400, "Jonah Feld, good to finally meet you in person after all those emails."),
    (2408, "Jonah! Likewise. How is the archive project going?"),
    (2416, "Slowly. We have forty years of field recordings and nobody who can say what is on most of them."),
    (2430, "Could an agent listen and write a first index? Even a rough one would help you sort them."),
    (2442, "That's the hope. Do you know anyone at the city sound library who works on audio?"),
    (2452, "I do, Maya runs their audio team. I'll introduce you to her by email tonight."),
    (2462, "That would mean a lot, thank you. I can send you a sample of ten recordings to try."),
    (2474, "Please do, I'll run them through what we have and tell you what it hears."),
]


def at(seconds: float) -> str:
    return (T0 + dt.timedelta(seconds=seconds)).isoformat(timespec="milliseconds")


def people_file(path: Path) -> Path:
    crowd = [{"name": f"{f} {la}", "slug": f"{f}-{la}".lower(), "kind": "attendee"} for f in FIRST for la in LAST]
    path.write_text(json.dumps({"people": SPEAKERS + NAMED_ATTENDEES + crowd}))
    return path


def session(home: Path) -> Path:
    d = home / "personal" / "sessions" / DAY / SID
    d.mkdir(parents=True)
    (d / "session.json").write_text(json.dumps({
        "session_id": SID, "realm": "personal", "agent": "gregorovich", "canon": "private", "mode": "casual",
        "input": "phone", "sample_rate": 16000, "started_at": at(-60), "stopped_at": at(2490)}))
    with open(d / "transcript.jsonl", "w") as f:
        for i, (s, text) in enumerate(LINES):
            f.write(json.dumps({"type": "transcript", "id": f"t{i}", "text": text, "final": True,
                                "audio_start": s + 60, "audio_end": s + 65, "emitted_at": at(s)}) + "\n")
    for name in ("events.jsonl", "cards.jsonl", "requests.jsonl"):
        (d / name).touch()
    return d


def jsonl(text: str) -> list[dict]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.environ.get("FAMILIAR_DIGEST_MODEL") or "claude-opus-5-5")
    args = ap.parse_args()
    started = time.monotonic()
    spend_guard()
    with temp_home("familiar-w18conv-") as home:
        folder = session(home)
        env = check_env(home, real_canon=True, extra={"FAMILIAR_PEOPLE": str(people_file(home / "people.json")),
                                                      "FAMILIAR_DIGEST_MODEL": args.model})
        os.environ.update({"FAMILIAR_HOME": str(home), "FAMILIAR_PEOPLE": env["FAMILIAR_PEOPLE"]})
        from familiar import conversations as C
        from familiar import people as fpeople
        turn = C.user_turn(C.read_window(folder, None, at(2490)), fpeople.from_env())   # as the request will hold it
        fixed_chars = turn.index("<heard")
        cp = familiar(["conversations", str(folder), "--write", "--json"], env, timeout=400)
        usd = spend_record("w18_conversations", folder)
        if cp.returncode != 0:
            fail(f"familiar conversations --write exited {cp.returncode}: {cp.stderr.strip()[-400:]}")
        rows = [r for r in jsonl(cp.stdout) if r.get("row") == "digest"]
        if len(rows) != 1 or not rows[0].get("ok") or rows[0].get("skipped"):
            fail(f"one digest written by the model, not {rows}")
        r = rows[0]
        convs = r["conversations"]
        people = [p for c in convs for p in c["people"]]
        names = {p["name"]: p for p in people}
        follows = [f for c in convs for f in c["follow_ups"]]
        shape = [(c["kind"], c["from"][11:19], [p["name"] for p in c["people"]], len(c["follow_ups"])) for c in convs]
        if sum(1 for c in convs if c["kind"] == "conversation") < 2:
            fail(f"fewer than two conversations: {shape}")
        if any("atin" in n.lower() for n in names):
            fail(f"Atin is a person of his own digest: {shape}")
        for want, in_file in (("Priya Halloran", True), ("Jonah Feld", True), ("Tomasz Wierzbicki", False)):
            if want not in names or bool(names[want]["file"]) is not in_file:
                fail(f"{want} {'matched to' if in_file else 'kept apart from'} the people file: "
                     f"{[(p['name'], p['file'], p['unsure']) for p in people]}")
        heard = [(f["owner"], f["what"]) for f in follows if f["heard"]]
        if not any(o in ("atin", "both") for o, _ in heard) or not any(o == "them" for o, _ in heard):
            fail(f"a follow-up of Atin's and one of theirs, each heard: "
                 f"{[(f['owner'], f['person'], f['what'], f['heard']) for f in follows]}")
        text, more = r.get("text") or "", r.get("more") or ""
        if not r.get("card_id") or len(text.split()) >= 40 or not more:
            fail(f"the card {r.get('card_id')!r}: {text!r} ({len(text.split())} words); MORE {more!r}")
        if "bigger" in more.lower() or "lock screen" in more.lower():
            fail(f"the app question reached the digest: {more!r}")
        req = [q for q in read_jsonl(folder / "requests.jsonl") if q.get("trigger") == "digest"]
        if len(req) != 1 or not req[0].get("ok") or req[0].get("card_id") != r["card_id"] or not req[0].get("usd"):
            fail(f"one digest request row with its card and price: {req}")
        q = req[0]
        promises = [p for p in jsonl(familiar(["promises", "--json"], env, check=True).stdout)
                    if p.get("source") == "digest"]
        met = [m for m in jsonl(familiar(["met", "--json"], env, check=True).stdout) if m.get("source") == "digest"]
        if len(promises) < 2 or "priya-halloran" not in {m.get("slug") for m in met}:
            fail(f"the digest's promises {[(p['owner'], p['person'], p['what']) for p in promises]} and met "
                 f"{[m.get('name') for m in met]}")
        words = int(r["words"])
        from familiar.listener import est_usd
        heard_tokens = (len(turn) - fixed_chars) / 4          # spoken English, about 4 characters a token
        fixed = round(q["input_tokens"] - heard_tokens)       # the frame and the roster (names cost more a character)
        lines_in = round(heard_tokens * EVENING_WORDS / max(words, 1))
        per_conv = q["output_tokens"] / len(convs)
        canon = q["cache_read_input_tokens"] + q["cache_creation_input_tokens"]
        low = est_usd(q["model"], {"input_tokens": fixed + lines_in, "output_tokens": round(per_conv * 5),
                                   "cache_read_input_tokens": canon})
        high = est_usd(q["model"], {"input_tokens": fixed + lines_in + 2 * canon,   # the canon's cold hour write
                                    "output_tokens": round(per_conv * 15)})
        est = f"${low:.2f} to ${high:.2f}"
        print(f"card: {text}")
        print("more:\n" + more)
        print(f"request: {q['model']}, {words} words heard, {q['input_tokens']} in, "
              f"{q['cache_creation_input_tokens']} cache write, {q['cache_read_input_tokens']} cache read, "
              f"{q['output_tokens']} out, {q['latency_s']} s, ${q['usd']:.4f}")
        print(f"estimate: the frame and roster {fixed} tokens, the lines {lines_in} at {EVENING_WORDS:,} words, "
              f"{per_conv:.0f} tokens out a conversation, the canon {canon}: {est} a 90-minute digest")
    passed(f"W18 Conversations: {args.model} wrote {len(convs)} conversations {shape}; the speaker and the attendee "
           f"matched, the stranger kept apart, Atin never a person; {len(heard)} follow-ups heard; card "
           f"{len(text.split())} words; promises {len(promises)} and met {[m['name'] for m in met]} from the digest; "
           f"${usd:.4f} for {words} words ({q['input_tokens']} in, {q['output_tokens']} out, {q['latency_s']} s); "
           f"about {est} for 90 minutes at an evening session's pace; "
           f"{time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    main()
