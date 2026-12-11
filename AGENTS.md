# AGENTS.md: Familiar

An agent's presence in the room: a microphone near the operator, a running transcript on a server, an agent that
listens and now and then puts a card on the phone. Read `README.md` for the layout and `PROTOCOL.md` before changing
anything that crosses a seam.

## Working in the repository

- `PROTOCOL.md` is the seam every part meets at: the `familiar` CLI, the WebSocket, the session folder, the rules the
  server enforces. A change to a name there is a design decision; change the protocol, the server, the apps and the
  checks together.
- Python 3.12 with uv. Clean Python with type hints where they help; SQLite where a store is needed.
- `hearth/` is a vendored library (canons, model requests, caching, spend). Use it as a library; never add to a canon's
  system prompt from Familiar. The listening frame goes in the user turn.
- Fast unit tests go in `tests/`: nothing there may touch the network, a model, a real canon or private fixtures.
  `uv run pytest` runs them on four workers.
- `e2e/` drives the real server the way the phone does, with a fake model and synthetic people. A new behaviour gets a
  scenario (`e2e/README.md`).
- `checks/` holds one script per product statement, some of which need simulators, devices or a real model. Never
  edit a check to make it pass.
- People, talks and handles in tests, checks and examples are invented. Keep it that way: never commit a real
  person's data, a voiceprint, a session recording or a canon that is not synthetic.

## Running a server

- `uv run familiar serve` starts the server; `PROTOCOL.md` ("Process and configuration") lists every setting.
- The server answers loopback and the peers `FAMILIAR_ALLOW_PEERS` names; any other peer is refused. Never put a
  reverse proxy in front of it on the same host: a proxied request arrives from 127.0.0.1 and passes the guard.
- Never deploy or restart while a session is open (`familiar sessions` lists them). A session the server closed itself
  is still open until its phone returns or `familiar stop <id>` ends it.
- Check a port before binding and stop every server you start.
