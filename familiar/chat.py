"""(w22 CH) A free chat with the agent: his typed words and its answers, apart from the room, the cards and any session.

The phone keeps the conversation and sends all of it on each turn (`POST /chat`); the server is stateless but for its
log. The agent's canon is the system prompt, verbatim (Hearth's covenant); a short frame goes at the head of the first
user turn, so the model knows where the words come from. No deadline: the call runs until the model answers (Hearth's
overload retries included), and the phone waits as long as it takes.

Each exchange (his newest turn and the answer) is appended to `$FAMILIAR_HOME/personal/chats/<id>.jsonl`: private, on
Atlas and in the nightly archive with the realm's other files. The log line has the id, the sizes and the spend, never
the words.

Switch: FAMILIAR_CHAT (serve.sh: on). Off or unset, `POST /chat` is 404.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any

from familiar.protocol import AGENTS, now_local
from familiar.store import realm_root

SWITCH = "FAMILIAR_CHAT"
MODEL = "claude-opus-5-5"                # FAMILIAR_CHAT_MODEL
EFFORT = "high"                          # FAMILIAR_CHAT_EFFORT
MAX_OUTPUT = 32_000
MAX_TURN_CHARS = 30_000                  # one message
MAX_TOTAL_CHARS = 200_000                # the whole conversation (about 50k tokens; under aiohttp's 1 MiB body)
MAX_TURNS = 400
ID = re.compile(r"^c[0-9a-f]{16}$")
ROLES = ("user", "assistant")
FOLDER = "chats"
ON = ("on", "1", "true", "yes")
KEPT_ANSWERS = 32                        # recent answers kept for a TRY AGAIN after a dropped link


class BadChat(ValueError):
    """A body refused, in words for the phone."""


def enabled() -> bool:
    return (os.environ.get(SWITCH) or "").strip().lower() in ON


def log(event: str, **fields: Any) -> None:
    print(json.dumps({"at": now_local(), "component": "chat", "event": event, **fields}), file=sys.stderr, flush=True)


def frame(agent_name: str, at: dt.datetime) -> str:
    """The head of the first user turn: where the words come from, and that this is not the room. The date only, never
    the time: the frame is rebuilt on every turn, and a changing minute would miss the cached prefix each time (a
    40-turn chat cost about $7.90 instead of $2.20; the Merge Captain's review of train 72)."""
    when = at.strftime("%a %b %-d, %Y")
    return (f"[Atin is writing to you, {agent_name}, from the Familiar app on his phone. This is a free conversation "
            f"between the two of you: not a card, not the room, no transcript. Answer as fully as the conversation "
            f"calls for, at whatever length; there is no time limit. Today is {when}.]")


def read(body: Any) -> tuple[str, str, list[dict[str, str]]]:
    """(id, agent, messages) from a `POST /chat` body, or BadChat. Messages alternate, start and end with `user`."""
    if not isinstance(body, dict):
        raise BadChat("the body is not a JSON object")
    cid = body.get("id")
    if not isinstance(cid, str) or not ID.fullmatch(cid):
        raise BadChat("id must be c and 16 hex digits")
    agent = body.get("agent", AGENTS[0])
    if agent not in AGENTS:
        raise BadChat(f"agent must be one of {', '.join(AGENTS)}")
    raw = body.get("messages")
    if not isinstance(raw, list) or not raw:
        raise BadChat("messages must be a non-empty list")
    if len(raw) > MAX_TURNS:
        raise BadChat(f"at most {MAX_TURNS} messages; start a new chat")
    messages: list[dict[str, str]] = []
    total = 0
    for i, m in enumerate(raw):
        if not isinstance(m, dict) or m.get("role") not in ROLES or not isinstance(m.get("text"), str):
            raise BadChat(f"message {i} needs a role (user or assistant) and a text")
        text = m["text"].strip()
        if not text:
            raise BadChat(f"message {i} is empty")
        if len(text) > MAX_TURN_CHARS:
            raise BadChat(f"message {i} is over {MAX_TURN_CHARS} characters")
        if m["role"] != ROLES[i % 2]:
            raise BadChat("messages must alternate, his first")
        total += len(text)
        messages.append({"role": m["role"], "text": text})
    if messages[-1]["role"] != "user":
        raise BadChat("the last message must be his")
    if total > MAX_TOTAL_CHARS:
        raise BadChat("the conversation is too long; start a new chat")
    return cid, agent, messages


def turns(messages: list[dict[str, str]], agent_name: str, at: dt.datetime) -> list[dict[str, Any]]:
    """The API's messages: the frame at the head of the first user turn, every text as it was written."""
    out = [{"role": m["role"], "content": m["text"]} for m in messages]
    out[0] = {"role": "user", "content": frame(agent_name, at) + "\n\n" + messages[0]["text"]}
    return out


class Chat:
    """The model, the canon and the log. Blocking: run `answer` off the event loop."""

    def __init__(self, home: Path | None = None, backend: Any = None) -> None:
        self.home = home
        self.backend = backend
        self.config: Any = None
        self._lock = threading.Lock()

    def _ready(self) -> None:
        with self._lock:
            if self.config is None:
                from familiar.canon import ListenerConfig
                from hearth import config as hconfig
                from hearth import stones

                effort = os.environ.get("FAMILIAR_CHAT_EFFORT") or EFFORT
                if effort not in hconfig.EFFORTS:
                    raise ValueError(f"FAMILIAR_CHAT_EFFORT must be one of {', '.join(hconfig.EFFORTS)}")
                model = stones.resolve(os.environ.get("FAMILIAR_CHAT_MODEL") or MODEL)
                self.config = ListenerConfig(model=model, effort=effort, max_output_tokens=MAX_OUTPUT)
            if self.backend is None:
                from familiar.listener import LiveBackend, load_key
                from hearth import client as hclient

                self.backend = LiveBackend(hclient.make_client(load_key()), self.config.model)

    def answer(self, cid: str, agent: str, messages: list[dict[str, str]],
               at: dt.datetime | None = None) -> dict[str, Any]:
        """The agent's answer to the conversation: `{text, model, usd}`, or `{error}` when the model gave none."""
        from familiar import canon as fcanon
        from familiar.listener import est_usd, hour_cache, priced_usage

        self._ready()
        at = at or dt.datetime.now().astimezone()
        canon = fcanon.load(fcanon.agent_canon_path(agent))
        name = "Phosphor" if agent == "phosphor" else "GregorOvich"
        request = hour_cache(fcanon.build(canon, turns(messages, name, at), self.config))
        began = time.monotonic()
        result = self.backend.call(request)
        seconds = round(time.monotonic() - began, 1)
        usage = result.usage or {}
        usd = est_usd(self.backend.model, usage, priced_usage(request, usage))
        text = (result.text or "").strip()
        if not result.ok or not text:
            why = result.reason or "no text"
            log("chat_failed", id=cid, agent=agent, turns=len(messages), seconds=seconds, reason=why)
            self._append(cid, {"at": now_local(), "role": "error", "reason": why, "model": self.backend.model,
                               "usage": usage, "usd": usd})
            return {"error": f"no answer: {why}"}
        self._append(cid, {"at": now_local(), "role": "user", "agent": agent, "text": messages[-1]["text"],
                           "turn": len(messages)})
        self._append(cid, {"at": now_local(), "role": "assistant", "agent": agent, "text": text,
                           "model": self.backend.model, "effort": self.config.effort, "usage": usage, "usd": usd,
                           "seconds": seconds, "stop": result.stop})
        log("chat_answered", id=cid, agent=agent, turns=len(messages), chars_in=len(messages[-1]["text"]),
            chars_out=len(text), seconds=seconds, usd=usd, stop=result.stop)
        return {"text": text, "model": self.backend.model, "usd": usd, "stop": result.stop}

    def _append(self, cid: str, row: dict[str, Any]) -> None:
        folder = realm_root("personal", self.home) / FOLDER
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with (folder / f"{cid}.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError as e:
            log("chat_not_kept", id=cid, error=type(e).__name__)


def add_routes(app: Any, chat: Chat | None = None) -> None:
    """`POST /chat` {id, agent, messages: [{role, text}]} -> {text, model, usd} (PROTOCOL.md, "Free chat")."""
    from aiohttp import web

    keeper = chat or Chat()
    # One model call per turn: a TRY AGAIN after a link dropped mid-answer joins the call under way, or takes its
    # answer once done, never a second paid call. Keyed by conversation, turn count and the whole conversation's hash.
    running: dict[tuple[str, int, str], asyncio.Task] = {}
    done: dict[tuple[str, int, str], dict[str, Any]] = {}

    def turn_key(cid: str, agent: str, messages: list[dict[str, str]]) -> tuple[str, int, str]:
        digest = hashlib.sha256(json.dumps([agent, messages], ensure_ascii=False).encode()).hexdigest()
        return cid, len(messages), digest

    async def once(key: tuple[str, int, str], cid: str, agent: str, messages: list[dict[str, str]]) -> dict[str, Any]:
        if key in done:
            log("chat_reanswered", id=cid, turns=len(messages))
            return done[key]
        task = running.get(key)
        if task is None:
            task = asyncio.ensure_future(asyncio.to_thread(keeper.answer, cid, agent, messages))
            running[key] = task

            def settled(t: asyncio.Task) -> None:
                running.pop(key, None)
                if not t.cancelled() and t.exception() is None and "error" not in t.result():
                    done[key] = t.result()
                    while len(done) > KEPT_ANSWERS:
                        done.pop(next(iter(done)))
            task.add_done_callback(settled)
        else:
            log("chat_joined", id=cid, turns=len(messages))
        return await asyncio.shield(task)          # a dropped link leaves the call running for the retry

    def answer(body: dict[str, Any], status: int = 200) -> web.Response:
        return web.json_response(body, status=status, headers={"Cache-Control": "no-store"},
                                 dumps=lambda o: json.dumps(o, ensure_ascii=False))

    async def route(request: web.Request) -> web.Response:
        if not enabled():
            raise web.HTTPNotFound()
        try:
            said = request.content_type
        except Exception:                                 # noqa: BLE001 - a type that does not read is not JSON
            said = ""
        if said != "application/json":
            return answer({"error": "POST /chat takes Content-Type: application/json"}, 415)
        try:
            body = json.loads(await request.read())
            cid, agent, messages = read(body)
        except (ValueError, RecursionError) as e:
            return answer({"error": str(e) if isinstance(e, BadChat) else "the body is not JSON"}, 400)
        try:
            out = await once(turn_key(cid, agent, messages), cid, agent, messages)
        except Exception as e:                            # noqa: BLE001 - no key, no canon: say so, keep serving
            log("chat_failed", id=cid, reason=type(e).__name__)
            return answer({"error": f"no answer: {type(e).__name__}: {e}"}, 502)
        return answer(out, 502 if "error" in out else 200)

    app.router.add_post("/chat", route)
