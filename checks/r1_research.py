"""R1 (w6) the composer's research: on the live listener (Haiku decides, Opus composes) with the private canon, the
conference people file and the speaker dossiers, a casual session whose transcript names a speaker:

(a) Atin asks for a line to say to that speaker: the composer reads the speaker's dossier (`read_dossier`, found) and
    its reply shows; (b) 90 s later (the card spacing), he asks about this week's news: the composer searches the web;
    (c) then a plain note: the deciding model reads the conversation, both tool exchanges in it, and answers. Every
    request ends without `error` (Familiar's key is enforced on the thinking-binding check, so a tool block that left
    the conversation invalid for either model would be a 400 here); every `requests.jsonl` row carries `tools`, its
    tool uses equal the `listener` message's, and its `system_sha256` is the canon's. Prints each request's latency and
    cost. Spends real money (about $0.10 to $0.30): guarded by the run's spend ledger.
"""
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    Client,
    check_env,
    fail,
    fixture,
    passed,
    private_canon,
    read_jsonl,
    run,
    server,
    session_dirs,
    sha,
    spend_guard,
    spend_record,
    temp_home,
    tone_pcm,
)

REF = {"turns": [  # under 15 s of speech: no pause trigger, so only the typed notes start requests
    {"start": 0.0, "end": 4.0, "text": "I caught Marlow Prentice's talk at the harbour forum on tide gauges."},
    {"start": 4.5, "end": 8.0, "text": "Right, the Saltmarsh Institute. He said satellite data was not the answer."},
    {"start": 8.5, "end": 11.5, "text": "I'd love to ask him something good if we meet."}]}
AUDIO_S = 13.0
ASK_DOSSIER = ("Give me one line I could say aloud to Marlow Prentice about his recent work, something only someone "
               "who read up on him would know. Read his dossier first.")
ASK_SEARCH = ("Search the web: what has been announced this week about AI conferences? "
              "Then give me one line to say aloud about it.")
ASK_PLAIN = "Thanks. Nothing more for now."
AGAIN = " I mean a line to say aloud, not a card."
CARD_GAP_S = 92.0          # the listener's card spacing is 90 s: a request after a shown card or line must clear it
DONE_TIMEOUT = 90.0
TRIES = 2                  # the deciding model chooses: it may answer a request for a line with a card
SCENARIO_TIMEOUT = 720.0
GROWTH_MAX = 2000          # tokens a deciding prompt may grow by from one request to the next here


def phase(text: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {text}", flush=True)


async def idle(c: Client, seconds: float) -> None:
    """Read (and keep) whatever arrives for `seconds`, through quiet stretches; stops early only on close."""
    deadline = time.monotonic() + seconds
    while (left := deadline - time.monotonic()) > 0:
        msg = await c.next(min(5.0, left))
        if msg is not None and msg.get("type") == "__closed__":
            fail(f"the socket closed while waiting; last messages {[m.get('type') for m in c.seen[-8:]]}")


async def request(c: Client, text: str) -> tuple[dict, dict, float]:
    """Send a `say`; return its `listener` thinking and done, and the wall seconds between them."""
    phase(f"say: {text[:60]}")
    await c.send(type="say", text=text)
    thinking = await c.expect("listener", 15, state="thinking", trigger="say")
    t0 = time.monotonic()
    done = await c.expect("listener", DONE_TIMEOUT, state="done", id=thinking["id"])
    phase(f"{thinking['id']} done: {done['outcome']} {done.get('held') or ''}")
    return thinking, done, round(time.monotonic() - t0, 2)


def uses(done: dict, tool: str) -> list[dict]:
    return [u for call in done.get("calls") or [] for u in call.get("tools") or [] if u.get("tool") == tool]


def summary(name: str, done: dict, wall: float) -> str:
    calls = done.get("calls") or []
    tools = [u for c in calls for u in c.get("tools") or []]
    parts = " + ".join(f"{c['model'].replace('claude-', '')} {c['latency_s']:.2f} s ${c['usd']:.4f}" for c in calls)
    line = (f"{name}: {done['outcome']}{' ' + done['held'] if done.get('held') else ''}, {wall:.2f} s, "
            f"${sum(c['usd'] for c in calls):.4f} ({parts}); tools {json.dumps(tools)}")
    print(line, flush=True)
    return line


async def ask_for(c: Client, text: str, tool: str, shown: dict) -> list[tuple[dict, dict, float]]:
    """Ask for a line until the composer used `tool` (at most TRIES), each ask clearing the card spacing of the last
    card or line shown. Returns every try; the last is the one judged."""
    tries = []
    for n in range(TRIES):
        if shown.get("at") is not None:
            phase("waiting out the card spacing")
            await idle(c, max(0.0, CARD_GAP_S - (time.monotonic() - shown["at"])))
        sent = time.monotonic()
        got = await request(c, text + (AGAIN if n else ""))
        tries.append(got)
        if got[1]["outcome"] in ("card", "proposal"):
            shown["at"] = sent
        if uses(got[1], tool):
            break
    return tries


async def scenario(ws: str) -> dict:
    async with Client(ws) as c:
        await c.send(type="start", realm="personal", agent="gregorovich", input="file", sample_rate=16000,
                     mode="casual")
        await c.expect("started", 10)
        pcm, step = tone_pcm(AUDIO_S), 16000                       # 0.5 s frames, as fast as the server takes them
        for i in range(0, len(pcm) // 2, step // 2):
            await c.audio(i, pcm[2 * i: 2 * (i + step // 2)])
        await c.expect("transcript", 20, text=REF["turns"][-1]["text"])
        shown: dict = {}
        a = await ask_for(c, ASK_DOSSIER, "read_dossier", shown)
        b = await ask_for(c, ASK_SEARCH, "web_search", shown)
        p = [await request(c, ASK_PLAIN)]
        await c.send(type="stop")
        await c.expect("stopped", 60)
        return {"a": a, "b": b, "c": p}


async def bounded(coro) -> dict:
    try:
        return await asyncio.wait_for(coro, SCENARIO_TIMEOUT)
    except asyncio.TimeoutError:
        fail(f"the scenario did not finish in {SCENARIO_TIMEOUT:.0f} s")
        raise AssertionError from None


def main() -> None:
    spend_guard()
    canon = private_canon()
    with temp_home() as home:
        ref = home / "ref.json"
        ref.write_text(json.dumps(REF))
        env = check_env(home, real_canon=True, extra={
            "FAMILIAR_PEOPLE": str(fixture("people/people.json")), "FAMILIAR_DOSSIERS": str(fixture("people/dossiers")),
            "FAMILIAR_MODEL": "claude-haiku-5-5", "FAMILIAR_EFFORT": "medium", "HEARTH_HOME": str(home / "hearth")})
        for name in ("FAMILIAR_COMPOSE_MODEL", "FAMILIAR_COMPOSE_EFFORT", "FAMILIAR_COMPOSE_FOR",
                     "FAMILIAR_COMPOSE_SEARCH", "FAMILIAR_COMPOSE_DEADLINE"):
            env.pop(name, None)                                     # the defaults are what is proved
        d = None
        try:
            with server(env, "--stt", f"script:{ref}", "--listener", "live") as info:
                got = run(bounded(scenario(info["ws"])))
            d = next(iter(session_dirs(home, "personal")), None)
        finally:
            if d is not None:
                print(f"spend recorded: ${spend_record('r1', d):.4f}")
        if d is None:
            fail("no session folder")
        lines = [summary(f"{k}{n + 1 if len(got[k]) > 1 else ''}", done, wall)
                 for k in ("a", "b", "c") for n, (_, done, wall) in enumerate(got[k])]
        verify(got, d, canon.read_bytes())
    passed("composer research: " + "; ".join(lines))


def verify(got: dict, d: Path, canon: bytes) -> None:
    for key, what in (("a", "the dossier line"), ("b", "the news line"), ("c", "the plain note")):
        for _, done, _ in got[key]:
            if done["outcome"] == "error":
                fail(f"{what}: the request ended in error ({done.get('held')}): a tool block may have left the "
                     f"conversation invalid; see serve.log")
    a, b = got["a"][-1][1], got["b"][-1][1]
    read = uses(a, "read_dossier")
    if not any(u.get("found") and u.get("slug") == "marlow-prentice" for u in read):
        fail(f"the dossier line: the composer did not read marlow-prentice's dossier (tools {read}, calls "
             f"{a.get('calls')}, outcome {a['outcome']})")
    if a["outcome"] not in ("proposal", "card"):
        fail(f"the dossier line: nothing showed ({a['outcome']} {a.get('held')})")
    if not uses(b, "web_search"):
        fail(f"the news line: the composer did not search the web (calls {b.get('calls')}, outcome {b['outcome']})")
    if not any(c.get("model") == "claude-opus-5-5" for c in b.get("calls") or []):
        fail("the news line: the composer was not asked, so it never read the dossier exchange")
    rows = read_jsonl(d / "requests.jsonl")
    want = sha(canon)
    for i, r in enumerate(rows):
        if not isinstance(r.get("tools"), list):
            fail(f"request row {i} has no `tools` list: {r}")
        if r.get("system_sha256") != want:
            fail(f"request row {i}'s system_sha256 is not the canon's")
        if r.get("ok") is not True:
            fail(f"request row {i} ({r.get('model')} {r.get('step')}) is not ok: {r}")
    for thinking, done, _ in got["a"] + got["b"] + got["c"]:
        mine = [r for r in rows if r.get("listener_id") == thinking["id"]]
        if [r["tools"] for r in mine] != [c.get("tools") for c in done.get("calls") or []]:
            fail(f"{thinking['id']}: the rows' tools {[r['tools'] for r in mine]} differ from the `listener` "
                 f"message's {[c.get('tools') for c in done.get('calls') or []]}")
    searched = [r for r in rows if r.get("web_search_requests")]
    if not searched or not all(float(r["usd"]) >= 0.01 for r in searched):
        fail(f"a searching call's row lacks web_search_requests or its $0.01 a search: {searched}")
    # (review item 4) a search's results never ride the later requests: the next deciding prompt grows by the line,
    # the note and the new turn, not by the results the composer read
    prompts = {thinking["id"]: prompt(rows, thinking["id"]) for thinking, _, _ in got["a"] + got["b"] + got["c"]}
    print(f"deciding prompt tokens per request: {prompts}", flush=True)
    before, after = prompt(rows, got["b"][-1][0]["id"]), prompt(rows, got["c"][-1][0]["id"])
    read = prompt(rows, got["b"][-1][0]["id"], "compose")
    if after - before > GROWTH_MAX:
        fail(f"the deciding prompt grew {after - before} tokens after the search (from {before} to {after}; the "
             f"composer read {read}): the search's results rode into the shared conversation")


def prompt(rows: list[dict], listener_id: str, step: str = "decide") -> int:
    """The prompt tokens, cache included, of a request's last call of `step`."""
    mine = [r for r in rows if r.get("listener_id") == listener_id and r.get("step") == step]
    return sum(int(mine[-1].get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens",
                                                   "cache_creation_input_tokens")) if mine else 0


if __name__ == "__main__":
    main()
