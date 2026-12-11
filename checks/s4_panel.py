"""S4: the face. The panel, served over the tailnet with HTTPS, shows each transcript line and card within 5 s of
the server emitting it. One c11 browser panel (`c11 show`), driven by this script; never a headless browser.
"""
import asyncio
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lib import (
    RATE,
    RENDER_MAX_S,
    Client,
    check_env,
    fail,
    keep_live,
    one_session,
    parse_local,
    passed,
    read_jsonl,
    run,
    server,
    tailnet_host,
    tailnet_hosts,
    temp_home,
    tls_args,
)

FRAME_SECONDS = 0.5


def c11_cli() -> str:
    cli = os.environ.get("C11_BUNDLED_CLI_PATH") or shutil.which("c11h") or shutil.which("c11")
    if not cli:
        fail("no c11 viewer: neither C11_BUNDLED_CLI_PATH, c11h nor c11 is available")
    return cli


def show(url: str) -> None:
    cp = subprocess.run([c11_cli(), "show", url], capture_output=True, text=True, timeout=30)
    if cp.returncode != 0:
        fail(f"no c11 viewer: `c11 show` exited {cp.returncode}: {(cp.stderr or cp.stdout)[-300:]}")
    keep_live(c11_cli(), cp.stdout + cp.stderr)


def close_viewer(url: str) -> None:
    subprocess.run([c11_cli(), "show", "close", url], capture_output=True, text=True, timeout=30)


async def send_audio(c: Client, start: int, seconds: float) -> int:
    n = int(RATE * FRAME_SECONDS)
    silence = bytes(2 * n)
    index = start
    for _ in range(int(seconds / FRAME_SECONDS)):
        await c.audio(index, silence)
        index += n
        await asyncio.sleep(FRAME_SECONDS)
    return index


async def drive(ws: str, port: int, home: Path) -> tuple[Path, str]:
    url = ""
    async with Client(ws) as c:
        await c.send(type="start", realm="personal", agent="gregorovich", canon="private", input="file",
                     sample_rate=RATE)
        started = await c.expect("started", timeout=15)
        session = one_session(home, "personal")
        url = f"https://{tailnet_host()}:{port}/?session={started['session_id']}"
        show(url)
        try:
            # Warm-up: a few seconds of audio so the stub emits a line; the first render proves the panel connected.
            index = await send_audio(c, 0, 4)
            deadline = time.monotonic() + 30
            while not read_jsonl(session / "renders.jsonl"):
                if time.monotonic() > deadline:
                    fail("the panel rendered nothing within 30 s of opening")
                await asyncio.sleep(0.25)
            # Measured phase: everything emitted after the panel's first render must render within 5 s.
            index = await send_audio(c, index, 20)
            for _ in range(6):
                await c.send(type="say", text="check: say something")
                await asyncio.sleep(1)
                if read_jsonl(session / "cards.jsonl"):
                    break
            await asyncio.sleep(3)
            await c.send(type="stop")
            await c.expect("stopped", timeout=15)
        except BaseException:
            close_viewer(url)
            raise
    return session, url


def main() -> None:
    with temp_home() as home:
        env = check_env(home)
        url = ""
        with server(env, "--stub", *tailnet_hosts(), *tls_args()) as srv:
            port = int(srv["url"].rsplit(":", 1)[1].split("/")[0])
            ws = f"wss://{tailnet_host()}:{port}/ws"
            try:
                session, url = run(drive(ws, port, home))
            finally:
                if url:
                    close_viewer(url)

        renders = read_jsonl(session / "renders.jsonl")
        first = min(parse_local(r["rendered_at"], "rendered_at") for r in renders)
        by_id = {r["id"]: parse_local(r["rendered_at"], f"render {r['id']}") for r in renders}
        items = [("line", m) for m in read_jsonl(session / "transcript.jsonl")]
        items += [("card", m) for m in read_jsonl(session / "cards.jsonl")]
        measured = [(k, m) for k, m in items if parse_local(m["emitted_at"], f"{k} {m['id']}") > first]
        lines = sum(1 for k, _ in measured if k == "line")
        cards = sum(1 for k, _ in measured if k == "card")
        if lines < 5 or cards < 1:
            fail(f"after the panel connected: {lines} transcript lines and {cards} cards; need 5 and 1")
        worst = 0.0
        for kind, m in measured:
            if m["id"] not in by_id:
                fail(f"{kind} {m['id']} was never rendered")
            latency = (by_id[m["id"]] - parse_local(m["emitted_at"], m["id"])).total_seconds()
            worst = max(worst, latency)
            if latency > RENDER_MAX_S:
                fail(f"{kind} {m['id']} rendered {latency:.2f} s after emission")
    print(f"max latency {worst:.3f} s over {lines} lines and {cards} cards")
    passed(f"S4 panel over HTTPS rendered {lines + cards} items, max {worst:.2f} s")


if __name__ == "__main__":
    main()
