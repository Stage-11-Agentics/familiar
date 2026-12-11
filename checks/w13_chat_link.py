"""W13 Chat Link: a question typed on a card's page gets one answer, or a notice he can ask again from, whatever the
link does (the merge review of 05deec8, item 1: Astra's repair check 1, Fable's repairs 2 to 4).

One personal session on `serve --stt script:<ref> --listener fake` with FAMILIAR_FAKE_ANSWER=1 (every line the
listener is asked is answered at once by an `answer` card carrying its `ref`), reached through the check's relay
(`ChatRelay`, a WebSocket relay on 127.0.0.1 that passes every frame both ways, but: the first `say` of DROP passes and
the server's answer to it is swallowed and the link cut, both sides; the first `say` of REFUSE never reaches the server
and the relay answers it with an `error` carrying its ref; and while the UI test has it down (`relay_down` until
`relay_up`) every link is cut and every new one refused). The UI test (`checks/ios/W13ChatLink.swift`):

1. CHAT on the listening page, DROP sent: the link drops between SEND and the answer. On the next link either the
   server sends the answer again (a card the app has not drawn is held for it, W14) or the app sends the same `say`
   again (its ref) and the server, never asking it again, answers with that card; it lands in the conversation, once.
2. REFUSE sent: the conversation shows the relay's refusal as a notice with ASK AGAIN; ASK AGAIN asks it again with a
   new ref, which is answered, once.
3. The relay down; OFFLINE sent on the same page: its place reads waiting for the link (never thinking, never sent, no
   answer). The app is killed and relaunched (no AUTOSTART, no RESET) and, *(w12)* the session shown left open,
   RESUME: the question is there, waiting, and the feed's line says so; the relay up: it goes with its ref and is
   answered, once.
4. END; a clean launch; the relay down; START and NEVER on a page of its own (a session the server has never named);
   the app is killed and relaunched, then RESUME: his card and NEVER are there, waiting; the relay up: the session
   starts on the server, NEVER goes with its ref and is answered, once.

The server's files say the same: one `say` event per ref (DROP's sent once or twice, asked once; REFUSE's first ref
never reached it), each answered by one card with its ref; OFFLINE's and NEVER's `say` reached the relay only after the
relaunch and the relay up; two sessions, both stopped.

Run: `checks/on_atlas.sh w13_chat_link.py`. Budget: about 120 s plus the build.
"""
import asyncio
import contextlib
import json
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ios import IosRun, UiResult, app_env, events, local, session_meta
from lib import check_env, fail, passed, read_jsonl, server, write_wav

CHECK = "w13_chat_link.py"
TURNS = [(1.0, 3.0, "Welcome back to the tide session."), (3.5, 6.0, "The tables were wrong all summer.")]
DROP = "Where is the tide table from"
REFUSE = "Who wrote the tables"
OFFLINE = "When were they wrong"
NEVER = "What was the first card about"
REFUSAL = "the check's relay refused this line"
WAITING = "waiting for the link"


def answer_of(text: str) -> str:
    """The fake listener's answer to a typed line (FAMILIAR_FAKE_ANSWER=1)."""
    return "fake answer: " + " ".join(text.split()[:8])


def settles(msg: dict) -> list[str]:
    """The refs a card or proposal settles (`ref`, and `refs` when several)."""
    refs = list(msg.get("refs") or [])
    if msg.get("ref") and msg["ref"] not in refs:
        refs.append(msg["ref"])
    return refs


class ChatRelay:
    """The relay the module docstring describes. `says` holds (unix time, link, ref, text) for every `say` the app
    sent; `delivered` (time, link, message) every card or proposal handed to the app; `swallowed` and `refused` what
    it kept back; `downs` the (from, to) unix times it was down; `turned_away` the links it refused."""

    def __init__(self, upstream: str):
        self.upstream = upstream
        self.says: list[tuple[float, int, str, str]] = []
        self.delivered: list[tuple[float, int, dict]] = []
        self.swallowed: list[tuple[float, int, dict]] = []
        self.refused: list[tuple[float, int, str]] = []
        self.downs: list[list[float]] = []
        self.turned_away = 0
        self.links = 0
        self.port = 0
        self._drop_ref: str | None = None
        self._down = False
        self._open: dict[int, tuple] = {}
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._runner = None

    @property
    def ws(self) -> str:
        return f"ws://127.0.0.1:{self.port}/ws"

    def __enter__(self) -> "ChatRelay":
        self._thread.start()
        asyncio.run_coroutine_threadsafe(self._start(), self._loop).result(15)
        return self

    def __exit__(self, *exc) -> None:
        with contextlib.suppress(Exception):
            asyncio.run_coroutine_threadsafe(self._runner.cleanup(), self._loop).result(15)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5)

    def set_down(self, down: bool) -> None:
        asyncio.run_coroutine_threadsafe(self._set_down(down), self._loop).result(10)

    async def _set_down(self, down: bool) -> None:
        if down == self._down:
            return
        self._down = down
        if down:
            self.downs.append([time.time(), 0.0])
            for client, up in list(self._open.values()):
                await self._cut(client, up)
        else:
            self.downs[-1][1] = time.time()

    async def _start(self) -> None:
        from aiohttp import web

        app = web.Application()
        app.router.add_get("/ws", self._relay)
        self._runner = web.AppRunner(app, shutdown_timeout=3.0)
        await self._runner.setup()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        await web.SockSite(self._runner, sock).start()

    @staticmethod
    async def _cut(client, up) -> None:
        with contextlib.suppress(Exception):
            await client.close()
        with contextlib.suppress(Exception):
            await up.close()

    async def _relay(self, request):
        import aiohttp
        from aiohttp import web

        if self._down:
            self.turned_away += 1
            return web.Response(status=503, text="the check's link is down")
        client = web.WebSocketResponse(max_msg_size=8 * 1024 * 1024)
        await client.prepare(request)
        self.links += 1
        link = self.links
        async with aiohttp.ClientSession() as http:
            try:
                up = await http.ws_connect(self.upstream, max_msg_size=8 * 1024 * 1024)
            except aiohttp.ClientError:
                await client.close()
                return client
            self._open[link] = (client, up)

            async def to_server() -> None:
                async for m in client:
                    if m.type == aiohttp.WSMsgType.TEXT:
                        msg = json.loads(m.data)
                        if msg.get("type") == "say":
                            ref, text = str(msg.get("ref") or ""), str(msg.get("text") or "")
                            self.says.append((time.time(), link, ref, text))
                            if text == REFUSE and not self.refused:
                                self.refused.append((time.time(), link, ref))
                                await client.send_str(json.dumps({"type": "error", "code": "bad_message",
                                                                  "message": REFUSAL, "ref": ref}))
                                continue
                            if text == DROP and self._drop_ref is None and not self.swallowed:
                                self._drop_ref = ref
                        await up.send_str(m.data)
                    elif m.type == aiohttp.WSMsgType.BINARY:
                        await up.send_bytes(m.data)
                await up.close()

            async def to_app() -> None:
                async for m in up:
                    if m.type == aiohttp.WSMsgType.TEXT:
                        msg = json.loads(m.data)
                        if msg.get("type") in ("card", "proposal"):
                            if self._drop_ref is not None and self._drop_ref in settles(msg):
                                self.swallowed.append((time.time(), link, msg))
                                self._drop_ref = None
                                await self._cut(client, up)
                                break
                            self.delivered.append((time.time(), link, msg))
                        await client.send_str(m.data)
                    elif m.type == aiohttp.WSMsgType.BINARY:
                        await client.send_bytes(m.data)
                await client.close()

            await asyncio.gather(to_server(), to_app(), return_exceptions=True)
            self._open.pop(link, None)
        return client

    def refs(self, text: str) -> list[str]:
        """The refs the app sent `text` with, each once, in order."""
        out: list[str] = []
        for _, _, ref, said in self.says:
            if said == text and ref not in out:
                out.append(ref)
        return out

    def sent(self, ref: str) -> list[tuple[float, int]]:
        """When and on which link the app sent `ref`."""
        return [(t, link) for t, link, r, _ in self.says if r == ref]

    def answers(self, ref: str) -> list[dict]:
        """The cards and proposals settling `ref` that the relay handed the app."""
        return [m for _, _, m in self.delivered if ref in settles(m)]


def sessions(home: Path) -> list[Path]:
    found = [p.parent for p in home.glob("*/sessions/*/*/session.json")]
    return sorted(found, key=lambda d: session_meta(d).get("started_at") or "")


def judge(ui: UiResult, relay: ChatRelay, dirs: list[Path]) -> str:
    p: list[str] = []

    def want(cond: bool, what: str) -> None:
        if not cond:
            p.append(what)

    if len(dirs) != 2:
        fail(f"the server holds {len(dirs)} sessions; want two (the named one, then the one named after the relaunch)")
    s1, s2 = dirs

    def asked(d: Path, ref: str) -> list[dict]:
        return [e for e in events(d, "say") if e.get("ref") == ref]

    def answered(d: Path, ref: str) -> list[dict]:
        return [c for c in read_jsonl(d / "cards.jsonl") if ref in settles(c)]

    def you(msgs: list, text: str) -> int:
        return sum(1 for v, words in msgs if v == "you" and words == text)

    def answers(msgs: list, text: str) -> int:
        return sum(1 for v, words in msgs if v == "listener" and words == answer_of(text))

    # 1. The link dropped between SEND and the answer.
    drop_refs = relay.refs(DROP)
    if len(drop_refs) != 1:
        fail(f"the app sent {DROP!r} with refs {drop_refs}; want one ref, sent again with the same ref")
    d = drop_refs[0]
    links = [link for _, link in relay.sent(d)]
    want(len(relay.swallowed) == 1 and d in settles(relay.swallowed[0][2]),
         f"the relay swallowed {[m for _, _, m in relay.swallowed]}; want the answer to {d}")
    # (w13, after W14 held cards) The answer swallowed reaches the app on a later link either way: the server sends a
    # card the app has not drawn again on resume, or the app sends the line again with its ref first and the server
    # answers that with the same card. Which comes first is a race; both end in one answer, asked once.
    cut = relay.swallowed[0][1] if relay.swallowed else None
    later = [link for _, link, m in relay.delivered if d in settles(m) and cut is not None and link > cut]
    resent = len(links) >= 2
    want(bool(links) and links[0] == cut and len(set(links)) == len(links) and (resent or bool(later)),
         f"{DROP!r} went on links {links} and its answer reached the app on links {later}: want it once on the link "
         "that was cut, then its answer on a later link (held for the app, or for the line sent again)")
    want(len(asked(s1, d)) == 1, f"the server asked {DROP!r} {len(asked(s1, d))} times; want once")
    want(len(answered(s1, d)) == 1, f"the server answered {DROP!r} {len(answered(s1, d))} times; want once")
    drop = ui.need("drop", "the answer after the link dropped")
    want(drop["answered"] and you(drop["messages"], DROP) == 1 and answers(drop["messages"], DROP) == 1
         and len(drop["messages"]) == 2 and drop["status"] == "",
         f"after the link dropped the page showed {drop['messages']} (status {drop['status']!r}); want the question "
         "and its one answer")

    # 2. A refused question, then ASK AGAIN.
    refuse_refs = relay.refs(REFUSE)
    want(len(relay.refused) == 1 and len(refuse_refs) == 2 and relay.refused[0][2] == refuse_refs[0],
         f"{REFUSE!r} went with refs {refuse_refs} (refused {relay.refused}); want one refused, then ASK AGAIN's "
         "new ref")
    refused = ui.need("refused", "the refused question")
    want(refused["notice"] and refused["again"] and refused["messages"][-1:] == [["notice", REFUSAL]]
         and refused["status"] == "",
         f"after the refusal the page showed {refused['messages']}, ASK AGAIN {refused['again']}, status "
         f"{refused['status']!r}; want the notice {REFUSAL!r} last, with ASK AGAIN")
    if len(refuse_refs) == 2:
        first, second = refuse_refs
        want(not asked(s1, first), f"the refused ref {first} reached the server")
        want(len(asked(s1, second)) == 1 and len(answered(s1, second)) == 1,
             f"ASK AGAIN's ref {second} was asked {len(asked(s1, second))} and answered "
             f"{len(answered(s1, second))} times; want once each")
    again = ui.need("asked_again", "ASK AGAIN's answer")
    want(again["answered"] and you(again["messages"], REFUSE) == 2 and answers(again["messages"], REFUSE) == 1
         and len(again["messages"]) == 6,
         f"after ASK AGAIN the page showed {again['messages']}; want the question twice, the notice between, one "
         "answer")

    # 3. Offline, a relaunch, the link back.
    downs = relay.downs
    if len(downs) != 2 or not all(b for _, b in downs):
        fail(f"the relay was down {downs}; want twice, each ended by `relay_up`")
    off_refs = relay.refs(OFFLINE)
    want(len(off_refs) == 1, f"the app sent {OFFLINE!r} with refs {off_refs}; want one")
    sent = ui.need("offline_sent", "the question sent offline")
    want(WAITING in sent["status"].lower() and sent["messages"][-1:] == [["you", OFFLINE]],
         f"offline, the page showed {sent['messages'][-1:]} under {sent['status']!r}; want the question, "
         f"{WAITING!r}")
    relaunched = ui.need("relaunched", "the relaunch")
    want(WAITING in relaunched["thread"].lower(),
         f"after the relaunch the feed's line read {relaunched['thread']!r}; want {WAITING!r} (never sent, thinking "
         "or a reply)")
    restored = ui.need("offline_restored", "the page after the relaunch")
    want(restored["messages"] == sent["messages"] and WAITING in restored["status"].lower(),
         f"after the relaunch the page showed {restored['messages']} under {restored['status']!r}; want "
         f"{sent['messages']} still waiting")
    if off_refs:
        o = off_refs[0]
        up_at = downs[0][1]
        want(bool(relay.sent(o)) and all(t >= up_at for t, _ in relay.sent(o)),
             f"{OFFLINE!r} reached the relay at {[local(t)[11:23] for t, _ in relay.sent(o)]}; want only after the "
             f"relay came back at {local(up_at)[11:23]} (sent by the relaunched app)")
        want(len(asked(s1, o)) == 1 and len(answered(s1, o)) == 1,
             f"{OFFLINE!r} was asked {len(asked(s1, o))} and answered {len(answered(s1, o))} times; want once each")
    back = ui.need("offline_answered", "the answer once the link was back")
    want(back["answered"] and answers(back["messages"], OFFLINE) == 1 and len(back["messages"]) == 8
         and back["status"] == "",
         f"once the link was back the page showed {back['messages']} (status {back['status']!r}); want one answer")

    # 4. A session never named.
    never_refs = relay.refs(NEVER)
    want(len(never_refs) == 1, f"the app sent {NEVER!r} with refs {never_refs}; want one")
    nsent = ui.need("never_sent", "the question in a session never named")
    want(nsent["page"] == "y1" and nsent["messages"] == [["you", NEVER]] and WAITING in nsent["status"].lower(),
         f"in a session never named the page {nsent['page']!r} showed {nsent['messages']} under {nsent['status']!r}")
    nrel = ui.need("never_relaunched", "the relaunch of a session never named")
    want(WAITING in nrel["thread"].lower(), f"after the relaunch the feed's line read {nrel['thread']!r}")
    nres = ui.need("never_restored", "his card after the relaunch")
    want(nres["page"] == "y1" and nres["messages"] == [["you", NEVER]] and WAITING in nres["status"].lower(),
         f"after the relaunch the page {nres['page']!r} showed {nres['messages']} under {nres['status']!r}: his chat "
         "was lost")
    if never_refs:
        n = never_refs[0]
        want(all(t >= downs[1][1] for t, _ in relay.sent(n)),
             f"{NEVER!r} reached the relay before the relay came back")
        want(len(asked(s2, n)) == 1 and len(answered(s2, n)) == 1,
             f"in the second session {NEVER!r} was asked {len(asked(s2, n))} and answered {len(answered(s2, n))} "
             "times; want once each")
    nans = ui.need("never_answered", "the answer once the session was named")
    want(nans["answered"] and nans["messages"] == [["you", NEVER], ["listener", answer_of(NEVER)]],
         f"once the session was named the page showed {nans['messages']}")
    for d_ in dirs:
        want(session_meta(d_).get("stopped_at") is not None, f"session {d_.name} did not stop")
    if p:
        fail(f"{len(p)} problem(s): " + " | ".join(p[:8]) + (f" | and {len(p) - 8} more" if len(p) > 8 else ""))
    how = "sent again on a new link" if resent else f"its answer held and sent again on link {later[0]}"
    return (f"{DROP!r} went on links {links} (its answer swallowed with the first; {how}) and was asked and answered "
            "once; "
            f"{REFUSE!r} refused, a notice with ASK AGAIN, asked again and answered once; {OFFLINE!r} waited for the "
            "link through a kill and a relaunch and was answered once; a session never named kept his card and "
            f"{NEVER!r} through a kill and was answered once it was named")


def main() -> None:
    with IosRun(CHECK) as run:
        clip = write_wav(run.dir / "w13-chat-clip.wav", 240)
        ref = run.dir / "w13-chat-ref.json"
        ref.write_text(json.dumps({"turns": [{"start": a, "end": b, "text": t} for a, b, t in TURNS]}))
        home = run.home("personal")
        env = check_env(home, extra={"FAMILIAR_FAKE_ANSWER": "1"})
        with server(env, "--stt", f"script:{ref}", "--listener", "fake", "--host", "127.0.0.1") as srv, \
                ChatRelay(srv["ws"]) as relay:
            def during(ui) -> None:
                done = 0
                while ui.running():
                    rows = [k for k, _ in list(ui.checks) if k in ("relay_down", "relay_up")]
                    for key in rows[done:]:
                        relay.set_down(key == "relay_down")
                        done += 1
                    time.sleep(0.05)

            ui = run.ui_test("W13ChatLink", "testOneAnswerOrANoticeWhateverTheLinkDoes",
                             app_env(relay.ws, clip, FAMILIAR_MODE="talk", CHECK_DROP=DROP, CHECK_REFUSE=REFUSE,
                                     CHECK_OFFLINE=OFFLINE, CHECK_NEVER=NEVER), timeout=300, during=during)
        for t, link, r, text in relay.says:
            print(f"  app {local(t)[11:23]} link {link} say {r} {text!r}")
        for t, link, m in relay.swallowed:
            print(f"  relay {local(t)[11:23]} link {link} swallowed {m.get('type')} {m.get('id')} ref {m.get('ref')}")
        print(f"  relay: {relay.links} links, {relay.turned_away} turned away while down, down {relay.downs}")
        if not ui.ok:
            fail(f"the UI test: {ui.why()}")
        verdict = judge(ui, relay, sessions(home))
        print(run.summary())
    passed(f"W13 chat link: {verdict}")


if __name__ == "__main__":
    main()
