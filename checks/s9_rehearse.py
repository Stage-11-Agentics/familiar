"""S9, the top command (`familiar rehearse <clip>`): one end-to-end run through the real server, STT, listener and
panel, after which S1 to S8's checks hold on that one session and its folder is complete. Out of the swarm's reach.

Usage: uv run --frozen python checks/s9_rehearse.py [clip]   (defaults to the talk fixture; the clip's .ref.json,
.ref.txt and .offline-large-v3.txt must sit beside it)
"""
import contextlib
import datetime as dt
import json
import os
import shlex
import shutil
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    LAG_MEDIAN_S,
    RATE,
    RENDER_MAX_S,
    REPO,
    WER_FACTOR,
    audio_matches,
    check_env,
    decode_pcm,
    fail,
    familiar,
    fixture,
    keep_live,
    last_json,
    on_atlas,
    one_session,
    parse_local,
    passed,
    private_canon,
    read_jsonl,
    server,
    session_dirs,
    spend_guard,
    spend_record,
    tailnet_host,
    tailnet_hosts,
    temp_home,
    tls_args,
    wer,
)

SPEED = 2.0
LISTENER_ENV = ("FAMILIAR_MODEL", "FAMILIAR_EFFORT", "FAMILIAR_COMPOSE_MODEL", "FAMILIAR_COMPOSE_EFFORT")
PAUSE, RESUME = 240.0, 270.0
KINDS = {"comment", "question", "fact", "remember"}
FILES = ["session.json", "audio.pcm", "transcript.jsonl", "cards.jsonl", "proposals.jsonl", "events.jsonl",
         "requests.jsonl", "renders.jsonl"]


@contextlib.contextmanager
def atlas_server(local_home: Path, *args: str):
    """`familiar serve` on Atlas (MLX never runs on Hyperion's GPU): this working tree is copied there, the server
    runs under a remote temporary FAMILIAR_HOME, and on exit that home is copied back into `local_home`."""
    key = f"{os.uname().nodename.split('.')[0]}-rehearse-{os.getpid()}"
    remote = f"swarm/familiar-remote/{key}"
    ssh = ["ssh", "-o", "BatchMode=yes", "atlas"]
    prefix = "export PATH=$HOME/.local/bin:/opt/homebrew/bin:$PATH; "
    subprocess.run([*ssh, f"mkdir -p ~/{remote}/repo ~/{remote}/home"], check=True)
    subprocess.run(["rsync", "-a", "--delete", "--exclude", ".git", "--exclude", ".venv", "--exclude", "__pycache__",
                    "--exclude", ".ruff_cache", "--exclude", ".swarm", f"{REPO}/", f"atlas:{remote}/repo/"], check=True)
    host = "atlas.example.ts.net"
    env = (f"FAMILIAR_HOME=$HOME/{remote}/home FAMILIAR_CANON_PRIVATE=$HOME/familiar-fixtures/canon/private.md "
           f"FAMILIAR_KEY_FILE=$HOME/.gregorovich/familiar-key.env")
    # (w5) the listener's models as the caller set them (the deploy's: Haiku decides, Opus composes)
    env += "".join(f" {k}={shlex.quote(os.environ[k])}" for k in LISTENER_ENV if os.environ.get(k))
    tls = f"--tls-cert $HOME/familiar-fixtures/tls/{host}.crt --tls-key $HOME/familiar-fixtures/tls/{host}.key"
    # (the verifier of b6b5aa9c, 5) loopback and Atlas's tailnet address alone, never every address of Atlas's
    tls += f" --host 127.0.0.1 --host {socket.gethostbyname(host)}"
    env += f" FAMILIAR_TAILNET_HOST={host}"
    start = (f"{prefix}cd ~/{remote}/repo && uv sync -q --frozen && {env} nohup uv run --frozen python -m familiar "
             f"serve --port 0 --ready-file ~/{remote}/ready.json {tls} {' '.join(args)} "
             f"> ~/{remote}/serve.log 2>&1 < /dev/null & echo $!")
    pid = subprocess.run([*ssh, start], capture_output=True, text=True, check=True).stdout.strip().splitlines()[-1]
    try:
        deadline = time.monotonic() + 180
        while True:
            cp = subprocess.run([*ssh, f"cat ~/{remote}/ready.json 2>/dev/null"], capture_output=True, text=True)
            if cp.stdout.strip():
                info = json.loads(cp.stdout)
                break
            if subprocess.run([*ssh, f"kill -0 {pid}"], capture_output=True).returncode != 0:
                log = subprocess.run([*ssh, f"tail -20 ~/{remote}/serve.log"], capture_output=True, text=True).stdout
                fail(f"the server on Atlas exited before ready: {log[-600:]}")
            if time.monotonic() > deadline:
                fail("the server on Atlas was not ready within 180 s")
            time.sleep(1)
        port = int(info["url"].rsplit(":", 1)[1].split("/")[0])
        yield {"host": host, "port": port, "ws": f"wss://{host}:{port}/ws"}
    finally:
        subprocess.run([*ssh, f"kill -TERM {pid}; for i in $(seq 30); do kill -0 {pid} 2>/dev/null || break; "
                              f"sleep 0.5; done; kill -KILL {pid} 2>/dev/null; true"], check=False)
        subprocess.run(["rsync", "-a", f"atlas:{remote}/home/", f"{local_home}/"], check=False)
        subprocess.run([*ssh, f"/bin/rm -rf ~/{remote}"], check=False)


def c11_cli() -> str:
    cli = os.environ.get("C11_BUNDLED_CLI_PATH") or shutil.which("c11h") or shutil.which("c11")
    if not cli:
        fail("no c11 viewer: neither C11_BUNDLED_CLI_PATH, c11h nor c11 is available")
    return cli


def viewer(*args: str) -> subprocess.CompletedProcess:
    cp = subprocess.run([c11_cli(), "show", *args], capture_output=True, text=True, timeout=30)
    if cp.returncode == 0 and args and args[0] != "close":
        keep_live(c11_cli(), cp.stdout + cp.stderr)
    return cp


CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


def headless_panel(url: str, profile: Path) -> subprocess.Popen | None:
    """A second viewer the operator never sees: the panel in headless Chrome with a throwaway profile. A `c11 show`
    viewer in a workspace the operator is not looking at is suspended by WebKit, keep-live or not (lead 2's test,
    Nov 23: renders came in two bursts about 195 s apart and stopped by 420 s), so S4 would fail for where the
    operator happens to look. Renders from either viewer count."""
    if not CHROME.exists():
        print("no Chrome: S4 relies on the c11 viewer alone", flush=True)
        return None
    return subprocess.Popen([str(CHROME), "--headless=new", "--disable-gpu", "--no-first-run",
                             "--no-default-browser-check", f"--user-data-dir={profile}",
                             "--disable-background-timer-throttling", "--disable-renderer-backgrounding", url],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def stop_headless(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    with contextlib.suppress(ProcessLookupError):
        os.killpg(proc.pid, 15)
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, 9)
        proc.wait(timeout=10)


def s1(session: Path, clip: Path, reconnects: int) -> str:
    full = decode_pcm(clip)
    expected = full[: int(PAUSE * RATE) * 2] + full[int(RESUME * RATE) * 2:]
    problem = audio_matches((session / "audio.pcm").read_bytes(), expected, read_jsonl(session / "events.jsonl"))
    if problem:
        fail(f"S1: {problem} (clip minus the AI-out gap)")
    if reconnects < 3:
        fail(f"S1: {reconnects} reconnects; --drop 10% must cause at least 3")
    return f"S1 audio sample-identical ({len(expected) // 2} samples), {reconnects} reconnects"


def streamed_words(turns: list[dict]) -> list[str]:
    """Reference words the stream carried: a turn that straddles the AI-out gap keeps the words whose time,
    spread evenly over the turn, falls outside the gap (dropping the whole turn made every streamed word in it
    an insertion)."""
    kept = []
    for t in turns:
        words = t["text"].split()
        span = max(t["end"] - t["start"], 1e-6)
        for i, w in enumerate(words):
            at = t["start"] + (i + 0.5) / len(words) * span
            if at <= PAUSE or at >= RESUME:
                kept.append(w)
    return kept


def s2(session: Path, clip: Path, events: dict) -> str:
    ref_turns = json.loads(clip.with_suffix(".ref.json").read_text())["turns"]
    ref = " ".join(streamed_words(ref_turns))
    baseline = wer(clip.with_suffix(".ref.txt").read_text(), clip.with_suffix(".offline-large-v3.txt").read_text())
    lines = [m for m in read_jsonl(session / "transcript.jsonl") if m.get("final")]
    if not lines:
        fail("S2: no final transcript lines")
    stream = wer(ref, " ".join(m["text"] for m in lines))
    if stream > WER_FACTOR * baseline:
        fail(f"S2: WER {stream:.4f} exceeds 2x offline ({WER_FACTOR * baseline:.4f})")
    # Arrival of session-audio second s: before the pause, started_at + s / SPEED; after it, session audio resumes
    # at second PAUSE and its sending restarts at the ai_in event, so ai_in.at + (s - PAUSE) / SPEED. Anchoring on
    # the events, not on assumed wall times, keeps the method correct however long the replay held the pause.
    t0, t_in = events["started"], events["ai_in"]
    lags = []
    for m in lines:
        s = float(m["audio_end"])
        arrived = t0.timestamp() + s / SPEED if s <= PAUSE else t_in.timestamp() + (s - PAUSE) / SPEED
        lags.append(parse_local(m["emitted_at"], f"line {m['id']}").timestamp() - arrived)
    median = statistics.median(lags)
    if median >= LAG_MEDIAN_S:
        fail(f"S2: median lag {median:.2f} s is not under {LAG_MEDIAN_S:.0f} s")
    return f"S2 WER {stream:.4f} (bar {WER_FACTOR * baseline:.4f}), median lag {median:.2f} s"


def s3(session: Path) -> str:
    cards = read_jsonl(session / "cards.jsonl")
    if not 1 <= len(cards) <= 6:
        fail(f"S3: {len(cards)} cards; expected 1 to 6")
    for c in cards:
        if c.get("kind") not in KINDS or not (c.get("text") or "").strip() or len(c["text"].split()) >= 40:
            fail(f"S3: card {c.get('id')} invalid: {c.get('kind')!r} {c.get('text')!r}")
    rows = read_jsonl(session / "requests.jsonl")
    if not rows:
        fail("S3: no model requests")
    for i, r in enumerate(rows):
        if not isinstance(r.get("usd"), (int, float)):
            fail(f"S3: request row {i} has no numeric usd")
        if any(q.get("model") == r.get("model") for q in rows[:i]) and not (r.get("cache_read_input_tokens") or 0) > 0:
            fail(f"S3: request row {i} ({r.get('model')}) had no cache hit")   # (w5) a cache per model
    spend = json.loads((session / "session.json").read_text()).get("spend") or {}
    if not all(isinstance(spend.get(k), (int, float)) for k in ("usd", "usd_per_hour")):
        fail(f"S3: session.json spend incomplete: {spend!r}")
    return f"S3 {len(cards)} cards, {len(rows)} requests, ${spend['usd']:.4f}"


def s4(session: Path) -> str:
    rendered: dict[str, dt.datetime] = {}
    for r in read_jsonl(session / "renders.jsonl"):  # two viewers: the first render of each item counts
        at = parse_local(r["rendered_at"], "rendered_at")
        rendered[r["id"]] = min(at, rendered.get(r["id"], at))
    items = read_jsonl(session / "transcript.jsonl") + read_jsonl(session / "cards.jsonl")
    worst = 0.0
    for m in items:
        if m["id"] not in rendered:
            fail(f"S4: {m['id']} was never rendered in the panel")
        worst = max(worst, (rendered[m["id"]] - parse_local(m["emitted_at"], m["id"])).total_seconds())
    if worst > RENDER_MAX_S:
        fail(f"S4: slowest render {worst:.2f} s after emission")
    return f"S4 {len(items)} items rendered, slowest {worst:.2f} s"


def s5(session: Path, events: dict) -> str:
    t_out, t_in = events["ai_out"], events["ai_in"]
    for r in read_jsonl(session / "requests.jsonl"):
        if t_out < parse_local(r["at"], "request at") < t_in:
            fail(f"S5: a model request at {r['at']} fell inside the AI-out gap")
    # A line for audio taken before ai_out may still be emitted just after it; no line may cover audio past the
    # pause point while out (S1's hash already proves no audio was stored during the gap).
    for m in read_jsonl(session / "transcript.jsonl"):
        if t_out < parse_local(m["emitted_at"], m["id"]) < t_in and float(m["audio_end"]) > PAUSE + 1.0:
            fail(f"S5: line {m['id']} covers audio taken during the AI-out gap")
    return f"S5 gap {t_out.strftime('%H:%M:%S')} to {t_in.strftime('%H:%M:%S')} local: no audio, no requests"


def s6(env: dict, clip: Path) -> str:
    cp = familiar(["request", "--realm", "personal", "--transcript", str(clip.with_suffix(".ref.json"))], env,
                  timeout=60, check=True)
    try:
        request = json.loads(cp.stdout)
    except ValueError:
        request = last_json(cp.stdout)
    system = request["system"]
    text = system if isinstance(system, str) else "".join(b["text"] for b in system)
    if text.encode() != private_canon().read_bytes():
        fail("S6: the request's system prompt is not the private canon, byte for byte")
    return "S6 system prompt equals the private canon byte for byte"


def proposals(session: Path) -> str:
    """T2 on the same run (Atin, Dec 5: nothing is spoken): no proposal and no speech; every line the listener offered
    to say is a card with `would_say`, named by one request row."""
    rows = read_jsonl(session / "proposals.jsonl")
    named = [r.get("proposal_id") for r in read_jsonl(session / "requests.jsonl") if r.get("proposal_id")]
    if rows or named:
        fail(f"T2 on S9: the server made proposals: proposals.jsonl {rows}, request rows name {named}")
    spoke = [e for e in read_jsonl(session / "events.jsonl") if e.get("kind") in ("speak", "spoken", "proposal_closed")]
    if spoke:
        fail(f"T2 on S9: the session has events of speech: {spoke}")
    said = [c for c in read_jsonl(session / "cards.jsonl") if c.get("would_say") is True]
    refs = [r.get("card_id") for r in read_jsonl(session / "requests.jsonl") if r.get("card_id")]
    for c in said:
        if c.get("kind") not in ("comment", "answer") or refs.count(c["id"]) != 1:
            fail(f"T2 on S9: the `would_say` card {c} is named by {refs.count(c['id'])} request rows; want a comment "
                 "or answer card named once")
    return f"nothing spoken: no proposal; {len(said)} would_say cards, each with one request row"


def s7(home: Path, session: Path) -> str:
    if json.loads((session / "session.json").read_text()).get("realm") != "personal":
        fail("S7: session.json realm is not personal")
    if (home / "company").exists() and any(p.is_file() for p in (home / "company").rglob("*")):
        fail("S7: a personal session wrote under the company store")
    return "S7 realm personal, stored only under personal/"


def s8(env: dict, home: Path, day: str) -> str:
    cp = familiar(["digest", "--day", day], env, timeout=300)
    if cp.returncode != 0:
        fail(f"S8: digest exited {cp.returncode}: {(cp.stderr or cp.stdout)[-400:]}")
    path = home / "personal" / "digests" / f"{day}.md"
    text = path.read_text() if path.exists() else ""
    heads = ["## What was said", "## People met", "## Questions worth chasing", "## Follow-ups"]
    pos = [text.find(h) for h in heads]
    if -1 in pos or pos != sorted(pos):
        fail(f"S8: digest {path} lacks its four sections in order")
    return "S8 digest written with its four sections"


def main() -> None:
    clip = Path(sys.argv[1]) if len(sys.argv) > 1 else fixture("talk.flac")
    for p in (clip, clip.with_suffix(".ref.json"), clip.with_suffix(".ref.txt"),
              clip.with_suffix(".offline-large-v3.txt")):
        if not p.exists():
            fail(f"missing {p}")
    spend_guard()
    with temp_home(prefix="familiar-rehearse-") as home:
        env = check_env(home, real_canon=True)
        session = None
        url = ""
        chrome = None
        try:
            serve_args = ("--stt", "whisper", "--listener", "live")
            if on_atlas():
                srv_cm = server(env, *serve_args, *tailnet_hosts(), *tls_args())
            else:
                srv_cm = atlas_server(home, *serve_args)
            with srv_cm as srv:
                if "port" in srv:
                    host, port = srv["host"], srv["port"]
                else:
                    host, port = tailnet_host(), int(srv["url"].rsplit(":", 1)[1].split("/")[0])
                url = f"https://{host}:{port}/?session=latest"
                cp = viewer(url)
                if cp.returncode != 0:
                    url = ""
                    fail(f"no c11 viewer: `c11 show` exited {cp.returncode}: {(cp.stderr or cp.stdout)[-300:]}")
                chrome = headless_panel(url, home / "chrome-profile")
                time.sleep(10)  # the panel loads and watches `latest` before the session starts
                ws = f"wss://{host}:{port}/ws"
                cp = familiar(["replay", str(clip), "--speed", str(SPEED), "--drop", "10%", "--realm", "personal",
                               "--canon", "private", "--agent", "gregorovich", "--input", "file",
                               "--pause-at", str(int(PAUSE)), "--resume-at", str(int(RESUME)), "--server", ws],
                              env, timeout=540)
                if cp.returncode != 0:
                    fail(f"replay exited {cp.returncode}: {(cp.stderr or cp.stdout)[-600:]}")
                result = last_json(cp.stdout)
                time.sleep(3)  # last renders reach the server
            session = one_session(home, "personal")
            missing = [f for f in FILES if not (session / f).exists()]
            if missing:
                fail(f"session folder incomplete: missing {missing}")
            meta = json.loads((session / "session.json").read_text())
            if not meta.get("stopped_at") or not isinstance(meta.get("spend"), dict):
                fail("session.json lacks stopped_at or spend")
            events = {}
            for e in read_jsonl(session / "events.jsonl"):
                if e.get("kind") in ("started", "ai_out", "ai_in") and e["kind"] not in events:
                    events[e["kind"]] = parse_local(e.get("at"), f"event {e['kind']}")
            for k in ("started", "ai_out", "ai_in"):
                if k not in events:
                    fail(f"no `{k}` event")
            summary = [s1(session, clip, int(result.get("reconnects", 0))), s2(session, clip, events), s3(session),
                       s4(session), s5(session, events), s6(env, clip), proposals(session), s7(home, session),
                       s8(env, home, session.parent.name)]
        finally:
            stop_headless(chrome)
            if url:
                viewer("close", url)
            for d in [session] if session is not None else session_dirs(home, "personal"):
                print(f"spend recorded: ${spend_record('s9', d):.4f}")
            digests = home / "personal" / "digests"
            if (digests / "requests.jsonl").exists():
                print(f"digest spend recorded: ${spend_record('s9-digest', digests):.4f}")
    for line in summary:
        print(line)
    passed("S9 rehearsal: S1 to S8 hold on one run; session folder complete")


if __name__ == "__main__":
    main()
