# End-to-end scenarios

Each scenario starts the real server (`familiar serve`, port 0, its own `FAMILIAR_HOME`) and drives it as the phone
does: the WebSocket and the HTTP routes of `PROTOCOL.md`. The model is a local fake that answers in milliseconds and
keeps every request; speech arrives as scripted transcript lines (`--stt script:`). No network, no key, no Mac, no
private material: the canon and every person are synthetic.

## Run it

    scripts/e2e-vela                  # the working tree, uncommitted files included
    scripts/e2e-vela main             # a commit, branch or tag
    scripts/e2e-vela -k people        # only the scenarios pytest's -k selects (a file's name, or words of a title)
    scripts/e2e-vela --status         # the scheduled job on Vela: main green or red, the last runs and their times

The suite runs on Vela in a fresh cubesat (never on Hyperion: it starts dozens of servers at once) and prints one
screen, each scenario with its time. Exit 0 all passed, 1 a failure, 3 Vela is full, 4 the run itself broke. A failure
is run once more: `FLAKY` passed the second time, `FAIL` failed twice. The full pytest output and each failure's
server log are on Vela at the path the last line prints.

It is not a merge gate. Vela runs it every 15 minutes when `origin/main` has moved, and notifies FAMILIAR_E2E_TO
(through FAMILIAR_E2E_NOTIFY) once when main turns red and once when it is green again.

## Add a scenario

Put it in `e2e/test_<area>.py` (your own file; nothing else to register). A scenario is an `async def test_...(room)`,
and its name is its title on the result screen: `test_a_typed_line_is_answered` reads `a typed line is answered`.

```python
import pytest
from harness import Room, reply, turns


@pytest.mark.room(stt=turns((0.5, 2.0, "I keep meaning to ask about the orchard.")),
                  replies={"the orchard": reply("answer", "It was planted in 1911.")})
async def test_a_question_about_the_orchard_is_answered(room: Room):
    async with room.phone() as phone:
        await phone.start()                         # a casual, personal session, as the app opens one
        await phone.hear(3.0)                       # 3 s of audio: the scripted line falls due at 2.0 s
        await phone.heard("I keep meaning to ask about the orchard.")
        done, cards = await phone.say("when was the orchard planted?")
        await phone.stop()
    assert [c["text"] for c in cards] == ["It was planted in 1911."]
    assert room.rows("transcript")[0]["text"] == "I keep meaning to ask about the orchard."
    assert "the orchard" in room.model.said_to_it()
```

`@pytest.mark.room(...)` takes the arguments of `harness.Room`:

| Argument | What it sets |
|---|---|
| `stt` | `turns((start, end, text), ...)`, the lines the room hears, on session time; or `"off"` (the default), `"fake"` |
| `replies` | `{words in the newest user turn: reply(kind, text)}`; anything else is answered `NOTHING` |
| `people`, `photos` | the people file's entries, and `{path: bytes}` for their photos |
| `dossiers` | `{slug: markdown}` |
| `listener` | `"live"` (the default: the real listener, asking the fake model), `"fake"`, `"off"` |
| `proposal_ttl`, `grace` | seconds; `grace` shortens the 30 minutes a session waits for its producer |
| `typed_proposal_ttl` | *(w16)* seconds a proposal that answers a typed line waits (the server's 120 when unset) |
| `env` | any other setting, by name (`FAMILIAR_...`) |

`room.model.replies`, `.delays` and `.statuses` can also be set inside the scenario, before the line that asks.

What a scenario looks at:

- the phone: `phone.wait(type, **fields)`, `phone.all(type, since=mark)`, `phone.never(type, seconds)`,
  `phone.say`, `phone.react`, `phone.send(type=..., ...)` for anything else; `mark = phone.mark()` before an action
  limits a wait to what came after it; `room.phone(raw=True)` for `next`, `expect` and `refused`
- the session folder: `room.rows("cards")` (`transcript`, `events`, `requests`, `proposals`, `unshown`),
  `room.meta()`, `room.session() / "audio.pcm"` (after `phone.hear(2.0)` it equals `pcm(0, 2 * RATE)`, byte for byte)
- the model: `room.model.requests`, `.asked(words)`, `.said_to_it()`
- the server: `await room.get("/people/ada/photo")`, `room.log()`, `room.on_disk(words)`, `room.familiar("marks")`,
  `room.kill()`, `room.terminate()`, `room.serve()`

## Rules

1. One scenario proves one thing a person at the conference would notice if it broke. Unit-level detail belongs in
   `tests/`.
2. Fast: a few seconds. Audio is sent faster than real time and scripted lines fall due by stored audio, so nothing
   waits on the clock unless the rule under test is itself a wall-clock rule. Never `sleep` to wait for something:
   `phone.wait` returns the moment it arrives.
3. Independent: a scenario shares nothing with another and passes in any order. The suite runs on 24 workers.
4. Deterministic: assert what must happen, with `phone.wait`; assert what must not with `phone.never` or with the
   files after `stop`. A scenario that fails one run in fifty is a broken scenario.
5. Synthetic only: no real canon, session, dossier or key; people are invented (the names the repo's own tests use
   are fine).
6. Never edit `checks/` to make a scenario pass, and never skip or weaken a failing scenario: a failure that is the
   product's is a finding for the maintainers.
