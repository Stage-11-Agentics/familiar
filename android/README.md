# Familiar for Android (W17 Pixel)

A second client of the same server: the phone that hears the room and shows the cards, on a Pixel 9 Pro
(GrapheneOS). It speaks `PROTOCOL.md` exactly as the iPhone app does: `start` with `start_id` and `accepts_end`, PCM
s16le mono 16 kHz frames behind an 8-byte big-endian sample index, `ack`, `need`, `resume`, End, the server's `end`.

- `protocol/`: pure Kotlin (JVM), no Android: `LocalSession` (the recording on disk, fsync before send, recovered
  after a kill), `SessionEngine` (the link, modelled on `ios/Familiar/SessionEngine.swift`), `Frame`.
- `app/`: a foreground service of type microphone (records with the screen locked; says NOT HEARING when Android
  takes the microphone away and reopens it), and the screen (Start, End, Off the record, the feed of cards). *(w17)*
  Start goes at once, with no check of `GET /healthz` first: another phone's open session is the server's
  `phone_busy`, below.
- The feed (`protocol/Feed.kt`, kept per session in `feed.jsonl` and replayed after a relaunch): every card kind,
  person cards with photo, links and `heard_as`, Markdown links shown as their names and tappable, `replaces` in
  place; his typed lines (CHAT, `say` with a ref); proposals with SAY IT and NO, voiced on `speak` through the phone's
  speech engine (`Speaker.kt`), `spoken` when done, STOP while it speaks (`react` stop); the six ratings after LIKE or
  DON'T LIKE; MORE on the agent's own cards.
- What the server must not miss is kept on disk (`kept.json`) and sent again on every link until settled: typed lines
  and ratings by `ref`, off-the-record taps until the server's gate agrees. Off the record no audio is taken; a
  viewer's `ai_out` is followed. *(w17)* As on the iPhone, every chunk's wall time is kept with the recording
  (`clock` in `session.json`: the time the input handed it over, less its length), and a pause made elsewhere leaves
  the file by that clock, from its own start, widened 0.25 s at each end, never below what the server holds: a live
  `ai_out` from its `at` (even one the phone already followed), and every span of `paused_spans` on `resumed` or
  `started`, ended or still open (an open one is followed), cut at the link's first `status`, before any audio goes.
  The server's times are moved onto the phone's clock by the offset each link bounds (the `started` or `reconnect`
  event's `at` against the hello and its arrival; logged as `clock:`): a Pixel 9 Pro ran 0.67 s ahead of Atlas on
  Dec 3, more than the margin, as Android sets its clock only when it is off by over about 2 s (that is the allowance
  while no link has bounded it). A cut at the end of the file is a truncate; one in the middle is rewritten aside and
  renamed over the old (`audio.pcm.next`, `removing` with its length in `session.json`): a failed write leaves the old
  file whole and the cut pending, nothing past it goes up until the engine has done it, and an open after a kill tells
  by the length which file it has. `kept.json` counts the removals its barriers moved with, so they move once. Audio
  an older app kept with no clock is dated by bounds, and all that could fall in a pause leaves.
- *(w17)* Every `start` and `resume` carries `phone` `{id, name: "Pixel"}`; a `start` refused `phone_busy` keeps its
  recording: it ends where it stands, goes up as an ended upload (`ended: true`, never refused), and the Start screen
  shows the server's words.
- `protocol/Sessions.kt` holds the app's sessions, as `ios/Familiar/AppModel.swift` does: one recording on screen,
  ended ones finishing unseen on engines of their own (Start never waits for them), and a launch that never turns the
  microphone on (SESSION LEFT OPEN, RESUME or END). End silences speech at once; `rendered` goes when a card is whole
  on screen with the app in front; a rating is one `react`, then locked; MORE and Say it go again on a new link until
  answered; a proposal past its `expires_at` takes no answer. Tested on the JVM with a scripted server
  (`SessionsTest`); `app/` is the Android side (service, microphone with capture times, speech, screen).
- *(w17)* Opus on the link (W16's format, `protocol/OpusFrame.kt`): every `start` and `resume` asks for `codec` `opus`;
  a link the server answers `opus` sends each frame as Opus (up to 1 s, a fresh encoder each, so a resend from `need`
  starts anywhere), any other link PCM. The file stays PCM. The phone's encoder is MediaCodec's (`MediaCodecOpus.kt`,
  24 kbit/s, each frame's cost in `adb logcat -s FamiliarOpus`); the JVM tests' is Concentus. Frames are encoded on a
  thread of their own, one at a time, so a backlog never holds the engine: taps, server messages and the input's audio
  go between frames, and a frame whose link, start or file changed while it encoded is made again. A frame that will
  not encode, or one the server cannot read (`error` with `audio`), ends Opus for that session: PCM from the next
  link. A frame that runs out of time (2 s) is made again on the same link (three within a minute end Opus), and an
  encoder that never answers is let go after 6 s, so End never waits on it (a link that asked for Opus before then
  and is answered `opus` is dropped: PCM from the next).
  The screen says `ATLAS LIVE · OPUS`. `FAMILIAR_E2E_SERVER_REF=origin/w16/cellular FAMILIAR_E2E_CODEC=opus
  tools/e2e-remote` proves it against W16's server: every sample acked, about 4% of PCM's bytes.
- *(w15)* The room's two rules, an agent's badge shows while it listens and agents leave a session when a speaker
  asks (`protocol/Rules.kt`, W15's contract; the iPhone's `Rules.swift` is the model):
  the day's first Start asks for the badges (`badge`), then once about notifications; a server's `no_ais_ask` puts one
  ask card in the feed (haptic, a notification whose LEAVE works from the lock screen, `AskAlerts.kt`); its arrival
  closes the Schedule (unlike the iPhone, which leaves an open page alone), and a tap on its notification closes the
  Schedule and brings the card into view, once per tap; LEAVE is
  `ai_out` with reason `no_ais`, STAY is `no_ais_stay` ahead of the unsent audio; off for no AIs the band says so with
  BACK ON THE RECORD, which asks first while the talk is on. The Pixel has no speech recognizer (GrapheneOS ships
  none), so the phone's own hearing of a request is not built: asks come from the server whenever the link is up.
  `RulesTest` on the JVM; `FAMILIAR_E2E_NO_AIS=1 tools/e2e-remote` against a server with W15 Rules; debug builds take
  `--ez reset_rules true` to ask the day's badges again.
- The Pixel deletes a recording's audio (`audio.pcm`; its `session.json` and feed stay) once the server has acked every
  sample of it and said `stopped` for it; never on `unknown_session` or a refusal (the iPhone deletes only on reset).
- Off the record: each buffer carries a time its first sample was not heard before (`CaptureClock`: the earlier of
  frames counted from when its input was asked to start, which assumes the hardware held at most 0.2 s from before
  and runs at most a thousandth fast, and Android's timestamp less 50 ms for its own lag, which checks both; no
  buffer an input hands over before its first timestamp is kept; never the time a buffer was handed over),
  and the engine keeps nothing heard before Back On or before its own Start. The microphone's loop is
  `protocol/Capture.kt`, tested with scripted inputs (`CaptureTest`, `CaptureClockTest`). Back On opens the input
  afresh, and each buffer is bound to the input opened for its recording, so one handed over late never reaches
  another recording or the same one after Back On.
- **The gap (a trade-off taken for privacy, Dec 3).** After each Back On, Start and RESUME the phone keeps nothing for
  about 0.2 s plus the input's start: the old input is refused before the new one gives sound, and the new one's
  first buffer is dated 0.2 s before its opening (the hardware-history allowance), so the engine trims it as heard
  before the tap. On the Pixel the first frame came 12 to 79 ms after the ask, so about 0.25 s of what is said just
  after the tap is lost. Shrinking the allowance would rest the bound on Android's timestamp alone, which errs late
  when the input overruns. No read before the input's first timestamp is kept (the audio its hardware held from
  before it opened comes first, and only the timestamp says how much): a timestamp from the second read costs nothing
  more (the allowance had trimmed as much), and each read after that before it about 0.2 s; the Pixel 9 Pro gives one
  from its first read, so it costs nothing there. *(Astra on f6fc0bb8, 3)* An input that never gives one keeps
  nothing: after a second of nothing kept it shows NOT HEARING with why (`the microphone gives no timestamp, so
  nothing is kept`), and it is kept from its first timestamp if one comes. A count alone would rest on the hardware
  holding under a second from before the tap, which a phone may break. If the
  microphone will not open, NOT HEARING shows and nothing is kept until it opens (tried again after 1, 2, 4, then
  every 5 s).
- *(w17)* Stop is bounded: the input is read without blocking (`Capture.fill`) and waits between tries in a sleep the
  stop interrupts, so a stalled input is left at once, then stopped and released on its own thread, never while a
  read runs (`CaptureTest`). Android's blocking read held a stalled input until audio came. End and Off close the
  input before the tap goes to the engine, and the stop waits up to 50 ms (`Capture.STOP_WAIT_MS`) for the input's
  last buffer, so the up to 0.2 s read as he tapped (a read the tap cut short included) is kept ahead of End or
  `ai_out`; an input deaf to the stop holds neither, and what it hands over late goes nowhere (`SessionsTest`, Astra
  on ce91b927).
- *(w17)* The Schedule, as the iPhone's (`ios/Familiar/ScheduleView.swift`, `Programme.swift`): `protocol/Programme.kt`
  reads `GET /schedule` and draws a day's list in zones (EARLIER, NOW, NEXT, LATER; another day in one), with the
  same words, countdowns and order (`ProgrammeTest`); `app/Schedule.kt` keeps the last good copy in
  `files/schedule.json` (shown offline), asks again with `If-None-Match` at launch, at the front, on each link up and
  each minute while open, and draws the screen from the Schedule row under the header: the days, rows that open a
  speaker's page, `+2` counts, `↑ UPDATED` when a newer programme arrives; a new version in `status.schedule` is
  fetched too, Schedule open or not. Its bars carry the session's state (NOT HEARING) and STOP; the feed's typed
  line, place and SERVER edit wait under it.
- *(w17)* The look is the iPhone 0.8's (`app/Theme.kt` from `ios/Familiar/Theme.swift`): its palette and type, the
  accent for what needs him, off the record in black and white stripes, and the left-open screen of
  `LeftOpenView.swift` (`app/LeftOpen.kt`) in place of the yellow SESSION LEFT OPEN.
- `tools/fake_server.py`: the real `familiar serve` with the e2e harness's fake model and scripted speech (a typed
  "what should I say" gets a proposal). `tools/e2e.sh`: the engine against it, end to end (Gradle where it runs);
  `tools/e2e-remote` (from Hyperion): the server on Atlas, the test in the Vela box, about 35 s.
- `tools/vela-build`: the build on Vela (`FAMILIAR_ANDROID_DIR` gives each checkout its own folder in the box).

## Build and prove (never on Hyperion)

Builds run with no daemon, two workers, `nice -n 19` (to share the build machine, Dec 3). With JDK 17 and an Android SDK holding
platform 37:

    cd android && nice -n 19 ./gradlew --no-daemon :protocol:test :app:assembleDebug
    android/tools/e2e.sh          # from the repo root, after `uv sync --frozen`; about 20 s

## A test server for the real phone

On Atlas, on a free port (check with `lsof -nP -iTCP:<port> -sTCP:LISTEN`), with the tailnet certificate, bound to
Atlas's tailnet address alone (never `0.0.0.0`; the phone reaches it by the tailnet name):

    .venv/bin/python android/tools/fake_server.py --port 8797 \
        --host "$(/Applications/Tailscale.app/Contents/MacOS/Tailscale ip -4 | head -n 1)" \
        --tls-cert ~/familiar-fixtures/tls/atlas.example.ts.net.crt \
        --tls-key ~/familiar-fixtures/tls/atlas.example.ts.net.key --name atlas.example.ts.net

Add `--schedule` *(w17)* to serve `GET /schedule` with a synthetic programme of three days from today (every hour on
two stages today, so NOW, NEXT and LATER all show; a speaker's line with a Markdown link; two unnumbered slots that
share one id on the third day). A typed "what should I say at length" gets a 29-word line to STOP. Point a debug build at it: `adb shell am start -n ai.stage11.familiar/.MainActivity --es server
wss://atlas.example.ts.net:8797/ws` (or the SERVER field under Start). Stop the server by its PID.
