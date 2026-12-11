# Familiar

An agent's presence in the room. A microphone near you feeds a live transcript to a server; an agent reads the
transcript as it grows, stays silent by default, and now and then puts a short card on your phone: a comment, a
question you could ask, a fact, a person you just heard named, something to remember. Each session is kept whole,
and each day ends in a digest.

Familiar was built in three weeks of November and December 2026 by one person and a swarm of coding agents, for a
three-day conference, and was used there live. It is published as a working example of an agent-native product, not as
a packaged app: it was built for one operator, and its deploy scripts assume that operator's machines.

## What it does

- **Listens and stays quiet.** A fast model decides, moment by moment, whether anything in the room is worth a card;
  a stronger model writes the few that are. Most of the time the answer is nothing.
- **Knows the room.** People heard by name (including the names speech-to-text gets wrong) get a person card; the
  conference programme and the room itself decide which talk is on; each talk can get its own page, shared by QR.
- **The Mixer.** Dial the volume of cards up during a slow talk and down in a conversation.
- **Conversation and chat.** Hand the phone to someone and they talk with the agent; or type to it privately, apart
  from the room.
- **Notes on people and highlights.** Write a note about anyone, met or not, and the agent remembers it when they
  are near; one press keeps "what caught my eye".
- **Off the record and Strike.** Pause the record at any time, or strike the last minute everywhere it was kept.
- **Kept whole.** Every session is stored with its transcript, cards and ratings, and each day ends in a digest.

## What is here

| Path | What it is |
|---|---|
| `familiar/` | The server (Python 3.12, aiohttp): sessions, speech-to-text (MLX Whisper on Apple silicon), the listener and composer (Claude), cards, people, talks, the day's programme, digests, the `familiar` CLI |
| `hearth/` | A vendored subset of Hearth, a small runtime for model sittings over a fully known context: canon parsing, requests, prompt caching, spend |
| `ios/` | The iPhone app (Swift, XcodeGen): capture with the screen locked, local-first recording, cards, Off the record |
| `android/` | The Android app (Kotlin) and its shared protocol library |
| `g2/` | A plugin for Even Realities G2 glasses that shows cards in the lens |
| `cloudflare/pages/` | A Cloudflare Worker that serves token-gated talk pages |
| `PROTOCOL.md` | The seams every part meets at: the CLI, the WebSocket, the session folder, the rules the server enforces. The design record, wave by wave |
| `tests/` | Fast unit tests (no network, no model) |
| `e2e/` | End-to-end scenarios: the real server driven as the phone drives it, with a fake model and synthetic people |
| `checks/` | Statement checks that drive the real product, including on simulators and devices |
| `prototype/` | The clickable prototype the app was designed from |

All people, talks and handles in tests, checks and examples are invented, or public figures used as examples.

## Running it

```bash
uv sync
uv run pytest            # the unit suite
uv run familiar --help   # the CLI
```

A live server needs an Anthropic API key (`FAMILIAR_KEY_FILE`, a file holding `export ANTHROPIC_API_KEY=...`), a
canon (the agent's system prompt, in Hearth's format; see `checks/fixtures/canon.md` for a synthetic one) and, for
speech-to-text, an Apple silicon Mac. `PROTOCOL.md` lists every setting under "Process and configuration".

Scripts under `scripts/` (`deploy`, `gate-atlas`, `e2e-vela`, `device-drive`) target the original operator's machines
by name and are kept as examples of the workflow rather than as portable tools.

## How it was built

Wave by wave, by parallel agent seats working from a shared board, each change landing through a merge captain's
trains with a fast unit gate, and end-to-end scenarios running on a schedule. `AGENTS.md` describes how to work in the
repository; `PROTOCOL.md` records what each wave changed and why. Design notes under `docs/research/` were not published;
references to them in comments are kept as the record.

## License

MIT. See `LICENSE`.
