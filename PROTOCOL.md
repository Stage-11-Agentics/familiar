# Familiar session protocol (the seams)

Written in Phase 0 by the swarm lead (wave 1, Nov 15) and revised for wave 2 by lead 2 (Mon Nov 23). The checks under
`checks/` drive the product through exactly what this page names: the `familiar` CLI, one WebSocket, the session
folder, and the iPhone app's test seams. Change a name here and the checks break; such a change is a ruling, asked for
with a `blocker` note.

**Wave 2 changes**, marked *(w2)* below: one canon, the private one (Atin, 2026-11-22: no public canon); talk and
casual modes; speech only on Atin's accept (proposal, speak, spoken); a person's card when a name is heard in an
introduction; `--stt script:`; `system_sha256` on every request row; the iPhone app's seams.

**Wave 5 changes** (Mon Nov 30), marked *(w5)*: the listener's deciding model (Haiku) and its composer (Opus), with a
request row per model call; the `listener` message (what the listener is doing, for the phone's technical view); the
`stop` verdict and six ratings in place of keep and dismiss on cards (Atin's items 29 and 30, narrowed by the
Flagship: no raised hand); names that speech-to-text gets wrong.

**Wave 6 changes** (Mon Nov 30, seat W5 Words), marked *(w6)*: the phone's own words (Atin, 7:50 PM: "I want to have
the words appear while I speak"). The app runs speech-to-text on the phone and shows its words in what it hears until
Atlas's line for the same speech takes their place. Display only: nothing of them is stored or sent, and no seam
between the phone and the server changes. *(w16: each final line now goes to the server as `words`, which decides on
it at once; see "The phone's lines, sent".)*

**Wave 16 changes** (Thu Dec 3, seat W16 Phone Words), marked *(w16)* where they say "the phone's lines" or `words`:
the phone sends its own words (Atin, 10:05 AM, testing on cellular, where the audio ran 20 to 77 s behind the room: "I
have on-device transcription, so why does it even need to send the audio? Why can't it be instantly sending the
text?"; 10:11 AM: "three, yes"). Each line the phone's recognizer finalizes on the record goes at once as a `words`
message, ahead of any audio still to send, and the server decides on it as on a final Atlas line: the desk (his words
to the app, wake words), the people file's names, the room's listener. Atlas's line for the same audio comes later
and stays the record (the transcript, the voices, the talks, the archive); matched by its time and words, it is not
decided again. This replaces w6's "display only" for the phone's final words.

**Wave 6 changes** (Mon Nov 30, seat W6 Names), marked *(w6)*: the names the ear cannot spell (Atin, 9:55 PM: "I was
trying to say the following people: Mira, Wren, Bastian, Nasser. Every single one was a voice to text error"). A
person's `sounds_like` list (what the ear writes for the name) cards them like their name; the listening frame says
where Atin is and who is in the room.

**Wave 6 changes** (Mon Nov 30, seat W5 Research), marked *(w6)*: the composer's research (Atin, Nov 30: "give it the
file and web browsing"): it may search the web and read the speaker dossiers while it writes a line to say aloud; each
tool use shows in `requests.jsonl` and the `listener` message; a composed reply not ready by a deadline shows nothing.

**Wave 6 changes** (Mon Nov 30, seat W6 Controls), marked *(w6)*: the feedback and the record key (Atin, Nov 30,
testing Familiar 0.4: "be sure to have a general like and don't like", with "different positive feedback items of
why it's right"; "a button that shows the current state"). `react` takes a general `like` and `dislike` and each
side's reasons; the w5 verdicts stay accepted. The record switch becomes one key that shows the state and changes it.

**Wave 7 changes** (Tue Dec 1, seat W7 Cards), marked *(w7)*: the card he can open, and feedback sent once. Cards are
led by their subject and open in full; a person card carries what that shows, and the server serves a dossier's
opening. A `react` may carry a `ref`: it is recorded once, and its event is the acknowledgement the phone waits for
before it says Sent.

**Wave 8 changes** (Tue Dec 1, seat W8 Answers), marked *(w8)*: a typed line always gets an answer, or a shown reason
why not (a typed question of Atin's, Dec 1, 2:04 AM, met with silence): cards of kind `answer` and `notice`. Every model
reply that shows nothing is recorded with its reason and its text (`unshown.jsonl`), and a `listener` `done` says
`dropped` and why.

**W9 Review** (Tue Dec 1, seat W9 Review), marked *(w9)*: what the second review of W7 fixed. A people entry with no
name costs its own card only; a dossier's opening stops at any line that reads as a heading or a rule, and is empty
rather than a later section when its first heading is not a `## ` one; the app's launch runs once per process.

**Wave 12 changes** (Wed Dec 2, seat W12 Attendees), marked *(w12)*: conference attendees from an attendee list the
operator supplies join the people file, each `"kind": "attendee"`. An attendee is carded only when their full name is
heard exactly, never by a first name, a letter off or a `sounds_like`, and only where no one else's name as long or
longer is heard (a shorter one gives way: seat W12 Names); attendees are not on the listener's roster or in the Whisper
names prompt, and change no one else's matching except where an attendee's own name is said (and, since T5, a first
name alone that an attendee shares cards no one; a voice's name and the talk's namings still read it).

**Wave 14 changes** (Wed Dec 2, seat W14 Pages Build), marked *(w14)*: talk pages (Atin, 10:38 PM: "Really cool
HTML pages that capture summaries of that talk that are only available to other people that are at the event"; 11:27
to 11:30 PM: built for the weekend, hosted at `pages.example.org` under an unguessable token, the Datasheet look, the
foot says whether the speaker has seen it, a question from the room by its text with the asker never named, nothing
to the organisers). After a talk he attended ends, the server makes one page from its attended record (W14 Talks),
cards it, and serves his copy on the tailnet; a page goes on the host only when he shares it. Host on his go (11:44
PM): the Worker `familiar-pages` in `cloudflare/pages/`.

**Wave 14 changes** (Wed Dec 2, seat W14 Leave), marked *(w14)*: the leave-behind (Atin, 10:38 PM, on Phosphor's idea
13: "Great chance for us to show our flex our agent muscle"). At the end of a conversation one tap shows a QR code:
Atin's contact card (a vCard) whose note is one line Familiar wrote from the last conversation and he read, edited and
approved (`Summit, Fri 6:40 PM: we talked about X. Atin will send Y.`). No page is hosted: the code holds it all. The
server writes the line and serves the card; the phone draws the code. *(w14)* Every share is a direct link shown as a
QR, never a generic share page (Atin, 10:49 PM): the phone's code view takes any address.

**My Card** (Thu Dec 3, seat My Card), marked *(w13 My Card)*: Atin, 9:55 AM, testing 0.8: "my card I have no idea what
that thing does shouldn't my card be Just a QR code and an easy way to connect with me on signal and X and email."
SHARE MY CONTACT shows at once, from the card the phone keeps, his contact card as a code and a row each for Signal, X
and Email; a row's tap puts its direct link in the code (W12 Settings, 9:59 AM). Nothing on screen is written by a
model, approved or waited for. Each open on the record is still recorded (the Captain, 10:10 AM): a `leave` on the
session's own link, behind the audio before it, kept on the phone until answered (the review of 9e134f3); the server
writes its line in the background from the words said up to there, so the digest and the follow-up drafts read the
cards he left as before. `POST /leave` and `POST /leave/shown` stay, unused by the phone
(`familiar leave` still writes a line by the first).

**Wave 14 changes** (Wed Dec 2, seat W14 Talks), marked *(w14)*: the talk card (Phosphor's ideas 4 and 5, combined by
Atin at 10:38 PM: "one question every 15 minutes of content ... using a high-quality model ... Opus"). In a talk, after
every FAMILIAR_TALK_EVERY minutes of its content, one card of kind `talk`: a question for its Q&A, a line from
GregorOvich and a line from Phosphor on what the talk is one move away from, each voice written by Opus on its own canon.
Which talk he is in comes from his day (`familiar.myday`, seat W14 Day), the programme and the names heard; when unsure,
nothing.

**W14 Afterglow** (Wed Dec 2, seat W14 Afterglow, Phosphor's idea 9), marked *(w14)*: about 90 seconds after a
conversation breaks up, one card of kind `afterglow`: the thing said that glowed, the door left open (the question one
move away that nobody asked), and who. Its LIKE means keep, and only kept afterglows enter the day's memory
(`kept.jsonl`), which the digest and the morning's reading take up. Memory by consent: nothing else of it is carried.

**Wave 12 changes** (Wed Dec 2, seat W12 Help), marked *(w12)* where they say "app question" or "feedback item": his
words to the app (Atin, 9:54 PM, on his phone: "How can I log feedback items? App question.", met with silence; "I
should be able to say app question, and it should just be able to tell me something right"). A line said or typed with
"app question" is answered about Familiar itself from one help text (`familiar/help.md`), as a `help` card; one with
"feedback item" (or *(Dec 3)* "app request", "feature request", "bug report") is logged for the Captain
(`feedback.jsonl`) and confirmed by a `feedback` card; `familiar feedback` lists them. One with "mark that" (Atin's go, 10:38 PM, on Phosphor's "The Mark") keeps the moment in `marks.jsonl`,
confirmed by a `mark` card; `familiar marks` lists them. None of them reaches the agent listening to the room.

**Wave 13 changes** (Wed Dec 2, seat W13 Feed), marked *(w13)*: chat on a card's page for Familiar 0.8. A `say` may
carry the client's own `ref` (a resend is never asked again) and the card it was typed on (`about`, the line's subject
for the listener); the card, proposal or notice that settles a typed line carries its `ref`. A new `more` asks for 2 to
4 sentences about one of the session's cards, answered to its sender alone, once per card. `--listener fake` answers
typed lines when `FAMILIAR_FAKE_ANSWER=1`.

**Wave 13 changes** (Wed Dec 2, seat W13 Jev), marked *(w13)*: Jev (an optional external decision model; its client is not included in this release) beside the model
as the listener's decider (Atin: "be able to switch to using Jev instead of Haiku and be able to test the two"). A
session decides by `model` (the deciding model at its pauses, as before), `jev` (Jev's gate, then a writer) or `both`,
chosen at `start` and switched by `decide`; whichever does not decide may shadow, logged only. Every look and decision
is a row of `decisions.jsonl`, and `GET /compare` shows where the two differed. When the gate opens, a quick card shows
first and the writer's takes its place (`card.replaces`); a request heard to keep something off the record becomes a
question to Atin (a `notice` card, trigger `private`). With Jev off (the default) a session decides by `model` as
before; `status` adds `decide_by` and `jev`. Design: `docs/research/w13-jev.md`.

**Wave 14 changes** (Wed Dec 2, seat W14 Day), marked *(w14)* where they say "his day", "my day" or "Threshold": his
day's schedule (Atin, 10:38 PM: "I should have a concept of my day's schedule, which would be the classes that I've
picked in advance, but I may very well do something other, which should make it easy to switch or change plans") and
Phosphor's idea 3, the Threshold ("It should say my day's schedule"). The talks he picked are kept on the server in
`my-day.json`, read by every other part through `familiar/myday.py`; `familiar myday` sets them; "my day" said or typed
changes them; a new personal session's first card in each part of the day says what is left of it.

**Wave 14 changes** (Wed Dec 2, seat W14 People), marked *(w14)*: minted cards and promises (Phosphor's ideas 6 and
7; Atin, 10:46 PM: "6 Minted cards: yes. 7 Promises: yes"). Someone who introduces themself to Atin and is not in the
people file (or is in it by name only) gets a `remember` card from their own words, and a person entry of his own for
the weekend that cards them later like anyone else; each promise or ask is a `remember` card, a row, a list
(`familiar promises`), and on his word a draft email (`scripts/promise-drafts`), never sent.

**Wave 15 changes** (Thu Dec 3, seat W15 Rules), marked *(w15)*: the conference's rules for agents, in short: an agent
shows a badge whenever it is active, so people nearby know they may be recorded, and leaves any session whose speaker
asks for no AIs. A speaker's
request heard in the room (the phone's own words or the transcript, `no_ais_ask`), or a talk the schedule marks
without AIs, puts a card on the phone with LEAVE and STAY; Familiar never leaves on its own (Atin, Dec 3, 9:16 AM:
"those sorts of state change actions require user interface on a card"). LEAVE is his tap off the record with reason
`no_ais`; STAY is logged (`no_ais_stay`); coming back is his tap only (BACK ON THE RECORD). Everything before the
leave stays a normal recording (8:22 AM: "keep it as a normal recording for everything prior to that"): nothing is
sealed or struck. The day's first Start confirms both badges (`badge`).

**Wave 16 changes** (Thu Dec 3, seat W16 Cellular), marked *(w16)*: the audio keeps up on cellular (Atin's session
of Dec 3, 9:54 AM, Wi-Fi off, on Tailscale's DERP relay: the transcript ran up to 77 s behind the room; for a minute
at a time the link carried a fifth to a half of PCM's 256 kbit/s). A phone may send its audio frames as Opus (`codec`
on `start` and `resume`, answered on `started` and `resumed`, "Audio frame"), about 28 kbit/s; the server decodes each
frame before anything is stored, so the session folder, the transcriber and every sample index are as before. The
phone's state line says how far the server is behind it, and a start names the input as it opened. An input the
audio system stops (10:14:50 that day: no audio reached Atlas for the rest of the session) is opened again.

**Wave 16 changes** (Thu Dec 3, seat W16 Wake Words), marked *(w16)*: wake words (Atin, 10:00 AM, in the room: "if I
say hey Grigorovich, or hey familiar or hey phosphor. Those should be like wake words"; 10:01 AM: "Hey Familiar should
be for app and system level stuff"). A final transcript line that says "hey GregorOvich" or "hey Phosphor" as an
address is a direct question: asked at once (no pause wait), in that agent's voice whatever agent the session runs,
with the conference's programme and the clock in its turn; a quick card shows first and the writer's takes its place
(`card.replaces`). "Hey Familiar" is his words to the app (W12 Help): an app question, or a feedback item. Measured:
`docs/research/w16-wake.md`.

**Wave 17 changes** (Thu Dec 3, seat W17 Pixel), marked *(w17)*: a second phone (Atin, 10:48 AM: "I've got my Pixel
9 phone with graphene here and I want to be sure that I'm able to use that to host the agent as well as my normal
phone"; the Captain, 11:35 AM: one phone at a time, enforced on the server). A `start` may name its phone
(`phone` `{id, name}`); with FAMILIAR_ONE_PHONE on, a start while another phone's session records is refused
`phone_busy` with words naming that phone, and one whose phone has been gone 60 s is asked to end instead; a recording
already ended on its phone says so (`ended`) and is never refused (One phone at a time, in the rules). The iPhone app
shows the refusal's words over any card and keeps recording. After the review of 4ccb68f (Astra, Fable; the Merge
Captain's OP1 to OP5): gone is 60 s away, never a blip, and the hand-over is decided with no pause.

**Wave 18 changes** (Thu Dec 3, late, seat W18 Talk Hand Archive), marked *(w18)*: talk mode is his to end (Atin,
after an evening session whose talk ran 18 minutes over its slot and the clock switched talk mode off mid-talk: "Yes to talk
mode. I should be able to mark when a talk starts and ends."). The clock never ends talk mode: his END, or his START
of another talk, does; 5 minutes after the end of the talk he started one "Still in" card asks, with END under it
(`FAMILIAR_TALK_SIGNAL`, the `mode` message). And each session goes to the archive at its stop and every 90 minutes
while it is open (Atin: "when a session ends, that's really when I want to start uploading it. What I want to avoid is
running a recorder for 10 hours."): `familiar archive --session`, run by the server off its live loop
(`FAMILIAR_ARCHIVE_LIVE`).

**Wave 18 changes** (Thu Dec 3, night, seat W18 Deep Cards), marked *(w18)*: more cards and more intelligence (Atin,
after an evening session: "I want to be able to turn up the amount of cards I get"; "I'd like to spend more
intelligence ... Some of the stuff it was suggesting was a little too basic"). The phone sends `prefs` `{cards:
fewer|normal|more}` at connect and on change; the server keeps it for the session and the room's listener is readier
or slower to card (`normal` is exactly as before). Beside the quick tier, the deeper look (FAMILIAR_DEEP): every few
minutes of new speech and at a lull, Opus 5.5 reads the last stretch of the conversation and now and then puts one
card a quick reader would not find (a point, a question, a connection to a person or a talk, a follow-up), marked
`deep` on the card; the phone shows it as any card.

**Wave 18 changes** (Fri Dec 4, seat W18 Conversations), marked *(w18)*: the conversation digest (Atin, after
an evening session: "Part of the value here is I'm realizing it's really on the conversation side, and helping me remember who I
meet, and what we talk about, and follow-up items"). At a session's end and every 90 minutes while it is open, one
Opus request writes the conversations heard since the last digest (when, who, what about, every follow-up either way)
to `digest.jsonl` and `digest.md`, and the phone gets one `remember` card with the whole digest behind MORE. The
follow-ups reach `familiar promises` and the people `familiar met`, both with `source` `digest`. No new message, no
phone change (The conversation digest, below).

**Wave 19 changes** (Fri Dec 4, seat W19 Deep Dial, server side), marked *(w19)*: the deeper look gets a dial of its
own and the quick tier calls it (Atin, Dec 4, 9:15 AM: "some mechanism for dialing up or down the stronger cards would
be useful. ... Maybe Jev or Haiku invokes Opus. That way Opus isn't on every line"). `prefs` gains `deep` (`off`,
`fewer`, `normal`, `more`; `normal` when never sent), and `cards` now tunes the quick listener alone. With
FAMILIAR_DEEP_TRIGGER on (the deploy's default), a card of the room's listener shown, a line it offers to say or a line
he types brings a look within the dial's gap, with a slow floor of speech beside it; a Jev gate never does. Off: on the
clock, as before, by `deep`. The deeper look still reads a 15-minute window, never a line at a time (The deeper look,
in the rules).

**Wave 20 changes** (Fri Dec 4, seat W20 Mixer, server side), marked *(w20)*: the Mixer (Atin, Dec 4, 9:16 AM: "during
a boring part of the talk, I wanted to dial up the amount of conversation that I had from the agents. And during a
conversation, I want to dial it down"; 1:01 PM: "Mixer, definitely mixer"). With FAMILIAR_MIXER on (the deploy's
default), `prefs` gains four keys, each taken on its own as `cards` and `deep` are and kept in `session.json`:
`spacing` (240, 90 or 40 s between two room cards, in place of the gap `cards` implies), `writer` (`opus` or `haiku`,
the composer's model for the session), `angle` (`{facts, insight, disagree}`, shares of 100 that weigh the talk angle
in talk mode) and `spoken` (`never` offers no line to say, whatever the mode; until w20 the phone's Spoken lines NEVER
was talk mode). `status` carries `spend` `{usd, usd_per_hour}`, the session's so far, for the Mixer's foot. Absent,
each is as before; the phone keeps a set of levers per mode and sends the live set at each switch (The iPhone app).

**Wave 21 changes** (Fri Dec 4, seat W21 Notes, server side), marked *(w21)*: notes on people, met or not (Atin, Dec 4),
such as "Note on Wren van Halloway (@wrenhal): wants to compare notes on tide models" (a made-up example). A note comes
from the phone's NOTE key (the client message `note`, on any link, a session or none), from a typed line that is
plainly a note ("Note on <name>: ...", sorted as W12's desk sorts its kinds, with no model), or from `familiar note
add`. Familiar keeps them in its own `notes.jsonl` per realm (never the people file), and the people file's own
`atin_note` reads as one more. Every `person` card carries `person.notes` and `person.notes_count`; `GET /people` lists
the people met and the people noted; the agents' requests carry a short notes block in their user turn, never the
canon's system prompt. All behind FAMILIAR_NOTES (Notes on people, below).

**Day-one fixes** (Sat Dec 5, seat D1 Typed Lines), marked *(d1)*: typed lines that do what he asked (the Captain,
after day one). A typed line that asks for a long answer gets one, whole, up to about 250 words (A typed line is always
answered, w8); typed close forms of the feedback and mark keys count ("log that as feedback", "save this convo"; His
words to the app, w12); and the turn that carries a typed line says what the app does, so the answer neither denies a
feature nor invents one. No new message, field, event or switch on the wire.

**Day-one changes** (Sat Dec 5, seat D1 Heard Names, the Captain's ruling), marked *(d1)*: person cards only from
names really heard, after Atin's first conference day, when a third of the person cards came from the names prompt
said back by Whisper in noisy stretches. Atlas's names card only as the phone's words for the same seconds hold them;
a line that is mostly prompt names the phone did not hear, and a line that is nothing but Whisper's stock lines
("Thanks for watching"), stay in the transcript as heard, marked `echo` or `stock`, and are neither carded nor read by
the agents (the Captain's root rule, Sat Dec 5: never remove a line or words from transcript.jsonl or the phone's
words); one heard name makes one card; the speaker on stage is not carded during their talk; the same person cards
again after an hour, or ten minutes once he rated their card; and no card says someone not coming is here. All of it
rests on the phone's words where it reads them (FAMILIAR_PHONE_WORDS), with no switch of its own: with no phone words
for a stretch (an older app, the words off, the phone silent for 3 minutes, its words for those seconds let go) Atlas's
lines card as before. No name changes; a `transcript` message may carry `echo` or `stock` (below), and a `notice`
card gains `people` and `heard_as` (A name mentioned, below).

## Process and configuration

- *(w6)* **One MLX thread.** In a server, every MLX call (each Whisper transcription, of every session, and the warm-up)
  runs on one dedicated thread (`familiar-mlx`), so the process holds one Metal command queue (the lead, Nov 30, 10:48
  PM: Atlas has 512 across all processes, and a job that took them kept every new process off the GPU).
- Python 3.12, package `familiar`, run with `uv run familiar ...`. Hearth (vendored in `hearth/`) is a library
  dependency: canon parsing, `build_request`, the client, spend. It is never forked or patched.
- Environment:

| Variable | Default | Meaning |
|---|---|---|
| `FAMILIAR_HOME` | `~/.familiar` | Root of every store |
| `FAMILIAR_CANON_PRIVATE` | `~/.gregorovich/hearth/canon.md` | GregorOvich's Hearth canon, the canon of every gregorovich session (read only, never written) |
| `FAMILIAR_CANON_PHOSPHOR` *(w2)* | `~/.gregorovich/hearth-phosphor/canon.md` | Phosphor's Hearth canon, the canon of every phosphor session (read only, never written) |
| `FAMILIAR_KEY_FILE` | `~/.gregorovich/familiar-key.env` | `export ANTHROPIC_API_KEY=...`; Familiar's own key (its own credit, apart from Hearth's); read by the process, never copied |
| `FAMILIAR_ALLOW_PEERS` *(K5)* | unset (off) | The peers that may reach the server: comma-separated IPs or CIDRs, IPv4 or IPv6 (`100.100.10.1,100.64.0.0/10`). Set, a connection whose peer address is neither loopback (127.0.0.0/8, `::1`, always let in) nor on the list is refused before anything else, on `/ws` and every HTTP route: 403 `{reason: "peer_not_allowed", error}`, `Cache-Control: no-store`, logged `peer_refused` with the peer's address and the path alone. Unset, empty or `off`: every peer, as before. An entry that is not an address or a network (a name, host bits set) stops `serve` at start (exit 2); the start logs `allow_peers` with the list. The deploy's default is his devices' tailnet IPv4 addresses (hyperion, atlas, phone-1, phone-2, phone-3; `scripts/deploy`'s serve.sh); it listens on IPv4 alone, so no IPv6 peer connects there |
| `FAMILIAR_MODEL`, `FAMILIAR_EFFORT` | the Hearth config's stone | The listener's model and effort: *(w5)* the deciding model, asked at every request |
| `FAMILIAR_COMPOSE_MODEL`, `FAMILIAR_COMPOSE_EFFORT` *(w5)* | `claude-opus-5-5`, `low` | The composer, asked only when the deciding model chooses what `FAMILIAR_COMPOSE_FOR` names. `none` or `off`, or the deciding model's own name, turns it off: the deciding model's reply shows |
| `FAMILIAR_COMPOSE_SEARCH` *(w6)* | `web_search_20260209` | The composer's web search tool (`web_search_20260209` or `web_search_20250305`, one search per call), or `off` |
| `FAMILIAR_DOSSIERS` *(w6)* | unset | A folder of speaker dossiers, one Markdown file per person, `<slug>.md` (front matter `name:`), that the composer may read (`read_dossier`). Unset: no dossier tool. The deploy's default is `~/familiar-fixtures/people/dossiers` when that folder exists |
| `FAMILIAR_VOICES` *(w13)* | unset | A folder holding the voice model (`wespeaker-resnet34-LM.npz`, made once by `scripts/voice-model` from the checkpoint in the Hugging Face cache; the server never fetches it) and the enrolled voices, one JSON file each (`atin.json`: `slug`, `name`, `model`, `centroid`; written by `familiar voice enroll`), read when a session opens. With it, `--stt whisper` tells who speaks each line (below, *Who said what*). Unset, a folder without the model, or a model that cannot load or run: no speakers, and every message is as before (the server's log says `voices` off and why). A voice file is left out when its `slug` is not lower-case letters, digits and hyphens, or has the form of a session's own voices (`s2`). The deploy's default is `~/familiar-fixtures/voices` when the model is there |
| `FAMILIAR_COMPOSE_DEADLINE` *(w6)* | `20` | Seconds from a listener request's start by which a composed reply must be ready; a later one shows nothing (`held` `late`). Above 0, at most 600 |
| `FAMILIAR_COMPOSE_FOR` *(w5)* | `proposals` | What the composer writes: `proposals`, only lines to be spoken, so a card is the deciding model's own reply (Atin, Nov 30: "use opus for composing if haiku indicates we should talk"); or `all`, cards too |
| `FAMILIAR_ANSWER_BY` *(w8)* | `decide` | Who writes the answer to a typed line: `decide`, the deciding model's own reply; or `compose`, the composer, with its research (the deciding model's reply stands in when it cannot). A value that is neither stops `serve` at start. The deploy's default is `compose` (the Familiar Captain, Dec 1, 3:37 AM, on the W8 bench: Opus's answers were better, at about 5 s and $0.01 to $0.11 a typed line) |
| `FAMILIAR_ANSWER_DEADLINE` *(w8)* | `25` | Seconds from a typed line to its answer, or to the reason there is none. Above 0, at most 600. *(w13)* Also the bound of a `more`'s model call |
| `FAMILIAR_FAKE_ANSWER` *(w13)* | unset | `1`: `--listener fake` answers every typed line at once (below). Read when a session opens |
| `FAMILIAR_AFTERGLOW` *(w14)* | unset (off) | `on`: afterglow cards (below); unset or anything else is off. The deploy's default is `on`. The runtime switch, `familiar afterglow on\|off` (`$FAMILIAR_HOME/settings.json`, key `afterglow`), wins over it and is read every second, so it takes effect with no restart; off, a session tracks nothing |
| `FAMILIAR_AFTERGLOW_QUIET`, `FAMILIAR_AFTERGLOW_MIN`, `FAMILIAR_AFTERGLOW_MIN_WORDS`, `FAMILIAR_AFTERGLOW_SETTLE` *(w14)* | `90`, `120`, `80`, `10` | The break-up and the floor: seconds of session audio with no final line (1 to 3600); the shortest conversation that gets a card, in audio seconds from its first line to its last (0 to 7200), and in words; wall seconds since the last line before quiet counts (0 to 600) |
| `FAMILIAR_AFTERGLOW_MODEL`, `FAMILIAR_AFTERGLOW_EFFORT`, `FAMILIAR_AFTERGLOW_AGENT` *(w14)* | `claude-opus-5-5`, `medium`, `phosphor` | Who writes an afterglow: its model and effort, and whose canon is its system prompt (`gregorovich`, `phosphor`, or `session` for the session's own agent) |
| `FAMILIAR_AFTERGLOW_DEADLINE` *(w14)* | `30` | Seconds an afterglow's request may take (1 to 120); a stop waits for one under way. A bad number, effort or agent in any `FAMILIAR_AFTERGLOW_*` and `serve` exits 2; a model that cannot be used costs each session its afterglows (logged `afterglow_unavailable`) |
| `ANTHROPIC_BASE_URL` *(w2)* | the Anthropic SDK's default | Where the live listener's (and the digest's) Messages requests go; read by the SDK, never overridden in code. Checks point it at a local recording endpoint with a dummy key |
| `HEARTH_HOME` *(w2)* | Hearth's default | Where the Hearth config (the stone) is read; checks point it at an empty temporary directory |
| `FAMILIAR_ARCHIVE_DEST` | unset | Where `familiar archive` copies sessions (S8b) and *(w14)* everything kept beside them: `host:/path` or a directory. *(w11)* Absolute; a host's path plain (letters, digits, `._/-`). Its root is made once, by hand, with the marker `.familiar-archive` in it (the text is `familiar.archive.MARKER_TEXT`, which ends `exec rsync "$@"`); a copy makes neither, and on a host runs rsync through the marker (`[sudo -n] sh <root>/.familiar-archive`), so a sealed dataset that is not mounted, a mistyped path or an unmarked folder fails rather than filling another disk. The deploy's default, for the default root only, is `ARCHIVE_DEST` in `scripts/deploy` (a placeholder, `archive@backup.example.org:/srv/familiar-archive`: point it at your own backup host, a folder only root may enter; its checks' root is `.../familiar-check`); a scratch root has none unless its deploy names one. The server reads it only with FAMILIAR_ARCHIVE_LIVE on *(w18)*, and the deploy gives the default root's server the same default |
| `FAMILIAR_ARCHIVE_SUDO` *(w11)* | unset | `1`: the destination's side (its root check, rsync, the hashing) runs as root through `sudo -n`, for a root only root may enter. The deploy's default is `1` |
| `FAMILIAR_ARCHIVE_LIVE` *(w18)* | unset (off) | `on` (or `1`, `yes`, `true`): the server copies each session to FAMILIAR_ARCHIVE_DEST when it stops (any stop but the server's own shutdown) and every 90 minutes of wall time while it is open (from its start, or its revival), each copy `familiar archive --session <realm>/sessions/<day>/<id>` (the archive, below: clone, rsync through the marker, sha256 verify, `state.json`) as a subprocess of the server, niced, one at a time, never awaited by transcription, cards or a stop. A copy of a session already waiting its turn is not queued twice. Each copy is two JSON lines in the server's log, `archive_live` with `step` `start`, then `copied`, `settled` (its recorded copy was as it is), `failed` (with `exit` and `error`: the destination away, the nightly run holding the lock past the 30 minutes a copy waits for it, a file that cannot be read) or, at the server's stop, `cut` or `left` (the stop never waits for a copy: one under way is cut at once, "left at the server's stop; the nightly run takes it"), each with `session`, `why` (`stopped` or `open`), `unit`, `dest`, `took_s` and the command's `result`; at start the server logs `archive_live` `on` with `dest` and `every_s`. Whatever fails is left for the nightly `--due`, which still runs and finds every verified copy settled. On with no FAMILIAR_ARCHIVE_DEST it does nothing; with one that does not read, it logs `archive_live` `off` with the reason. Each copy runs in a process group of its own, and one ended (cut at the stop, or no result in 3 hours, `failed`) is ended whole: SIGTERM to the group (the command, its rsync and ssh), SIGKILL to what is left of it after 0.5 s, and the command reaped, so no transfer outlives the run lock and overlaps the next copy or the nightly run. The deploy's default is `on` |
| `FAMILIAR_PEOPLE` *(w2)* | unset | The people file for person cards: a JSON object with a `people` list, or a `data.js` of the form `window.PEOPLE = {...};`. Unset: no person cards. *(w9)* An entry that is not an object or has no `name` string is left out (logged `people_skipped`), and a `slug` that is not a string is made from the name; a file whose list has no entry with a name is refused |
| `FAMILIAR_GRACE_S` *(w15)* | `1800` | Seconds a session waits for its producer before it stops, "producer never returned" (1 to 86400); for checks |
| `FAMILIAR_EVENT` *(w6)* | unset | Where Atin is, named in the listening frame (`the conference`): "You are at <it>." Unset: no place is named. The deploy's default is `the conference` |
| `FAMILIAR_TALK_EVERY` *(w14)* | unset | Minutes of a talk's content between its `talk` cards (a number above 0, at most 240; `15` is Atin's start). Unset, `0` or `off`: no talk cards (the off switch). A value that cannot be read stops `serve` at start. The deploy's default is `15` |
| `FAMILIAR_TALK_MODEL`, `FAMILIAR_TALK_EFFORT` *(w14)* | `claude-opus-5-5`, `medium` | The model and effort that write a talk card (both voices). A bad effort stops `serve` at start |
| `FAMILIAR_ATTENDED` *(w14)* | unset | The talks he attended (The talks he attended, below): `on`, records and the `attended` card when he leaves one; `quiet`, records only; unset or `off`, neither (the off switch). Any other value stops `serve` at start. The deploy's default is `on` |
| `FAMILIAR_CLOCK` *(w14)* | unset | The talk clock for checks (`familiar/clock.py`): ISO 8601 with its offset, or unix seconds, at the process's first read, moving on in real time from there (the app's FAMILIAR_CLOCK, read the same way). It decides only which talk is on and when a timed card is due; every time written to a file or a message stays the wall clock. Unset: the wall clock. A value that cannot be read stops `serve` at start |
| `FAMILIAR_ENERGY_MODEL` *(w14)* | `claude-haiku-5-5` | Who reads the room's energy under `serve --energy live`: a Messages model id, or `jev` (W13's Jev driver, `familiar/jev.py`, when its client is included, on and keyed: never in this release; else the model reads). Read at start; a malformed id, or a model with no known price (its ceiling could not hold), stops `serve` |
| `FAMILIAR_ENERGY_SHADOW` *(w14)* | `on` | `on`: the other reader (Jev beside Haiku, or Haiku beside Jev) reads the same window in parallel, kept in the reading's row as `shadow` and never shown, so the two can be compared on his real sessions. `off`: one reader |
| `FAMILIAR_ENERGY_EVERY`, `FAMILIAR_ENERGY_WINDOW` *(w14)* | `180`, `180` | Seconds of stored session audio between readings (above 0, at most 3600), and the seconds of talk each reads (above 0, at most 1800) |
| `FAMILIAR_ENERGY_MIN_WORDS` *(w14)* | `25` | A window with fewer transcript words is not read (a quiet room is not guessed at) |
| `FAMILIAR_ENERGY_MAX_USD_HOUR` *(w14)* | `0.05` | The ceiling: no reading begins in a session whose readings (shadow included) cost this much in the last hour of wall time |
| `FAMILIAR_ENERGY_WITHIN` *(w14)* | `15` | Seconds a model reader's call may take; a later answer is not waited for. Jev, the reader or the shadow, has its driver's 2 s |
| `FAMILIAR_STT_NAMES_PROMPT` *(w5)* | unset | `1`: Whisper is prompted with the speakable names of `FAMILIAR_PEOPLE`, and a segment that repeats the prompt is dropped (*(w6)* three or more of its names one after another in the prompt's own order, making up over two thirds of the segment's words; a list someone says, in any other order, is kept). *(w6)* Speakers (no `"kind": "other"`) come first, *(w12)* attendees (`"kind": "attendee"`) never, and the names are fitted to the 223 prompt tokens mlx-whisper keeps, counted with its tokenizer (else 500 characters). Unset in code; the deploy's default is `1` since w6, measured on names: Atin's four 0 of 5 spelled right without, 4 of 5 with; 50 names in three synthetic voices 26 to 32 without, 48 to 49 with; talk-fixture WER within run-to-run noise (`familiar/stt.py`). *(d1)* A final line that the w6 rule keeps but whose words are mostly the prompt's names (two or more name words, over half of its words) is an echo when the phone's words are live (a `words` line in the last 3 minutes), none of its lines for those seconds was let go (it keeps its newest 400), they reach past the line's end (to within 1 s), and they hold none of those names within 3 s either side, nor any first name, surname or `sounds_like` word of a person those names belong to: the line stays in transcript.jsonl and goes to the phone as heard, with `echo: true`, and is never carded, keyed, matched with the phone's words or read by the listener, the talks, the ledger, energy or the afterglow, a revived session included (logged `line_aside`, `why` `echo`, with times and counts, never words). A name the phone heard, or a phone behind or silent, leaves the line as any other |
| *(d1)* Whisper's stock lines | always | Whisper writes a few stock lines from its training on noise or silence. A final line of Atlas's that is nothing but them (one or more of `words.STOCK_LINES`: `thanks for watching`, `subtitles by the ... community`, `welcome to the video`, `like and subscribe`, ..., an opening `okay`, `so` or `and` aside), case and punctuation ignored, is kept and marked `stock: true` and left out as an echo is (logged `line_aside`, `why` `stock`). A line that holds one among other words is an ordinary line (`Please subscribe to our mailing list for the slides.`). The list is kept in that one place, with why |
| `FAMILIAR_LEAVE` *(w14)* | on | `off` turns the leave-behind off: every `/leave` route answers 404 `{"reason": "off"}` and `familiar leave` exits 1 |
| `FAMILIAR_LEAVE_MODEL`, `FAMILIAR_LEAVE_EFFORT` *(w14)* | `claude-opus-5-5`, `medium` | The model and effort that write the leave line. `fake` writes it with no model: `we talked about <the newest heard line's first 8 words, trailing punctuation removed>.` (`serve --stub` always does). Measured Dec 2 on six synthetic conversations with the real canon: medium wrote tighter lines than low, in 5 to 6 s, about $0.01 each |
| `FAMILIAR_LEAVE_PER_HOUR` *(w14)* | `20` | The leave line's ceiling: at most this many model calls in any hour (0 to 600; 0 refuses every one). A request that makes no call (nothing heard, off the record) does not count. A bad value stops `serve` at start |
| `FAMILIAR_DECIDE_BY` *(w13)* | `model` | Who decides in a session whose `start` names no `decide_by`: `model`, `jev` or `both`. Any other value stops `serve` at start |
| `FAMILIAR_JEV` *(w13)* | unset | `on` (or `1`, `true`): Jev may decide and shadow when its key is found and its client is included (it is not in this release, so every session decides by `model`). Otherwise every session decides by `model` and nothing is asked of Jev |
| `FAMILIAR_ONE_PHONE` *(w17)* | unset (off) | `on` (or `1`, `yes`, `true`): one phone records at a time, a phone away 60 s counting as gone (One phone at a time, in the rules); `off` or unset: any number, as before. Any other value stops `serve` at start. The deploy's default is `on` |
| `FAMILIAR_DEEP` *(w18)* | unset (off) | `on` (or `1`, `true`, `yes`): every live session runs the deeper look beside its listener (The deeper look, in the rules); `off` or unset: none, as before. Any other value, a bad FAMILIAR_DEEP_*, or a FAMILIAR_DEEP_MODEL with no price (neither Hearth's nor Familiar's own, so the ceiling could never hold) stops `serve` at start. The deploy's default is `on` |
| `FAMILIAR_DEEP_MODEL`, `FAMILIAR_DEEP_EFFORT` *(w18)* | `claude-opus-5-5`, `high` | The deeper look's model (a Hearth stone name or model id) and its effort (`low` to `max`) |
| `FAMILIAR_DEEP_TRIGGER` *(w19)* | unset (off) | `on` (or `1`, `true`, `yes`): the quick tier calls the deeper look (a card of the room's listener shown, a line it offers to say, a line he types), with a floor of speech beside it, at the pace of his `deep` (The deeper look, in the rules); FAMILIAR_DEEP_EVERY, _LULL_MIN and _GAP are then checked but not used. `off` or unset: on the clock, as before w19, by his `deep`. Any other value stops `serve` at start (with FAMILIAR_DEEP on). The deploy's default is `on` |
| `FAMILIAR_DEEP_EVERY`, `FAMILIAR_DEEP_LULL`, `FAMILIAR_DEEP_LULL_MIN`, `FAMILIAR_DEEP_GAP` *(w18)* | `240`, `25`, `90`, `90` | Seconds: on the clock (FAMILIAR_DEEP_TRIGGER off), a look comes after EVERY of new speech, or at a lull (LULL with no speech) after LULL_MIN of new speech, never within GAP of the last look's start. *(w19)* `deep` `fewer` doubles EVERY, LULL_MIN and GAP, `more` halves them (until w19, `cards` did). With the trigger on, LULL alone is used: what makes a lull |
| `FAMILIAR_DEEP_WINDOW`, `FAMILIAR_DEEP_DEADLINE` *(w18)* | `900`, `60` | Seconds of audio a look reads back (at most 40,000 characters, the newest), and the seconds a look may take before it shows nothing |
| `FAMILIAR_DEEP_MAX_USD_HOUR` *(w18)* | `2` | The ceiling, per session: no look begins once the looks of the last hour cost this much (0 to 100) |
| `FAMILIAR_PHONE_WORDS` *(w16)* | unset (off) | `on` (or `1`, `true`): the phone's `words` lines are decided on (The phone's lines, below). Otherwise each is dropped unread and unanswered, nothing is written, and Atlas's lines decide alone, as before w16; an app that sends them behaves as with an older server. The deploy's default is `on` |
| `FAMILIAR_SAY_CARDS` *(w16, F61)* | unset (off) | `on` (or `1`, `true`): a card's own text may be said aloud on his press (`say_aloud`), and `status.say_cards` is true, so the phone draws SAY OUT LOUD on its cards. Otherwise every `say_aloud` is answered `off`, nothing is said, and the phone draws no key on a card; an offer's key is the same either way. The deploy's default is `on` |
| `FAMILIAR_STRIKE` *(d3)* | unset (off) | `on` (or `1`, `yes`, `true`): his ask to strike the last minute is taken ("Hey Familiar, delete that.", or typed), the span goes from every copy Familiar keeps, and `status.strike` is true, so the phone strikes its own copy (Day 3, "Strike: the last minute"). Off, such a line is a line like any, and the phone acts on no `strike`. Not in the deploy: Atin turns it on |
| `FAMILIAR_JEV_KEY_FILE` *(w13)* | unset | A file holding `export JEV_API_KEY=...` (else `JEV_API_KEY` in the environment); read by the process, never copied. Jev is not included in this release |
| `FAMILIAR_JEV_MODEL` *(w13)* | `jev` | Jev's model id, as rows carry it. Jev is not included in this release |
| `FAMILIAR_SHADOW` *(w13)* | on | `off`: whichever does not decide is not asked (with `model` deciding Jev is asked nothing, with `jev` the model is asked nothing) |
| `FAMILIAR_WAKE` *(w16)* | on | `off` (or `0`, `false`, `no`): no wake words; every line that is not his words to the app by a W12 key is the room's, as before w16 |
| `FAMILIAR_JEV_QUICK_EFFORT` *(w13)* | `low` | The deciding model's effort for its quick card at a gate (its own requests keep `FAMILIAR_EFFORT`). The quick card is there to be first: at `medium` the model answered in 1.5 to 5.5 s over a real session, slower than the writer. A value that is not an effort stops `serve` at start when Jev is on |
| `FAMILIAR_WRITER_CACHE` *(w19)* | unset (off) | `on`: each writer request at a gate after the first of a conversation carries one more cache breakpoint (an hour's, as its others), on the user turn the one before it was asked on, so it reads the conversation up to there from the cache and writes only what came after; the text it reads is the same, in the same order. Otherwise today's request, byte for byte: its newest turn's breakpoint finds the writer's last entry only within the API's 20-block lookback (about six of the deciding model's pauses), and beyond it the whole conversation was written again at every gate (one evening session: 41 writer calls, $9.24 of $11.79). Read once per session. The deploy's default is `on` |
| `FAMILIAR_JEV_OPEN_AT`, `FAMILIAR_JEV_GLANCE_AT`, `FAMILIAR_JEV_COVERED_AT`, `FAMILIAR_JEV_MID_AT` *(w13)* | `0.60`, `0.60`, `0.50`, `0.50` | The gate's rule: it opens when 1 minus P(`nothing`) and `worth_a_glance` are at or above the first two, and `covered` and `mid_thought` below the last two. Each above 0, at most 1 |

| `FAMILIAR_PAGES` *(w14)* | unset (off) | `on`: talk pages are made as talks end, and each one's card is sent; `quiet`: pages only, no card; unset or `off`: nothing is made, carded or served, and every `/pages` route answers 404 `{"reason": "off"}`, but pages made earlier still come down by themselves while the server runs. Another value stops `serve` at start. With `serve --stub` the model is `fake` unless `FAMILIAR_PAGES_MODEL` says otherwise |
| `FAMILIAR_PAGES_MODEL`, `FAMILIAR_PAGES_EFFORT` *(w14)* | `claude-opus-5-5`, `high` | The model and effort that write a page. `fake` writes a placeholder page from the heard lines with no model |
| `FAMILIAR_PAGES_PER_HOUR` *(w14)* | `6` | The ceiling: at most this many model calls in any hour (0, or 2 to 60; *(D3)* the check's `page_check` calls not counted); a page waits until two calls fit (it may need a retry). A bad value stops `serve` at start |
| `FAMILIAR_PAGES_CHECK` *(D3)* | unset (off) | `on`: before a page is composed, one model call reads whether its transcript is the talk its record names, and a page made before is checked once (D3: a page names the talk it heard, below); unset or `off`: as before. Another value stops `serve` at start. The deploy's default is `on` |
| `FAMILIAR_PAGES_HOST` *(w14)* | unset | The host's origin, `https://pages.example.org`. Unset: sharing answers 409 `no_host`. Not an `https://host[:port]` origin (plain `http` only to `127.0.0.1` or `localhost`, so the admin key never crosses a network in clear): `serve` stops at start |
| `FAMILIAR_PAGES_KEY_FILE` *(w14)* | `~/.gregorovich/familiar-pages.env` | `PAGES_ADMIN_TOKEN=...`, the Worker's admin key (0600, never in a repo); read at each share, never logged |
| `FAMILIAR_SCHEDULE` *(w14)* | `schedule.json` beside FAMILIAR_PEOPLE (read when it is there) | The conference's programme (the conference data seat's `research/schedule.json`: `{"sessions": [{id, date, start, end, kind, title, stage, slugs, hosts, url}]}`). Without one, the programme is every talk in the people file |
| `FAMILIAR_PROGRAMME` *(w16)* | unset (off) | `on` or `off` (also `1`/`0`, `yes`/`no`, `true`/`false`): every model request that can be asked about the conference carries the programme and the clock (The programme, below). Off, each request is as it was before; his day reads the schedule either way. The deploy's default is `on`. Any other value and `serve` exits 2 |
| `FAMILIAR_SCHEDULE_PHONE` *(w16)* | unset (off) | `on` or `off`, as above: `GET /schedule` serves the programme and `status` carries its version. Off, the route answers 404 and `status.schedule` is null, and a phone keeps the copy it has. The deploy's default is `on` |
| `FAMILIAR_SCHEDULE_GZIP` *(w16)* | unset (off) | `on` or `off`, as above: `GET /schedule` answers gzipped (`Content-Encoding: gzip`, `Vary: Accept-Encoding`) to a request whose `Accept-Encoding` names gzip. Off, the response is as it was before the switch. The deploy's default is `on` |
| `FAMILIAR_MYDAY_PHONE` *(w16)* | unset (off) | `on` or `off`, as above: `GET /myday` and `POST /myday` read and change his day over HTTP (The programme, below). Off, both answer 404; the `myday` message works either way. The deploy's default is `on` |
| `FAMILIAR_TALK_SIGNAL` *(w16)* | unset (off) | `on`: while a session is live and on the record, each talk of the programme (anything to go to but check-in, a break and a social, named speaker or not, and a meal with nobody named: a meal with a named speaker is a lunch or dinner talk and gets its card) gets one `notice` card when it starts (or as soon after as the session is live and on the record, while the talk is on; once a talk, a revived session included): text `Scheduled now · 6:30 PM · <stage> · <title> · <speakers>` (the programme's time: the room often runs late; before Dec 5 the words were `Talk starting`, and a card kept so is still a talk's card) (an untitled session: its speakers once), and `signal` `{talk: <schedule id>, title, ends_at}`; never while off the record (it waits for his return while the talk is on), and a rating of it is not carried to the listener. The phone draws one row under a card of the current session that carries `signal`, always there so nothing moves: START while that talk is on or under 5 minutes over, END on the card of the talk he started (`status` `talk`) while the mode is `talk`, else the words TALK OVER; none on a card of an earlier session. START sends `mode` `talk`, END `mode` `casual`, the messages it always sent, each with `talk`, that card's talk (the `mode` message, below). Only a START that names its talk starts one. *(w18)* The clock never ends talk mode (Atin, Dec 3: "I should be able to mark when a talk starts and ends"): a START holds, however long its talk runs and whatever starts after it on any stage, until his END (`mode` `casual`) or his START of another talk. 5 minutes after the end of the talk whose START is in force, as the programme has it then (a talk moved after its card takes its new end), the session sends one more `notice` card for it, on the record only (off the record it waits for his return while that START holds; the START is looked at again as the card goes out, so an END taken while it waited its turn stops it), once a talk a session (a revived session reads its cards file): text `Still in <title>? Tap END when it's over.` (an untitled session: its speakers, else its label; a talk gone from the programme: the title its card had), with that talk's `signal`, so the phone draws END under it as under its first card; a rating of it is not carried to the listener either. Nothing else changes. Talk mode that names no talk (the Menu's Spoken lines NEVER, which is also how a talk not in the programme is marked) holds the same way until he changes it, and a START made from NEVER goes back to NEVER at his END, not to `casual`. `status` carries `talk`: the schedule id of the talk whose START is in force, or null, and `mode_at`, the newest `mode` tap taken, by which the phone knows its taps were delivered (both keys are absent with the switch off). The phone reads a talk's end from its copy of the programme when it holds that talk, else from the card. His START on a talk's card is his arrival in that talk's attended record at the time he tapped, whatever was heard and however late the tap is delivered, and his END closes it (The talks he attended, below); nothing of it is written off the record. A session's first look comes 1 s after it starts, then every 5 s; a revived session takes a START in force up from its last `mode` event at once, before any message, in his attended record too. A talk is carded once a session: a session started again during a talk cards it again, since only a card of the current session has the key. No new message, no new event kind (`familiar/talk_signal.py`). The deploy's default is `on` |
| `FAMILIAR_ROOM_TALK` *(w22 T1)* | unset (off) | `offer`: the room says when a talk begins and ends, and the programme only which talk; a card offers START when it hears a talk begin and asks "Still in" when it hears the end, and the programme's clock waits while it says a talk is on. `on`: the room also switches the mode itself. `off`: the clock alone, as before. Any other value stops `serve` at start. Needs `FAMILIAR_TALK_SIGNAL` on (Day 2 (w22), T1: talk detection, below). The deploy's default is `offer` |
| `FAMILIAR_MIXER` *(w20)* | unset (off) | `on` (or `1`, `true`, `yes`): the Mixer's four `prefs` (`spacing`, `writer`, `angle`, `spoken`) are taken and kept for the session, and `status` carries `spend` (the `prefs` and `status` messages, below; `familiar/mixer.py`). `off` or unset: each of the four is logged `prefs_ignored` (reason `mixer_off`) and the rest of the message is taken, a session revived keeps none of them, and every request and `status` is as before. Any other value stops `serve` at start; the start logs `mixer` with `on`. The deploy's default is `on` |
| `FAMILIAR_TALK_ANGLE` *(w19)* | unset (off) | `on` (or `1`, `true`, `yes`): the talk angle (The talk angle, in the rules): in a talk, every card writer is told he knows the field, that a background fact is the least useful card, and to lean to an insight, an adjacent idea, a counterpoint or a question. `off` or unset: every request exactly as before. Any other value stops `serve` at start; the start logs `talk_angle` with `on`. The deploy's default is `on` |
| `FAMILIAR_THRESHOLD` *(w14)* | `on` | `off` (also `0`, `no`, `false`): no Threshold card. `familiar myday off` is the same switch, kept in `my-day.json` |
| `FAMILIAR_THRESHOLD_GAP` *(w14)* | `7200` | Seconds that must pass between two Threshold cards |
| `FAMILIAR_MET`, `FAMILIAR_PROMISES` *(w14)* | unset (off) | `on` or `off` (also `1`/`0`, `yes`/`no`, `true`/`false`): minted cards for people met, and promises (below). Any other value stops `serve` at start. The deploy's default is `on` for both |
| `FAMILIAR_NOTES` *(w21)* | unset (off) | `on` or `off` (also `1`/`0`, `yes`/`no`, `true`/`false`): notes on people (Notes on people, below). Off: a `note` message is logged `note_ignored` and answered with nothing (the link stays open), a typed note goes to the agent as any line, cards carry no `notes`, no request carries a notes block, and `GET /people` and `GET /people/<slug>/notes` answer 404 `{"reason": "off"}`; `familiar note` works either way. Any other value stops `serve` at start; the start logs `notes` with `on`. The deploy's default is `on` |
| `FAMILIAR_OPUS` *(w16)* | unset (on) | `off` (or `0`, `false`): every phone is answered `codec` `pcm` and sends PCM, as the 0.8 app does, from its next start or resume. Anything else, or unset, takes Opus frames from a phone that asks, where libopus loads. The deploy's default is `on` |
| `FAMILIAR_LEDGER_MODEL`, `FAMILIAR_LEDGER_EFFORT` *(w14)* | `claude-opus-5-5` with `--listener live`, else `fake`; `low` | The model that reads a window of lines for introductions and promises (Opus: on the W14 probe it read every promise and who owes it right in 4 of 4 reads, at 1.7 to 2.5 s and about $0.005 to $0.015 a read; Haiku 5.5 missed or reversed one in 2 of 4); `fake` reads with no model (`I'm <Name>. I <does>.` and `I'll send you ...`, for tests and `--stub`, which always uses it) |
| `FAMILIAR_SELF` *(w14)* | `Atin` | Atin's own names, comma separated: never minted, never the other party |
| `FAMILIAR_DRAFT_MODEL` *(w14)* | `claude-opus-5-5` | The model that writes a promise's draft email (`familiar promises --drafts`); `template` writes it with no model, and so does a model that fails |
| `FAMILIAR_DRAFT_COMMAND` *(w14)* | unset | The command `familiar promises --push` hands each draft to (any tool that saves a draft and never sends; contract in `familiar/promises.py`). Unset: off, each draft is written as a text file to `$FAMILIAR_HOME/promises-outbox/` |
| `FAMILIAR_DIGEST` *(w18)* | unset (off) | `on` or `off` (also `1`/`0`, `yes`/`no`, `true`/`false`): the conversation digest (The conversation digest, below). Any other value stops `serve` at start. Needs `--listener live` or `fake`. The deploy's default is `on` |
| `FAMILIAR_DIGEST_EVERY` *(w18)* | `90` | Minutes of wall time between a live session's digests (a number above 0; anything else stops `serve` at start) |
| `FAMILIAR_DIGEST_MODEL`, `FAMILIAR_DIGEST_EFFORT` *(w18)* | `claude-opus-5-5` with `--listener live`, else `fake`; `medium` | The model that writes a digest; `fake` writes one with no model (one conversation of every line; `I'm <Name>` names a person, `I'll ...` a follow-up of his), for tests and `--stub`, which always uses it |
| `FAMILIAR_DIGEST_DEADLINE` *(w18)* | `300` | Seconds a digest's request may take; a slower one fails, is logged, and is tried again |

*(w14)* The ledger reads its card times and days from `familiar/clock.py` (FAMILIAR_CLOCK, W14 Day's section): a check
sets it to a Friday afternoon and knows each card's time in advance.

`FAMILIAR_CANON_PUBLIC` is gone *(w2)*; a value set for it is ignored.

- Every time written anywhere (files, messages, screens, digests) is local time, ISO 8601 with its UTC offset:
  `2026-11-15T17:40:12.345-08:00`.

## CLI

```
familiar serve [--host ADDR]... [--port 8790] [--ready-file F] [--tls-cert C --tls-key K]
               [--stt whisper|fake|off|script:<ref.json>] [--listener live|fake|off] [--stub]
               [--proposal-ttl S] [--typed-proposal-ttl S] [--energy live|fake|off]
familiar replay <clip> --server <ws url> [--realtime | --speed X] [--drop P%] [--realm personal|company]
               [--agent gregorovich|phosphor] [--mode talk|casual] [--input file] [--consent-at S]
               [--pause-at S --resume-at S] [--stop-after S]
familiar listen <ref.json> --out <dir> [--speed X] [--realm personal|company] [--mode talk|casual]
               [--listener live|fake] [--people <file>]
familiar request --realm R --transcript <ref.json>               # prints the listener's request JSON; no network
familiar digest --day YYYY-MM-DD
familiar archive --day YYYY-MM-DD [--verify]
familiar archive --due [--until YYYY-MM-DD]                      # (w11) the nightly job's command
familiar archive --session <realm>/sessions/<day>/<id>           # (w18) one session, verified (FAMILIAR_ARCHIVE_LIVE)
familiar pages [list | due | make <record path or id> [--model M] [--again] | share <id> | down <id> | seen <id> [--changes N] | sweep]  # (w14)
familiar afterglow on|off|status                                  # (w14) the afterglow switch, read every second
familiar afterglow kept --day YYYY-MM-DD [--realm R]             # (w14) the day's kept afterglows, as JSON
familiar afterglow cut <session id or folder>                    # (w14) a recorded session's conversations; no model
familiar feedback [--since DATE] [--json]                        # (w12) every feedback item, newest first
familiar marks [--since DATE] [--json]                           # (w12) every mark ("mark that"), newest first
familiar sessions [--json]                                       # (w12) every session not finally stopped, its state
familiar stop <session_id> [--port N]                            # (w12) this machine's server ends a session
familiar myday [--json] [show|programme|pick|drop|add|clear|threshold|on|off|change] ...  # (w14) his day
familiar promises [--day YYYY-MM-DD] [--realm R] [--json]       # (w14) every promise, oldest first
familiar promises --drafts [--day D] [--json]                    # (w14) a draft for each promise without one (Atlas)
familiar promises --push [--dry-run] [--command CMD] [--to ADDR] # (w14) drafts on stdin to the draft command
familiar promises --mark KEY=DRAFT_ID ...                        # (w14) a draft is saved: never saved twice
familiar met [--day YYYY-MM-DD] [--realm R] [--json]             # (w14) everyone met, oldest first
familiar met add "<name>" [--note T] [--by AGENT] [--at TIME] [--realm R] [--stranger]  # (w14) someone met, by hand
familiar conversations [<session id or folder>|latest] [--write] [--json]  # (w18) a session's digests; --write: one now
scripts/met-add "<name>" [...]                                   # (w14) the same on Atlas's deployed app, over ssh
familiar note add "<name or slug>" "<text>" [--realm R] [--new]  # (w21) a note on someone, met or not
familiar note list ["<name or slug>"] [--realm R] [--json]       # (w21) every note standing, newest first
familiar note rm <id> [--realm R]                                # (w21) take a note back (never a file- note)
scripts/note add|list|rm [...]                                   # (w21) the same on Atlas's deployed app, over ssh
scripts/promise-drafts [--day D] [--dry-run]                     # (w14) all three, on the operator's word; never sends
familiar rehearse <clip>                                         # the top command: runs checks/s9_rehearse.py
familiar leave [--session ID|latest] [--with NAME] [--minutes N] [--tz ZONE]  # (w14) the leave line, as POST /leave answers it
scripts/deploy [--ref REF] [--root DIR] [--port N] [--status | --stop] [--force]   # (w2) from any checkout, on Hyperion or on Atlas
```

- *(w2)* `--canon` is gone from `replay`, `listen` and `request`: every session uses its agent's canon. `replay
  --canon private` is still accepted and changes nothing; any other value exits 2 (`canon_refused`). `familiar canon
  public` is gone (exit 2).
- `serve --port 0` binds a free port. `--ready-file` receives one JSON object once the server accepts connections
  and, *(w2)* with `--stt whisper`, has loaded and warmed the model: `{"url": "http(s)://host:port", "ws":
  "ws(s)://host:port/ws", "pid": n, "warm_s": s}` (`warm_s`: seconds spent loading and warming speech-to-text before
  ready; 0 when there is nothing to warm). The server stops cleanly on SIGTERM, finalizing open sessions. *(w12)* It
  first stops taking connections (its port closes, and a WebSocket upgrade on a link made before is refused 503), then
  closes its links and finalizes: a phone back in that window reaches the next server, never a session being finalized
  (review of 3ab36e0).
- *(w2)* `scripts/deploy` deploys REF (default `origin/main`) of the checkout holding the script: `git archive` into
  `<root>/app-<sha>` on Atlas, then `uv sync --frozen`. It then writes `<root>/serve.sh` and `<root>/current`, and only
  then stops, by PID, the processes named in `<root>/serve.pid` (uv) and `<root>/server.pid` (the server). It then
  starts `serve.sh`: `familiar serve` on PORT (default 8795) with the tailnet TLS, and `FAMILIAR_HOME` the deploy's
  own when set, else `~/.familiar`, and `FAMILIAR_PEOPLE` the deploy's own when set, else
  `~/familiar-fixtures/people/people.json` (the conference file and its photos, copied there), and the listener on
  `FAMILIAR_MODEL` `claude-haiku-5-5` at `FAMILIAR_EFFORT` `medium`, *(w8)* answers to typed lines by
  `FAMILIAR_ANSWER_BY` `compose`, unless the deploy's own are set (Atin, Nov 30:
  Haiku listens; Fable at every pause cost about $0.03 a request). It exits 0 once the server is ready (warm included), GET / serves the panel and
  /ws answers a `watch`. A ref that does not resolve or does not sync exits non-zero and leaves the running app as it
  was. DIR is a path on Atlas (default `~/familiar`). `--status` prints one JSON object: `ref` (as given), `sha`,
  `pid` (server.pid, null when stopped), `port`, `url` (`https://atlas.example.ts.net:<port>/`),
  `started_at` (local, with offset), `healthy`. `--stop` stops those two processes by PID and frees the port; nothing
  else is touched.
- *(audit T3)* **A deploy or `--stop` never cuts a session.** While `familiar sessions` would list a session (open,
  paused, its phone away, asked to end, or closed by the server and reopening when its phone returns) under the
  `FAMILIAR_HOME` of the root's deployed server (`deploy.json` `home`, else `~/.familiar`, never the caller's
  `FAMILIAR_HOME`) or, in addition, the one the call names, both exit 7 once the ref is synced and before anything
  running is touched (the keeper, `serve.sh`, `current`, the server), naming each session with its state, start and
  last audio, and, for the sessions closed by the server alone, `familiar stop <id>` to end one a person knows is over;
  nothing is changed. `--force` goes ahead and
  names them on stderr; a `--remote` call (`python3 -c <deploy> --remote <params>`, as a wrapper on Atlas runs it)
  forces with `"force": true` in its params and is refused without it. The reader is the deploy's own (standard
  library on Atlas), held to `familiar sessions`' answer by `tests/test_audit_guards.py`.
- *(w6)* **The keeper.** Every deploy, once its server is verified and in the same motion, installs the root's
  keeper: the deploying `scripts/deploy` itself, copied to `<root>/keeper.py` (sha256 checked) and run by a launchd
  agent as `/opt/homebrew/bin/python3 -B <root>/keeper.py --keep <root>` (`ProcessType` `Interactive`, never
  `Background`; kept alive while keeper.py exists). When `server.pid` names no live `familiar serve` process of the
  root's (a crash, a kill, a reboot), the keeper takes the root's lock within 3 s, points `current` back at the app
  `deploy.json` names (a deploy cut off mid-way may have left it on an unverified one), starts `serve.sh` with the last
  deploy's port, `FAMILIAR_HOME` and `FAMILIAR_*` settings (`deploy.json` `env`; names that read like a secret are
  never recorded) in a session of its own, and writes the new `server.pid`: with Whisper warming the server is back in
  about 10 to 30 s. It never stops a live server, adopts a listener on the port whose command names the root, and
  retries a failed start after 10 s, doubling to 10 min (cleared once a server is up). The lock is
  `<root>/.deploy.lock`, whose `owner.json` names `deploy`, `stop` or `keeper`, a PID and the time; a live holder keeps
  it however long it runs; it is abandoned when taken before the boot, when its PID is gone or names a process started
  after it, or, without an owner file (a deploy from before the keeper), at 15 min; an abandoned lock is moved aside
  and taken again. The keeper acts only while it holds the lock, so never during a deploy, a stop or a rollback; a
  deploy or `--stop` that finds the keeper restarting waits for it (up to 480 s). A SIGTERM to the keeper takes effect
  between its looks. Events go to `<root>/keeper.log` (JSON lines: `started`, `restarting`, `restarted`,
  `restart_failed`, `repointed`, `adopted`, `port_held`, `stopped` among them), its heartbeat to `<root>/keeper.json`
  every 15 s. The default root's agent is `ai.stage11.familiar` in `~/Library/LaunchAgents`, loaded at login (a
  login helper of your own may load it again when macOS skips it as `disallowed`); any other root's agent is
  `<root>/keeper.plist`, loaded by path, so a scratch deploy never outlives a reboot. A named launcher recorded
  for the label in FAMILIAR_LAUNCHER_MANIFEST (optional: a JSON file of `{label: {launcher, command}}`, so Login Items
  lists the job by its own name) is kept while it execs exactly the keeper's command. `--status` adds `keeper`: `label`,
  `plist`, `installed`, `persistent`, `named`, `loaded`, `pid`, `alive` (launchd's PID, with a heartbeat under 60 s
  old), `digest` (keeper.py), `running_digest`, `current`, `state`, `restarts`, `last_restart`. `--stop` takes the
  lock, boots the agent out (exit 6 if launchd keeps it loaded) and removes its plist, then stops the server. A deploy
  whose server is serving but whose keeper does not report its digest within 120 s exits 6. Alongside: the app is
  synced into and run from its own `.venv` whatever the caller's `UV_PROJECT_ENVIRONMENT` or `VIRTUAL_ENV`; `serve.sh`
  writes to `serve.log`, not the deploy's output; any failure while starting or verifying rolls back; a listener of
  the root's whose `server.pid` was lost is stopped as the old server.
- *(w11)* **The nightly archive.** Every deploy, after the keeper, installs a second launchd agent that runs
  `/opt/homebrew/bin/python3 -B <root>/keeper.py --archive <root>` at 03:30 Atlas time (`StartCalendarInterval`; never
  at load, so a deploy or a login starts no copy; a night Atlas sleeps through runs on waking, one it is off for is
  caught up by the next). It runs the app `deploy.json` names (`<root>/app-<sha>/.venv/bin/python -m familiar archive
  --due`) with the deploy's `FAMILIAR_HOME` and `FAMILIAR_*` settings and no other `FAMILIAR_*`, the default root
  adding `FAMILIAR_ARCHIVE_DEST` and `FAMILIAR_ARCHIVE_SUDO` defaults. Each run is a JSON line in `<root>/archive.log`
  (`at`, `finished_at`, `took_s`, `ok`, `exit`, `sha`, `dest`, `result` (the command's summary), `error` (its stderr's
  tail, or why it could not start), `interrupted` (a SIGTERM: a `--stop`, a reload, a logout)); `<root>/archive.json`
  holds `last` and `last_ok`. A deploy never reloads the agent while it is copying (its new plist waits for the next
  deploy).
  The default root's agent is `ai.stage11.familiar.archive` in `~/Library/LaunchAgents`; any other root's is
  `<root>/archive.plist`. `--status` adds `archive`: `label`, `plist`, `installed`, `loaded`, `at` (`03:30`), `dest`,
  `last`, `last_ok_at`, `overdue` (no good run for 36 h, counted from the agent's install when there has been none).
  `--stop` boots it out and removes its plist with the keeper's.
- *(w18)* **The copies at each stop.** `serve.sh` turns FAMILIAR_ARCHIVE_LIVE on, and every start of the default root's
  server (a deploy's, a keeper's restart) gives it the nightly run's `FAMILIAR_ARCHIVE_DEST` and `FAMILIAR_ARCHIVE_SUDO`
  defaults unless the deploy named its own, so it copies each session at its stop and every 90 minutes while open; a
  scratch root's server has no destination and copies nothing. Its lines are `archive_live` in `serve.log`.
- `--stt fake` emits one transcript line (`"fake words <n>"`) per 2 s of stored audio; `--stt off` emits none.
  *(w2)* `--stt script:<ref.json>` emits the reference transcript's turns (`{"turns": [{"start","end","text"}]}`) on
  **session time**: seconds of stored audio plus wall seconds spent off the record (clip time, for a producer that
  streams in real time and skips what it does not record). Each turn is one final line, emitted once session time
  reaches its `end`, with `audio_start`/`audio_end` equal to its `start`/`end` less the off-the-record seconds before
  it. A turn that overlaps an off-the-record span at all (starts, ends or spans it) is never emitted: its words
  cannot be split, and nothing said off the record is kept.
- *(w14)* `--energy` (default `$FAMILIAR_ENERGY`, else `off`; another value stops `serve`): `live` reads the room's energy with `FAMILIAR_ENERGY_MODEL` (below, "The room's
  energy"); `fake` makes no network call (the level from the words a minute, the word from the level); `off` reads
  none, and `status.energy` is `unavailable`. The deploy's default is `$FAMILIAR_ENERGY`, else its listener mode, so a
  fake-listener deploy reads fake energy.
- `--listener fake` makes no network call. It records a request row (below) at every trigger and, counting triggers
  from 1: on every third it returns a `comment` card (`"fake card <n>"`); otherwise, *(w2)* on every fourth it
  returns a proposal to speak (`"fake proposal <n>"`), in either mode (*(Dec 5)* the server shows it as a `comment`
  card with `would_say: true`, never as a `proposal`). `--listener off` makes no request. `--stub` is the S0 stub server: the whole protocol with fake STT and fake
  listener and no other dependency. *(w13)* With `FAMILIAR_FAKE_ANSWER=1` the fake answers every `say` instead, as
  that trigger's reply: an `answer` card, `fake answer: <the line's first 8 words>`, that settles the line (so it
  carries the line's `ref`); without it the fake is as above. The fake answers a `more` at once, `fake more: <the
  card's first 6 words>`, with a request row of usd 0. *(w16)* With FAMILIAR_FAKE_ANSWER=1 a line that opens `Say out
  loud:` (any case) with words after the colon is answered instead by a proposal of the first 8 of those words, which
  settles the line (it carries its `ref`), as the live listener offers a line he asks to have said.
- *(w2)* `--proposal-ttl S` (default 20): seconds a proposal waits for Atin's accept before it expires; finite, above
  0 and at most 3600, else the server refuses to start.
- *(w16)* `--typed-proposal-ttl S` (default 120): the same for a proposal that answers a line he typed (its request
  carried a `say`; Atin, Dec 3: an offer he asked for on a card's page expired unseen in 20 s), with the same bounds.
  The room's own proposals keep `--proposal-ttl`. *(CO4)* Only when the session's last producer said `keep_wait`
  in its `start` or `resume` (its link down since included): after any other producer, or none (a session revived
  from disk), a typed line's proposal keeps `--proposal-ttl` too, since an older phone sends a keep it queued
  offline whenever its link returns.
- `replay` streams a clip (any ffmpeg-readable file, decoded to 16 kHz mono s16le) as a client would, prints
  progress to stderr and, last, one JSON line on stdout: `{"session_id": ..., "session_dir": ..., "reconnects": n,
  "samples_sent": n}`. `--realtime` is `--speed 1`. `--drop 10%` severs the connection for about that share of the
  stream's duration in several outages (at least three for a clip over a minute), reconnects with `resume`, and
  re-sends what the server has not acknowledged. `--pause-at/--resume-at` (clip seconds) send `ai_out`/`ai_in`;
  the clip audio between them is not sent. `--consent-at S` sends `consent` at clip second S (company sessions).
- `listen` runs the listener over a reference transcript on a simulated clock (`--speed`), with no audio and no
  server, and writes the session files below into `--out`, person cards included when `--people` (or
  `FAMILIAR_PEOPLE`) names a people file.
- *(w12)* `feedback` lists every feedback item under FAMILIAR_HOME (both realms, every session's `feedback.jsonl`),
  newest first: for each, when (its own local time), how it came (`spoken` or `typed`), its realm and session, his
  words, the lines it came from and the lines just before it. `--since` takes a local date (`2026-12-04`, from its
  start) or an ISO 8601 time; `--json` prints one row per item, as in the file, with `realm` and `session_id` added.
  It reads only; on Atlas: `cd ~/familiar/current && uv run familiar feedback`.
- *(w12)* `marks` lists every mark the same way: its time, how it came, his words, the lines of the 90 s before it,
  the line that said it, and the final lines said in the 30 s after it (by `audio_end` against the mark's `audio`;
  at most 3, read from the session's `transcript.jsonl` when listed); `--json` adds `after` to each row, `{id, at, text, source}` like `before`.
- *(w12)* `sessions` lists every session under FAMILIAR_HOME not finally stopped (both realms): open (`session.json`
  `stopped_at` null), or closed by the server after the grace period or *(w12)* at its shutdown (it reopens when its
  phone returns). Newest first
  by `started_at`: its id, realm, agent, state, `started_at`, the phone's `began_at` when its start carried one, when
  the server asked it to end (`end_asked`), and its last audio: when `audio.pcm` was last written (local time) and its
  length in seconds (samples at its `sample_rate`). The state, first that applies:
  - `closed by the server; reopens if its phone returns`: stopped with reason `producer never returned` or *(w12)*
    `server stopped` (private canon);
  - `end asked`: `end_asked` set and its phone not back to a server since (or no server holds it);
  - `finishing`: `end_asked` set, held by a server, and its phone was sent `end` (a producer attached when it was
    asked, or since: `started` or `reconnect` events): its tail is uploading after the server's End;
  - `open on disk; no server holds it`: no server holds it (a crash, or a server since restarted that no phone has
    come back to);
  - `paused`: off the record (in `events.jsonl` the last `ai_out` has no `ai_in` after it);
  - `recording`: audio written in the last 60 s;
  - `phone away`: no audio for 60 s and on the record.

  A session finally stopped is not listed: stopped by its phone, or sealed (`end_asked` set and stopped). Whether a
  server holds a session is read from the files too: a server holds an exclusive `flock` on the `audio.pcm` of each
  session it has open (only servers lock it, so only another server refuses it), and *(w12)* on its sign `hold.lock`
  beside it, a new file locked before it is renamed into place; the kernel lets both go when the process ends. The
  listing takes a shared lock on `hold.lock` alone, so a look can neither cost a server its hold nor find a held
  session unheld (review of 3ab36e0: a look's lock on `audio.pcm` made a starting server's hold fail). It reads the
  files only, so it works whether or not a server runs; `--json` prints one object per session: `session_id`,
  `realm`, `agent`, `started_at`, `began_at` (or null), `state`, `end_asked` (or null), `audio_written_at` (or null),
  `audio_s`, `live` (audio in the last 60 s), `path`. On Atlas: `cd ~/familiar/current && uv run familiar sessions`.
- *(w12)* `stop` asks the server running on this machine to end a session: `POST
  https://127.0.0.1:<port>/sessions/<session_id>/stop` (the certificate, which names the tailnet host, is not checked
  on loopback), then the same over plain HTTP, never through a proxy. The port is `--port`, else FAMILIAR_PORT, else
  8795 (the deploy's `serve.sh`; a bare `familiar serve` binds 8790). What the server does depends on the session's
  state (the stop route, below): a phone that ends when asked is sent `end` and ends the session as at its own End,
  sending all it recorded; it says which. Exit 0 when the server took it (`stopped`, `ending`, `asked`, `stopping` or
  `sealed`; for an app that cannot end when asked, it adds that what the phone had not sent stays on the phone;
  *(w12)* for `asked` it says what each app does when its phone comes back: one that ends when asked sends what it
  recorded and stops the session, the 0.7 app is told `stopped` and what it had not sent stays on it), 1 nothing to
  stop (stopping, stopped, sealed or unknown: nothing changed; *(w12)* or `held`: another server on this machine holds
  it open, and it names the port it asked), 2 no server answers, or it does not take stops (a build before w12).
- *(w14)* `myday` reads and changes his day (`$FAMILIAR_HOME/personal/my-day.json`, below); on Atlas, `cd
  ~/familiar/current && FAMILIAR_PEOPLE=~/familiar-fixtures/people/people.json uv run familiar myday ...`. `show`
  (the default; `--day`) lists his picks; `programme [--day D]` the programme with its ids, his picks starred;
  `pick <query>... [--day D] [--keep]` picks what each query names, an id (`38`), a time (`3 PM`, `15:00`: what
  starts then) or words of the speakers, title or stage (`mira`, `odalys stage 1`), exactly one item each or nothing is
  changed, and drops every pick each new one overlaps unless `--keep`; `drop <query>...` drops picks so named; `add
  "<title>" --day D --at HH:MM [--until HH:MM] [--stage S] [--keep]` adds one of his own (`own-<n>`), dropping what
  it overlaps unless `--keep`; `clear [--day D]`;
  `threshold [--at T]` prints whether a Threshold is due at T and what it would say, showing nothing; `on` and `off`
  switch the Threshold; `change "<words>"` reads words as a typed "my day" line is read (one model request). `--day`
  takes `YYYY-MM-DD`, `today` or `tomorrow` (on the server's clock, `FAMILIAR_CLOCK`, as is
  `threshold`'s default time); `--json` prints JSON.
- Exit codes: 0 done, 1 failed, 2 refused (a rule held: no realm, a canon other than private, ...).

## WebSocket `/ws`

*(K5, Atin's approval, Dec 3)* **Peers.** Before everything below, with FAMILIAR_ALLOW_PEERS set (serve.sh: his
devices' tailnet addresses), a peer that is neither loopback nor on the list is refused on the upgrade to `/ws` and on
every HTTP route (403 `peer_not_allowed`, logged `peer_refused`): another node on the tailnet never watches his room
nor sends `ai_in`, `consent` or `say`. A device of his that is refused shows in that log by its address; add it to the
list (the switches table).

*(Cross-site, Captain 2:49 PM)* **Pages from other sites.** A browser lets any page open a WebSocket to any server,
and send a "simple" POST (text/plain, form-encoded, multipart, or no body) without asking it. So, before any route:

- With FAMILIAR_ORIGIN_CHECK `on` (also `1`, `true`; serve.sh sets it on; off when unset), the upgrade to `/ws` and
  every POST are refused (403 `{reason: "foreign_origin", error}`, `Cache-Control: no-store`, logged
  `origin_refused` with the origin) when the request carries an `Origin` that is neither the server's own (scheme
  http or https, one of its own names below, on the port of the request's `Host`: the panel, his talk pages) nor one
  named in FAMILIAR_ORIGINS (comma-separated `scheme://host[:port]`, compared whole and without case).
  *(The cross-site verifier of 165ceee0)* With the check on, every request whose `Host` is none of the server's own
  names is refused first (403 `{reason: "unknown_host", error}`, logged `host_refused`; off, let in and logged
  `host_foreign`): `localhost`, `127.0.0.1`, `::1`, FAMILIAR_TAILNET_HOST (serve.sh: Atlas's tailnet name, the one its
  TLS cert holds) and FAMILIAR_HOSTS (comma-separated names, serve.sh exports it empty), without case. So a page
  whose own name was rebound to the server (DNS rebinding) reaches nothing: neither the socket nor a POST, nor a GET
  of his talk page or contact card. A curl or agent reaching Atlas by another name (`atlas`, its tailnet IP) is
  refused too: use the tailnet name, or add the name to FAMILIAR_HOSTS. An `Origin` may name any of its own names on
  the request's port, not only the `Host`'s (a page at `localhost:p` opening `127.0.0.1:p`: the same server). At
  start the server logs `names` (its own names, whether the check is on, FAMILIAR_ORIGINS), and
  `tailnet_host_unset` when FAMILIAR_TAILNET_HOST is not set. A request with no `Origin` (the iPhone
  app's URLSession, the Pixel app's OkHttp, the e2e and check clients, curl) is let in. `null` (a sandboxed frame, a
  file) and an unreadable origin are refused. Off, every request is let in as before, and one from another origin is
  logged `origin_foreign` (path, origin, remote): that log names a client to put in FAMILIAR_ORIGINS before the check
  goes on.
- **The G2 lens** (out of the conference's scope, Captain 3:03 PM) opens `/ws` from a page in the Even Hub app's
  WebView, so it sends an `Origin` that is not the server's, and with the check on it is refused (`origin_refused`).
  To let it in: deploy once with `FAMILIAR_ORIGIN_CHECK=off`, connect the lens, read its origin from the server's
  `origin_foreign` line, set `FAMILIAR_ORIGINS` to it in serve.sh (`scripts/deploy`), and deploy again with the check
  on. Never `null`: a sandboxed frame on any site sends that too.
- Whatever the switch, `POST /leave`, `/leave/shown`, `/pages/{id}/{what}` and `/myday` take a body of Content-Type
  `application/json` alone (any case, with readable parameters): anything else, or none, is 415
  `{reason: "json_only", error}`, `Cache-Control: no-store`, logged `post_refused`, and the route never runs.

Whatever the switch, every answer carries `X-Frame-Options: DENY` and `Content-Security-Policy: frame-ancestors
'none'` (added to a policy the answer already has), so no page of the server (the panel, `/compare`, a talk page) is
framed by another site's page, where a decoy over OFF THE RECORD would turn his AI back on with one click; and
`Cross-Origin-Resource-Policy: same-origin`, so a person's photo (or any other answer) is never an image or a script
for another site's page.

Without the check a page could watch his live session (every line, card and event), send what a viewer may (`ai_out`,
`ai_in`, `stop`, `say`, `react`, `mode` and the rest), `start` a session, and read or change his day (`myday`).

One socket per client. Text frames are JSON objects with a `type`. Binary frames are audio. The client that sent
`start` or `resume` is the session's **producer** (the phone): it receives every message a viewer receives, and it
alone voices a `speak`.

Client to server:

| type | fields | effect |
|---|---|---|
| `start` | `realm`, `agent` (`gregorovich`, the default when absent, or *(w2)* `phosphor`), `input`, `sample_rate` (16000); optional `canon` (`private` only), *(w2)* `mode` (`talk` default, `casual`), *(w2)* `start_id` (the producer's own id for this start attempt, 1 to 64 of `[A-Za-z0-9_-]`), *(w13)* `decide_by` (`model`, `jev`, `both`; absent: `FAMILIAR_DECIDE_BY`); *(w14)* `energy` (`true` or `false`: whether the session reads the room's energy; absent is on); *(w12)* `began_at` (the phone's own Start time, ISO 8601 with its offset; any other value is ignored, never refused); *(w12)* `accepts_end` (`true`: this producer ends the session when the server sends `end`; any other value, or none, is absent, as from the 0.7 app; kept on its connection); *(w17)* `phone` `{id, name}` (the phone that starts it: `id` stable per install, 1 to 64 of `[A-Za-z0-9_-]`; `name` a short label such as `Pixel`, trimmed, 1 to 40 characters; other fields dropped; any other value is `bad_message`; absent is the iPhone, `{"id": "iphone", "name": "iPhone"}`, as from the 0.8 app; kept in `session.json` and the `started` event when given; a `resume` names none); *(w17)* `ended` (`true` or `false`, any other value `bad_message`: `true` for a recording already ended on the phone, whose start opens it only to send its audio and `stop`; kept in `session.json`); *(w16, CO4)* `keep_wait` (seconds, a number above 0 and at most 3600: this producer takes back a keep it could not send after that long; any other value, or none, is absent, as from 0.8 (5) and before; kept on its connection) | Opens a session. Answer: `started` `{session_id, realm, agent, canon, mode, next_sample: 0}`. *(w2)* A repeated `start` with a `start_id` the server already opened a session for reattaches that session (as `resume` does) and answers `started` with its `session_id` and current `next_sample`; never a second session. *(w13)* `started` also carries `decide_by`, who decides (`model` when the server cannot use Jev); for a session that has already stopped, what its start asked for. *(w12)* `began_at` is kept in `session.json` and the `started` event. *(w12)* A repeated `start` for a session the server asked to end is answered `started`, then at once `end` (or, without `accepts_end`, `stopped` with the reason), as `resume` is. *(w12)* One that comes while its session is being finalized waits for it, as a `resume` does (below), and is answered `started` where a `resume` is answered `resumed`. *(w16)* `codec` (`opus`: the producer would send its audio frames as Opus; any other value, or none, as from the 0.8 app, is PCM): `started` carries `codec`, `opus` when the server takes Opus frames on this connection (asked for, and the server can decode them), else `pcm`, and the producer's frames on this connection follow it. *(w17)* With FAMILIAR_ONE_PHONE on, a new `start` (not a repeated `start_id`, nor `ended: true`) while another phone's session records is refused `phone_busy` (One phone at a time, in the rules). |
| `resume` | `session_id`; *(w12)* `accepts_end` (as in `start`); *(w17)* `ended` (as in `start`: `true` is kept in `session.json`); *(w16)* `keep_wait` (as in `start`) | Reattaches after a dropout. Answer: `resumed` `{session_id, next_sample, paused_spans}` (*(w2)* `paused_spans`: below). *(w2)* A session finalized because its producer never returned within the grace period reopens on its producer's `resume`: `resumed` with `next_sample`, the tail is taken, and the producer's `stop` finalizes it again. *(w14)* Every card is held for the producer until the producer reports it `rendered` (a viewer's `rendered` does not count): each producer that attaches (`resume`, or a repeated `start`) is sent every card still held, same id, once per attach and in the order made, before the open proposals and `status`, so a card made while the phone was away, or sent into a link that died unseen, reaches it. At most the newest 50, none made over 2 hours before; a revived session holds none from before. A held `day` card goes only while the part of the day it was shown in lasts (the day and part of the day of its `day.at`, on the conference's clock, are now's; W14 Day, Dec 3): last night's Threshold is not sent beside the morning's. *(w12)* A session the server asked to end (`end_asked`; One session at a time, below): its producer with `accepts_end` is answered `resumed`, then at once `end`, before anything else (held cards, proposals, `status`), on every reattach until its `stop`; one stopped since (sealed) is reopened for it first, as a grace-closed one is. A producer without `accepts_end` is answered `resumed`, then `stopped` `{session_id, reason}`: a live session is finalized, a stopped one is never reopened, and what it had not sent stays on the phone. *(w12)* One whose phone already stopped it after `end` (its `stopped` event has `by` `producer`; its `stopped` was lost) is answered `resumed`, then `stopped` with the reason, and never reopened: it has nothing left to send. *(w12)* A `resume` that comes while its session is being finalized (the grace period ran out, or a stop is under way) is answered only once the session's files are written, then as for a session stopped on disk: one closed after the grace period reopens and takes the tail; one asked to end reopens for a producer with `accepts_end` and is sent `end`; any other is answered `resumed`, then `stopped`. Attached during the finalize, its audio was dropped and it was then told `stopped` (review of 3ab36e0; on main before w12 too). After 60 s, or when the server is stopping, its link is closed instead (1013, or 1001) and it tries again. *(w16)* `codec` as in `start`; `resumed` carries `codec` as `started` does. |
| `watch` | `session_id` or `"latest"` | A viewer (the web panel, a lens): receives every message of that session from its start. *(viewer reattach)* When a phone takes a session up again from disk (reopened after a restart or the grace period, or revived), every viewer of `latest` that is on no live session (shown a session from disk, or left on one as it stopped) follows it live, as if it had just sent `watch latest`: the replay and `status`, then the session's `reconnect`. A viewer of one session by its id, or on a live session, is not moved. |
| `consent` | `note` (optional) | Event `consent`. Company sessions take no audio before it. |
| `ai_out` / `ai_in` | *(w15)* `ai_out` optional, for his LEAVE on a no-AIs card: `reason` (`no_ais`), `by` (what raised the card: `phone` `server` `schedule`; else `tap`), `heard` (the words, at most 80 characters), `at` (when the request was made, local with offset) | Off the record / back on the record: stops / restarts taking audio and making requests. Events `ai_out` / `ai_in`. *(w15)* An `ai_out` is never refused: an unknown `reason` goes out without one, an unknown `by` is `tap`, an `at` later than a minute from now is dropped. *(w15, the Captain's fix 2)* `heard` is never kept (stored, logged, echoed or put in an event) when the request was made off the record: its `at` (else now) inside a span the server knows (any `ai_out` to its `ai_in` in the session's events, one still open included, or a viewer's pause), widened by 1 s before it and 10 s after it, since a request's `at` is when its words were final; *(the verification of 09eea77a, item 2)* an `at` sent but not usable (unreadable, with no offset, or over a minute ahead) drops `heard` too, never checked against now; the `ai_out` is honoured all the same. *(item 3)* His LEAVE (the producer's `ai_out` with `reason` `no_ais`) that lands while the session is already off with no reason (a viewer's plain pause) is never lost: the session takes the reason and records it as an `ai_out` event of its own, with the LEAVE's fields; the stretch off the record still runs from the first `ai_out`. So does a LEAVE tapped offline and kept, sent after the phone's `resume` (also into a session reopened after the grace period). Once out for `no_ais`, another `ai_out` (a second copy of the LEAVE, or a plain one) changes nothing: the reason is never dropped but by his `ai_in`. *(fix 5)* While the session is out for `no_ais`, an `ai_in` from any client but its producer is ignored (no event, no change): coming back is his tap. |
| `no_ais_stay` *(w15)* | `by`, `heard`, `at`, as LEAVE's `ai_out`; *(R7 offline)* `samples`, what the phone had recorded at his tap (each optional) | His STAY on a no-AIs card: event `no_ais_stay` `{by, heard, requested_at, talk, samples}` *(review of 49b7993: `samples`, stored before it; R7 offline: with `by` `phone`, the phone's `samples` when larger)*; the record's state does not change. It answers every ask the server holds (they are not sent again), and *(review R7)* with `by` `phone` the transcript's hearing of that request is not asked again ("The conference's rules", His answer). The phone sends it at once, ahead of the audio it has not yet sent, so its `samples` says where his tap was in that backlog. Never refused: what it cannot read is left out. *(the Captain's fix 2)* Its `heard` is not kept when the request was made off the record, as for LEAVE's `ai_out`. |
| `badge` *(w15)* | `agents` (a list of `gregorovich` `phosphor`), `shown` (bool) | The day's first Start: Atin confirms the agents' badges are showing (`shown: false`: no badge is needed where he is). Event `badge` `{agents, shown}`. |
| `mode` *(w2)* | `mode` (`talk`, `casual`); *(w16)* optional `talk`, `at` | Switches the session's mode. Event `mode` `{mode}`. *(w16, `FAMILIAR_TALK_SIGNAL`)* `talk`: the schedule id of the card whose START or END key sent it (its `signal.talk`; none from the Menu). `at`: when he tapped, the phone's own time (ISO 8601 with its offset, at most 40 characters), on every `mode` message the phone sends. The server keeps the newest one its producer sent as `status` `mode_at` and sends a `status` for every such tap, whatever it changed: the phone takes a waiting tap as delivered only from a `status` whose `mode_at` is that tap's time (that tap and those before it), never from the mode a report names, since a report made before the tap can name the same mode. An `at` the session took already (its last 64 taps; a revived session knows those of its `mode` events) is that tap sent again, in whatever order: nothing changes, a `status` answers, and its `mode_at` is still the newest tap taken. Its time, when it has an offset and is not over a minute ahead (else, and when it is after now, now), is when his START and END happened in his records. `talk` with `talk` naming a talk this session carded that is still on, or under 5 minutes over (as long as its card offers START), is his START for it: the event adds `talk` and `until` (that talk's scheduled end; *(w18)* the clock never ends a START, and 5 minutes after that end the "Still in" card asks), `status` carries it as `talk`, and his attended record of that talk gets a visit from his tap (The talks he attended, below). *(w18)* One tapped in time that lands when that talk is already over (the phone was away) is taken as any START (talk mode, that talk in force: the clock would not have ended it), and his record's visit is written whole, from his tap to the talk's end. However late such a START lands (hours, after a long offline stretch), talk mode goes on when it arrives and the "Still in" card follows at once (the clock's next look, within 5 s), on the record (ruled Dec 4, on the verifier's review of 63f9cf40). `talk` naming a talk no START can name now changes nothing. `talk` without `talk` is the Menu's Spoken lines NEVER: it holds until he changes it, whatever talk is on, and the clock never ends it. `casual` is his END when a talk was started, or when `talk` names the talk he is found in: its visit ends at his tap, and the event adds `talk`. When he was in NEVER as he started that talk (the START's event says `never` true), his END returns him to NEVER, not to `casual`: the mode stays `talk` with no talk started, the event is `mode` `{mode: talk, ended: <that talk>}`, and the `status` reads `mode` `talk`, `talk` null. *(w22 T1)* Not with `FAMILIAR_ROOM_TALK` `offer` or `on`: one END always returns him to `casual` (Day 2 (w22), T1, "One END"). An END that names a talk whose START is not in force (he started another talk since, or chose NEVER since) changes no mode and writes no event: it ends his visit in that talk at his tap, one already closed at the talk's end included. The same mode sent again changes nothing unless it starts another carded talk (`talk` mode stays, the START moves to that talk: an event and a `status`), ends the talk he is found in, or is `talk` that names no talk while a START is in force (NEVER chosen in the Menu during a talk he started: the START is no longer in force, an event `mode` `{mode}` and a `status` with `talk` null; his attended visit goes on). The event carries the tap's `at` as `tapped_at`, and, in a session from before w18, `by` `clock` when the clock moved his START to the next talk on the same stage (*(w18)* the clock moves no START now). A `talk` that is not a string of 1 to 200 characters is ignored, never refused; so is an `at` that is not a string of 1 to 40 |
| `say` | `text`; *(w13)* optional `ref` (the client's own id for this line, 1 to 64 of `[A-Za-z0-9_-]`) and `about` (the card he typed it on: `{id, kind, text}`, `id` a string of 1 to 64 characters, `kind` and `text` strings that may be empty, `text` trimmed and at most 2,000 characters; other fields are dropped); *(d3, 5b)* optional `sample` (its place: the recording's length in samples when he typed it, which the phone's own barrier for it is; a value that is not a non-negative integer is ignored) | Atin types to the agent; the next listener request carries it. *(w8)* It is always answered, or he is told why not (below). *(w13)* Event `say` `{text}`, with `ref` and `about` when given *(and (d3; Astra on 9ea22921, item 2) `sample`, the place a strike reads it by)*. With `about`, the listener's user turn follows the line with a note naming that card's kind and text as what he asks about (never the system prompt). A bad `ref` or `about` is `bad_message`. The same `ref` again in that session (a client resends what was not answered before its link dropped) is never asked again: that client alone is sent the `say` event recorded for it and, once the line is settled, the card, proposal or notice that settled it. The refs are read back from `events.jsonl` and the settled ones from `cards.jsonl` and `proposals.jsonl`, so this holds across a server restart. *(d3; Astra on f5fcb1bc, item 3)* A `ref` a strike took (its `strike` event's `refs`) sent again (a phone that missed the strike sends its unanswered lines on its next link, before the `strike` event it is sent again then) is taken nowhere: no event, nothing asked, nothing sent back (logged `strike_dropped`, source `say`); the `strike` event that follows takes it off the phone's queue. Read back from the `strike` events, across a restart too. *(w13)* While its answer is still on its way (its request under way or queued, held off the record, waiting in the Desk or read about his day, or its notice owed) the event alone is sent. One that nothing answers any longer (a server restart lost its request) is settled then by a `notice` carrying its `ref`, reason `lost` ("the server lost it"), sent to every client and kept in `cards.jsonl` as every notice is, so a later resend gets that notice; off the record it is owed, as every notice is. With `--listener off` a line to the agent stays unanswered, as before. *(w12)* A line to the app (an app question, a feedback item, or the words a key said alone waited for) is his to the app instead: no request of the agent's carries it, and its `say` event has `to` `app`. *(w13)* Whatever is made of such a line sent with a `ref` (the `help` answer, the `feedback` or `mark` card, or the notice that it got none) carries that `ref`, as a card that settles a typed line does; an app question typed in two lines ("App question." then the question), each with its `ref`, is settled by one answer or notice carrying both (`ref` the second's, `refs` both, in order); so is a question he typed to the agent and then called an app question ("How do I end?" then "App question.", w13): the app's answer or notice carries both refs, and the agent's answer to it, if one still comes, carries neither *(w14)* A "my day" line (below) is one of them: *(w13)* its `day` card, the card that refuses it at a stop, and its notice (a company session's, one owed at a stop, or a failed read's) each carry its `ref` |
| `decide` *(w13)* | `by` (`model`, `jev`, `both`) | Who decides from now on, from the next line heard; taken from the producer or a viewer. The listener answers what is in force (`model` when Jev cannot be used): event `decide` `{by}` with that, then `status`. The value last asked for changes nothing. Any other `by` is `decide_invalid`. |
| `prefs` *(w18)* | `cards` (`fewer`, `normal`, `more`); *(w19)* `deep` (`off`, `fewer`, `normal`, `more`); *(w20, FAMILIAR_MIXER on)* `spacing` (`240`, `90`, `40`, integer seconds), `writer` (`opus`, `haiku`), `angle` (`{facts, insight, disagree}`: integers 0 to 100 that sum to 100), `spoken` (`ask`, `never`); each optional | His settings, sent at connect and on change, before or after `start` and `resume`; never answered. Taken from the session's producer (one sent before its `start` or `resume` is kept on the connection and taken when it becomes one): kept in `session.json` as `cards` *(w19)* and `deep`, so a resume, a reconnect and a revived session keep them, and event `prefs` with those that changed (`{cards}`, `{deep}` or both) when one changes. Each is taken on its own: a missing or unknown one leaves that one as it is (an unknown one is logged `prefs_ignored`), and the other is taken. A viewer's, one with none known, or one for no live session changes nothing (logged `prefs_ignored`). `cards`, How many, tunes the room's quick listener alone: `normal` is the listener as before; `more` lets a card follow the last after 40 s (90), asks the deciding model after 10 s of speech at a pause (15) or 30 s without one (45), and tells it in the turn that he asked for more; `fewer` holds 4 minutes between cards and tells it he asked for fewer. *(w19)* `deep`, Deeper cards (Atin, Dec 4 morning: "some mechanism for dialing up or down the stronger cards would be useful"), is the deeper look's own dial and the only thing that moves it (The deeper look, in the rules): `off` begins no look and closes one under way, its card never shown; `fewer`, `normal` and `more` set how often a look comes. A session that was never sent one (today's 0.8 (10) sends none) is `normal`. Until w19, `cards` `fewer` made the deeper look half as frequent and `more` twice. *(w20)* The Mixer's four (Atin, Dec 4, 1:01 PM: "Mixer, definitely mixer"; `familiar/mixer.py`), with FAMILIAR_MIXER on (off, each is logged `prefs_ignored` with reason `mixer_off` and the rest is taken), each kept in `session.json` under its own name and in the `prefs` event when it changes, as `cards` is; a value not taken (a `spacing` not one of the three or not an integer, an `angle` whose three do not sum to 100 or that holds any other key) is logged `prefs_ignored` and the rest is taken. `spacing`, Card spacing: the least time between two cards of the room's listener (its `card_gap`, which the gate keeps too: an open inside it waits), in place of the one `cards` implies (`fewer` 240, `normal` 90, `more` 40); `cards`' other rules hold. Never sent, the gap follows `cards` as before. `writer`, the Writer: the composer's model for the session, which writes at the gate, lines to say and typed answers (and with them MORE and the app's answers): `opus` is Claude Opus 5.5 at FAMILIAR_COMPOSE_EFFORT, `haiku` Claude Haiku 5.5 (`claude-haiku-5-5`) at the deciding model's effort (FAMILIAR_EFFORT); a request under way keeps the one it began with, and every call's `requests.jsonl` row names its model and is priced as it (a gate's `decisions.jsonl` row too, and the new writer's cache mark starts empty however the old call ends). Every writer the session has used is told when he goes off the record, a LEAVE included, so a call begun on one his switch replaced never tries again off the record. Never sent: FAMILIAR_COMPOSE_MODEL, as before. `angle`, Angle in talks: his mix, in talk mode only and where the talk angle goes (FAMILIAR_TALK_ANGLE on): one line after the room listener's talk-mode note, the deeper look's talk-mode ask and the talk card's angle, in the same newest, uncached part of the user turn (never a canon's system prompt), naming the three shares and what each is (facts he likely does not have, never background he knows; insight, an adjacent idea or a sharp question; a counterpoint or the other side), and that the mix holds where the words above differ; the gate's writer's talk line then points to the mix. It names no talk or person, so a card under the Chatham House rule stays as it is, and the line after a talk is unchanged. Never sent: the talk angle's words as before. `spoken`, Spoken lines: `never` offers no line to say, whatever the mode, and asks no composer for one: a line the deciding model offers closes at once, unsent (`proposal_closed` `spoken_never`, `done` `held` `spoken_never`), lines open when it comes close the same way, speech accepted and owed is cancelled, and a typed line's offer shows as an `answer` card, as in talk mode; the mode is not touched. `ask` is as before. Until w20 the phone sent `mode` `talk` for Spoken lines NEVER. Phone side (the Menu's NEW CARDS, How many; Atin, Dec 3: "I want to be able to turn up the amount of cards I get"): the producer sends it on every link, first of what it has to send once that link's first `status` has come, and again at once whenever he changes it (one at most waits to go, the newest); a link of a session already ended sends none. A server before w18 answers `error` `bad_message` ("unknown message type 'prefs'", no `ref`) on the same connection, which stays open, and the session goes on; the phone acts on nothing in that error |
| `rendered` | `id` | A viewer reports it has drawn message `id` (a transcript line, a card or a proposal). *(w14)* From the producer, a night card's render is when it counts as shown (Night cards). |
| `react` | `id`, `verdict` (`keep` `dismiss`; *(w5)* `stop`, `wrong_time` `decent` `not_great` `miss` `too_technical` `too_basic`; *(w6)* `like` `excellent` `right_time` `new_to_me` `right_level` `useful`, `dislike`), `via` (optional: `phone` `g2` `ray-ban` `band` `ring`), *(w7)* `ref` (optional: the client's own id for this react, 1 to 64 of `[A-Za-z0-9_-]`) | Atin keeps or dismisses card or proposal `id`; *(w5)* rates a card, person card, proposal or spoken line (a `speak`'s id is its proposal's) with one of the six ratings, or stops a line while it is spoken (`stop`). Event `react` `{target_id, verdict, via}`; the listener's next request carries it. On a proposal, `keep` is the accept (below) and `dismiss` closes it; *(w5)* no other verdict changes a proposal. Any other verdict is `bad_message`. A `react` is taken from any client of the session, the producer or a viewer such as a lens. *(w7)* With a `ref`, its event carries the `ref` and is its acknowledgement (below); a bad `ref` is `bad_message`. |
| `spoken` *(w2)* | `id`, `started_at`, `ended_at` | The producer finished voicing `speak` `id`. Event `spoken` with those fields (*(F61)* a card's line: `card_id` and `line_id` for `id`). |
| `energy_switch` *(w14)* | `on` (`true` or `false`) | Switches the session's energy readings on or off. Event `energy_switch` `{on}`, then a `status`; kept in session.json `energy`. Off, no reading begins and one under way is not shown |
| `energy_feedback` *(w14)* | `id` (an `energy` message's), `feedback` (`more`, `less`, `right`), `ref` (optional, as `react`'s) | Atin says the room had more (or less) energy than reading `id` said. Event `energy_feedback` `{reading_id, feedback, ref}`, acknowledged and repeated exactly as a `react` with a `ref` is *(w7)*; a reading this session never sent is `unknown_id`. Kept in his scale (below), which the next readings use |
| `stop` | | Finalizes the session. Answer: `stopped` `{session_id}`. *(w12)* With the reason, `stopped` `{session_id, reason}`, when the stop was not the producer's own (`familiar stop` to a producer without `accepts_end`), or when the server had asked the session to end (`end`): every stop of a session asked to end has the reason `stopped from the server`. |
| `more` *(w13)* | `id` (a card's id) | Asks for more about one of the session's cards: 2 to 4 sentences (*(w22 D1)* a longer reply is cut to whole sentences under 300 words), answered with `more` to the client that asked alone, never to the others. Only the agent's own words have more: a card of kind `comment` `question` `fact` `remember` or `help` (w12's answer about Familiar); any other kind (`person`, `answer`, `notice`, ...) is answered `error` `no_more`, and an id that is not a card of this session `unknown_id`. A missing or non-string `id` is `bad_message`. Once per card per session: a repeat while it is being written waits for the same answer, and a repeat after it is sent the answer stored in `more.jsonl` (after a restart too). *(w13)* Only the model's own answer is stored: its text, or that it declined (`refusal`) or had nothing to add (`nothing`, `empty`); a failure that may pass (`late`, `error`, `network`, `overloaded`, `off_record`, `stopped`) is sent to whoever waits for it and never stored, so a later `more` asks again. The composer is asked (FAMILIAR_COMPOSE_MODEL, Opus on the deploy; the deciding model when it is off), in a request of its own, never the listener's conversation and never behind its queue: the canon verbatim as the system prompt, one user turn naming the card's kind and text, the final transcript lines around it (up to 20, at most 5 after it; the room's only, never a line of his to the app) and the ask. Its call is bounded by FAMILIAR_ANSWER_DEADLINE (a call still running then is answered `late`), is a row of `requests.jsonl` (trigger `more`), and its spend is the session's (`status` `spend_usd`, the next `listener` `done`). Off the record nothing is sent to a model: `error` `off_record` at once, and one still being written is answered `off_record` while its answer is kept for a repeat once he is back. A `stop` answers one still being written `stopped`. With `--listener off`, `no_listener`. |
| `leave` *(w13 My Card)* | `ref` (1 to 64 of `[A-Za-z0-9_-]`), `at` (when he left it: ISO 8601 with its offset), `with` (optional: the person whose page it was opened from), `tz` (optional: the phone's zone), `sample` (optional: its place, the recording's length in samples at the tap) | He left his card (MY CARD on the record). The phone sends it behind the audio recorded before it. Its place is the earliest of `sample`, where the server's audio stood when this ref first came, and where it stands now, so a resend minutes later (after a failed write, a restart or a relaunch) reads its own moment. The line is written as `POST /leave` writes it, from the transcript lines begun before that place in the stored audio and ending within its 10 minutes (whatever their `emitted_at`: a card left offline and sent late reads its own moment), once every word before it is transcribed (a backlog the link just brought included; at most 120 s, given up off the record); nothing heard for 180 s of audio before it, no line. Its people are those whose cards followed those lines, and its typed lines end 5 s after the newest of them. Kept as one `leave.jsonl` row dated `at` (`composed` the line or empty, `edited` false, `rev` 1; with no line, the head alone), unless he went off the record at any time since it came (a pause and a return included), or by a viewer's pause open when he left it or begun after (`words_viewer_pauses` in session.json, still open or ended after `at`: one the phone, offline, learned of only when it came back, even one already over; his own pauses are the phone's to judge, as the server dates them by their arrival), or by any pause the server took at or after it noted the card (`ai_out` at or after its `received_at`, both on the server's clock: off the record since it came, read across a restart): then nothing is kept. Noted in `leave_pending.jsonl` the moment it comes, before any wait: a server stopped before the line is kept (a restart or deploy in the seconds after End) writes it when it next starts, for a session that has ended (an open one's phone sends it again). Answered to the producer by `leave` once settled; a `ref` kept or being written is never written again, and a resend of a settled one is told the same answer. A malformed one: `error` `bad_message` with its `ref` |
| `myday` *(w14)* | `pick`, `drop` (lists of programme ids, each optional, at most 50), `threshold` (optional, true or false) | His day, for the phone's Menu; needs no session. Picks (each dropping the picks it overlaps) and drops by id, as `familiar myday pick` does (`via` `phone`), and switches the Threshold. Answer, to this client alone: `myday` `{at, threshold, picks, programme, added, removed}` (`programme` from the clock's day on, each item with `picked`; `added` and `removed` `[{id, label, starts_at}]`). An id not in the programme is `bad_message` and changes nothing; an empty `myday` only reads. *(w16)* The same over HTTP: `GET` and `POST /myday` (The programme) |
| `note` *(w21)* | `text` (his note: any characters, spaces collapsed, at most one blank line kept, cut to 1,000), `slug` (the person's: the people file's, a `met-` or a `note-` slug; 1 to 120 of `[A-Za-z0-9._-]`, first a letter or digit), `name` (as he sees it), at least one of `slug` and `name`; `at` (optional: when he wrote it, ISO 8601 with its offset), `ref` (optional, 1 to 64 of `[A-Za-z0-9_-]`: the phone's own id for this note) | A note from the NOTE key (Notes on people, below). Needs no session: taken on any link of the server's, a session's producer or viewer or a link that sent no `start`, `resume` or `watch` (the phone sends its queued notes on one of their own: opens `/ws`, sends them, reads the answers, closes; peers are enforced as for every link). On a link that named a session it goes to that session's realm (as the session's own record gives it) with its id, *(w21 repair)* the session live, ended, watched from disk or resumed after it ended, before or after a server restart (a note sent again on the link of a company session that has since ended stays the company's); on a link that named none, to the realm that already kept its `ref` (sent again on a link of its own), else the default realm (`personal`), with `session_id` null. No model is asked: it is kept off the record too. The person: the entry `slug` names exactly (the people file's, someone met, someone noted); else by `name` as `familiar note add` reads a name (one person: that one; none or several: a new `note-<name>` slug, the name as given); else, a slug the server does not know and no name, that slug as given. Answer, to the link that sent it alone, never to the session's other clients and never in `cards.jsonl`: a `card` `{id: "c-<note id>", kind: "person", text, person, heard: "mentioned", heard_as: null, photo_url, emitted_at, note_id, ref}`, its `person` carrying `notes` and `notes_count` with the new note among them. A `ref` already kept (a resend from the phone's outbox) is kept no second time and answered again with the card of the note it kept; *(w21 repair)* the look for the `ref` and the write are one step under the file's lock, so two links sending it at once keep it once. A missing `text`, a `slug` or `name` of the wrong type or form, neither of them, a bad `ref` or an `at` that is not a string is `bad_message` (with the `ref` when it was valid) and keeps nothing; so is a note the server could not write ("it is sent again"). With FAMILIAR_NOTES off: logged `note_ignored`, answered with nothing. A server before w21 answers `error` `bad_message` ("unknown message type 'note'", no `ref`) on the same link, which stays open; the phone keeps the note and sends it again later. The log has the note's `id`, `source`, `again` and `session` only |
| `words` *(w16)* | `text` (1 to 2,000 characters with a word in them; spaces collapsed), `audio_start`, `audio_end` (seconds of the session's stored audio, the clock of `transcript` lines: 0 <= start <= end, at most 120 s apart), optional `ref` (the phone's own id for this line, 1 to 64 of `[A-Za-z0-9_-]`) and `said_at` (when the phone heard its last word, ISO 8601 with its offset; any other value is ignored, never refused) | The phone's own words: one line its recognizer finalized. Taken from the producer alone (a viewer's is `bad_message`); a malformed one is `bad_message`; one for a session that has stopped is dropped unanswered. Nothing is sent back and no event is written: the line is a row of `words.jsonl` (*(w15)* without its text when dropped, but for `atlas`), and the decide path takes it as it takes a final Atlas line (The phone's lines, below). A `ref` the session already took (sent again on a new link) changes nothing |
| `say_aloud` *(w16, F61)* | `id` (a card's id), `ref` (optional, 1 to 64 of A-Z, a-z, 0-9, _ and -: his press) | His press of SAY OUT LOUD on one of the session's cards: its own text as the phone draws it, in words (`server.spoken_text`, mirroring `RichText.swift`: a markdown link is its words, whatever its title, spaces or brackets; a bare web address and a hidden citation such as `[r5, r6]` or `(Source 2)` are not said) and nothing else, is said aloud now. Only the session's producer may ask; only a `fact`, `question`, `comment`, `remember` or `answer` card with text (`protocol.ALOUD_KINDS`); on the record and not stopping, in talk mode too (a press is an ask: the Captain, Dec 3, 2:05 PM, F63). Answered by a `speak` with `card` and `ref`, to every client; refused by a `say_aloud` with `error` to its sender alone. Never owed: a producer not there to take the `speak` at once never says it, and nothing is ever said aloud without this press |

Audio frame: 8-byte header, unsigned 64-bit big-endian **sample index** of the frame's first sample in the session
stream, then PCM s16le mono 16 kHz. The server appends a frame only at `next_sample`; it trims any part it already
holds, and answers a frame that starts past `next_sample` with `need` `{from_sample}`. It sends `ack`
`{samples}` once the audio up to `samples` is on disk (fsync), at least once a second while audio flows. While
`ai_out`, or before `consent` in a company session, audio frames are discarded unstored and unheard. *(w16)* On a
connection answered `codec` `opus`, the sample index is followed by `>IH`: the samples the frame carries (1 to
160000) and the encoder's lead-in `skip` (at most 1600), then the frame's Opus packets (mono, 16 kHz), each a 2-byte
big-endian length and the packet. Every frame is encoded on its own, from a fresh encoder, so it decodes alone: the
server decodes its packets, drops the first `skip` samples, keeps the next `samples`, and from there treats them as a
PCM frame at that index (trimmed, `need`, `ack`), before anything is stored. A frame that does not decode to its
samples (or a PCM frame on that connection) is `bad_message`.

Server to client:

| type | fields |
|---|---|
| `error` | `code`, `message`. Codes: `realm_required`, `realm_invalid`, `canon_refused`, `agent_invalid` *(w2)*, `mode_invalid` *(w2)*, `consent_required`, `unknown_session`, `unknown_id` *(w2)*, `bad_message`, `decide_invalid` *(w13)*, `phone_busy` *(w17)* (with `phone`, the recording phone's `{id, name}`, and `session_id`, its session's: One phone at a time, in the rules). A refused `start` is followed by close. *(w7)* An error that refuses a `react` with a valid `ref` carries that `ref`; *(w13)* so does one that refuses a `say`, the server's own failure to take one included (`bad_message`, "the server could not handle that message"). |
| `end` *(w12)* | `session_id`, `reason` (`stopped from the server`): the server asks the producer to end the session as at its own End (`familiar stop`; One session at a time, below). Sent only to a producer whose `start` or `resume` carried `accepts_end`. The producer keeps its End at the samples written now, durably; closes its input at once; sends what it has not sent; and sends `stop` once its last sample is acknowledged. The server then finalizes and answers `stopped`, as for any `stop`. An `end` naming another session than the producer's own is ignored |
| `transcript` | `id`, `text`, `audio_start`, `audio_end` (seconds of stored session audio), `final`, `emitted_at`; *(w13)* when the line's voice was told, `speaker` (the voice's id in this session: an enrolled voice's slug, `atin`, or `s2`, `s3` ...) and `speaker_name` (the name it shows under now: `Atin`, `Speaker 2`, or a person's name); both absent when it was not; *(d1)* `echo: true` or `stock: true` on a final line that is no one's speech (Whisper's names prompt said back, or its stock lines: Process and configuration), absent on every other line. A client shows it as any line |
| `card` | `id`, `kind` (`comment` `question` `fact` `remember`, *(w2)* `person`, *(w8)* `answer` `notice`, *(w14)* `talk` `attended`, *(w12)* `help` (the answer to an app question) `feedback` (a feedback item logged) `mark` (a moment marked), *(w14)* `day` (his day: below), *(w14)* `afterglow`), `text` (under 40 words, but for the longer lanes: *(w22 D1)* under 300 for an `answer` to what he typed or asked, its line breaks kept, and under 120 for the deeper look's and the gate writer's (D1: longer cards, below); *(w14)* a `talk` card's, its parts one per line, below; a `day` card that carries a Morning Star adds it as a second paragraph), `emitted_at`; *(w14)* a `talk` card also carries `question`, `lines` and `talk` (The talk card, below); an `attended` card carries `attended` (The talks he attended, below); a `day` card also carries `day` (below); a `person` card also carries `person` `{slug, name, one_line, look_for, openers, photo}` (`photo`: the first photo's `src`, or null), *(w4)* `heard` (`introduced` or `mentioned`) and `photo_url` (`/people/<slug>/photo` when that photo's file exists, else null), and *(w5)* `heard_as`: the words as heard when the name was matched with a letter off (`Marlow Brentice` for Marlow Prentice's card), else null; *(w6)* `person` also carries `speaking` (the people file's line, e.g. `Sat Dec 5, 12:10–12:40 PM, Stage 1`, or null) and `talks` (every talk in the file's `talks` that has a real `date` and 24-hour `start`, in order of start, as `{starts_at, ends_at, stage, title}`: `starts_at` that date and start on the conference's clock, Pacific time, ISO 8601 with its offset; `ends_at` the talk's `end` (24-hour) or the last time of its printed `time` (`12:10–12:40 PM`, `11:40 AM–12:10 PM`), on the same day, or null when neither gives one after the start; `stage` and `title` trimmed, either may be empty; an empty list for most people); *(w7)* a talk also carries `description` and `url` when the file gives them, and `person` carries what the full card shows: `listed_as`, `track`, `handles` and `lately` (strings, empty when the file has none), `site_profile` (the person's own profile on the ticket site, `{line, about, links, url}`, `about` in paragraphs, or null; *(w13)* with `line_md` and `about_md`, the same words with inline markdown links, when the people file has them, which the phone draws in their place), and `status` (a short phrase about whether they are coming, shown as written, such as `not coming` or `unconfirmed`; null when the file says nothing) with `status_note` (one sourced sentence, or empty). A field of the wrong type in the file counts as missing, and an entry that still cannot be carded costs its own card only; *(w12)* `person` also carries `links` (the file's `links`, in its order, as `{kind, url, label}`: only entries whose `url`, trimmed, is an http or https address with a host; `kind` lower-cased, one of `x` `site` `profile` `schedule` `bluesky` `linkedin` `github` `scholar` `substack` `youtube` `lesswrong` `huggingface` `other`, and `other` for any other; `label` with spaces collapsed, absent when empty; the same url once; at most 40; an empty list when none) and `x_bio` (the bio of the file's `x_bio` `{handle, bio, read}`, its lines as paragraphs joined by a blank line, or empty). `one_line`, `lately` and each opener may carry Markdown links `[name](url)`: a client shows each as its name, never the brackets or the address. The card's `text` is plain: each such link is its name. *(w13)* A card that settles typed lines (an `answer` or `question` card in reply to them, the `answer` card talk mode makes of a line to say, or the `notice` that says they got no answer, one paid on `ai_in` or at a stop included) carries `ref`, the `ref` of the last of them sent with one, and, when more than one of them was, `refs`, all of them in the order typed; a line sent without a `ref` adds nothing, and a card that settles no typed line carries neither. Its `cards.jsonl` row is the same message. *(w14)* An `afterglow` card also carries `glow`, `door` and `who` (its `text` is `<glow> · Door: <door>`, then ` · With <who>` when `who` is not empty), `people` (`[{slug, name, heard}]`, the person cards shown during the conversation), `from` and `to` (the local times of its first and last lines) and `boundary` (`quiet` or `off_record`). *(d1)* A `notice` for one heard name that two people fit also carries `people` (`[{slug, name}]`) and `heard_as` (A name mentioned, below); a client shows it as any notice. *(w13)* A card may carry `replaces`: the id of an earlier card of the session whose place it takes (the writer's card after the quick card of the same moment, below); absent otherwise. A client puts the new card where the old one is, in place (*(w13)* the iPhone app does, its rating, conversation and open page carried to the new card); a client that does not know `replaces` shows both. A rating of either id is accepted. *(w13)* `replaces` may instead name the `listener` id (`r<n>`) of the gate request the card ends, when that request's `thinking` carried `jev`: the phone shows a pending card under that id until a card takes its place or that request's `done` comes (F60); an answer to a typed line never names it. *(w13)* `quick: true` marks the deciding model's quick card sent before the writer has answered, which the writer's card may still replace; no other card carries it. *(w16)* A card that answers a direct question (wake words) carries `agent`: the voice that wrote it (`gregorovich` or `phosphor`), which may not be the session's; no other card carries it. A `proposal` (and its `speak`) in answer to one carries that voice as its `agent` too. *(w18)* A card of the deeper look carries `deep: true` and `facet` (`point`, `question`, `connection` or `follow_up`), with `kind` `comment`, `question`, `fact` or `remember` by facet; no other card carries them, and a client shows it as any card. *(w21)* With FAMILIAR_NOTES on, every `person` card's `person` carries `notes` (his notes on that person, newest first, at most 5, each `{id, at, text}`: `at` local ISO 8601, or null for the people file's own `atin_note`) and `notes_count` (all of them, so MORE can say there are more; `GET /people/<slug>/notes` gives them all), `[]` and `0` when none; they live inside `person` alone, never beside it. A person only noted (in neither the people file nor the people met) is carded with `person.kind` `noted`, `listed_as` `Noted, not met`, no photo, talks or links, and `text` their name and newest note (`Juno Vale. Note: Bakes.`). The card that answers a `note` also carries `note_id`. The cards of a typed note that names several people carry `note_pick` `{text}` (the note, not yet kept) and no `ref`: his tap on NOTE on one of them sends that `text` as a `note` with that card's slug. Off, a card carries none of these. *(Dec 5)* A card that is a line the agent would have said aloud carries `would_say: true` (optional; a phone may label it "would say", today's ignores it) |
| `proposal` *(w2)* | *(Atin, Dec 5: never sent)* `id`, `agent`, `text` (under 40 words), `emitted_at`, `expires_at`: a line the agent asks to say aloud. The server sends none: a line the listener offers to say is a `card` instead (Speech, below). *(w13)* One in reply to typed lines carried their `ref` and `refs`, as a card does |
| `speak` *(w2)* | *(Atin, Dec 5: the server sends no `speak`)* `id` (the proposal's), `agent`, `text`, `emitted_at`: voice this now. Every client receives it (a viewer may show it); only the producer voices it. No proposal is accepted into speech and no wake-word or typed answer is spoken; the only `speak` left is the answer to a `say_aloud`, which exists only with FAMILIAR_SAY_CARDS `on` (the deploy's default is `off`). *(w16, F61)* In answer to a `say_aloud`: `id` a line of its own (`a<n>`, never reused in the session), `card` (the card's id), `text` the card's own, `agent` the card's or the session's, and the press's `ref` |
| `event` | `id`, `kind`, `at`, plus detail fields |
| `status` | `session_id` *(w2)*, `realm`, `agent`, `canon`, `mode` *(w2)*, `input`, `ai_out`, `spend_usd`, `samples`; *(w14)* `energy` (`on`, `off`, or `unavailable` when the server reads none); *(w16)* `schedule` (the programme's version, or null: The programme, below); *(w16, `FAMILIAR_TALK_SIGNAL` on; absent with it off)* `talk` (the schedule id of the talk whose START is in force, or null: the `mode` message, above) and `mode_at` (the `at` of the newest `mode` message taken from the producer, as it was sent, or null; a revived session reads it from its `mode` events); *(w13)* `decide_by` (who decides now: `model`, `jev` or `both`) and `jev` (true when Jev can be used in this session; a refused key turns it false and `decide_by` to `model`). A session shown from disk says its last `decide` event's `by`, else what its start asked for, and `jev` false; *(w15)* `ai_out_reason`: `no_ais` while out for a speaker's request, else null; *(w16, F61)* `say_cards` (true when FAMILIAR_SAY_CARDS is on: a card's text may be said aloud on his press); *(d3)* `strike` (true when FAMILIAR_STRIKE is on; absent with it off: the phone acts on a `strike` event only then); *(Dec 5)* `speaker` (optional boolean, always `false`: the server sends no `speak`, so a phone hides its speaker settings, such as the Mixer's Spoken lines row; absent on an older server); *(w20, FAMILIAR_MIXER on; absent with it off)* `spend` `{usd, usd_per_hour}`: the session's spend so far, every request of the session (before a restart too) over its wall time from `started_at`, the figures `session.json` `spend` gets at the stop (a session shown from disk: to its stop, or to now). Its `usd` is `spend_usd`: a revived session counts what it spent before the restart once (the Merge Captain's verifiers, Dec 4: it was counted twice) |
| `leave` *(w13 My Card)* | `ref`, `kept` (`true`, or `false` with `reason`: `off_record`, off the record when it came or since, so nothing of it is kept; `off`, no cards left on this server): a card left, settled. A failure answers nothing: the phone sends it again on its next link |
| `more` *(w13)* | `id` (the card's), and either `text` (2 to 4 sentences) and `emitted_at`, or `error`: why there is no text, one of `protocol.NO_ANSWER`'s reasons (`late`, `error`, `network`, `overloaded`, `refusal`, `nothing`, `empty`, `off_record`, `stopped`, ...) or of `protocol.MORE_REFUSED` (`no_more`, `unknown_id`, `no_listener`). Sent only to the client that asked. One answer per card: a repeat gets the stored one, *(w13)* which is its text or the model's own `refusal`, `nothing` or `empty` (`protocol.MORE_KEPT`); a failure that may pass is not stored, and a repeat asks again |
| `say_aloud` *(w16, F61)* | `id` (the card's), `ref` (the press's, when it had one), `error`: why nothing is said, one of `protocol.ALOUD_REFUSED` (`off`: FAMILIAR_SAY_CARDS is off; `producer`: asked by a viewer; `unknown_id`; `not_aloud`: a card of another kind or with no words to say) `off_record` or `stopped`. Sent only to the client that asked. Server log `say_aloud_refused` |
| `energy` *(w14)* | `id` (`en<n>`), `level` (1 to 10, his scale applied), `word` (`hushed` `calm` `focused` `warm` `playful` `lively` `tense` `electric`), `by` (the reader's model), `raw_level` (the reader's own level), `offset` (his scale's, added), `audio_end`, `window_s` (the seconds of talk read), `emitted_at`, `spend_usd` (the session's energy spend so far). A quiet reading of the room, never a card: the app shows it in one line and nothing announces it |
| `listener` *(w5)* | `id` (`r<n>`, one per listener request), `state`. `thinking` when a request starts: `trigger` (`pause` `interval` `say`, *(w14)* `talk`: a talk card being written, *(w12)* `help`: an app question, *(w14)* `afterglow`), `at`. `done` when it ends: `at`, `outcome` (`pass` `card` `proposal` `held` `error`), `held` (with `held`: `card_gap`, `off_record`, `talk_mode`, *(w20)* `spoken_never`, `stopped` or `invalid`, *(d1)* `safety`; else null), `card_id` and `proposal_id` (or null), `calls` (`[{model, usd, latency_s}]`, one per model call, in order; empty when nothing reached a model; *(w6)* each also `tools`, the tool uses of that call as in `requests.jsonl`), `spend_usd` (the session's total). *(w6)* `held` may also be `late`: a composed reply not ready by the deadline. *(w8)* `outcome` may also be `dropped` (below), and `done` carries `reason`: why nothing of the model's showed, for `dropped` and `error` and for every typed line without an answer, else null. Sent to the producer and every viewer; never stored or replayed, except that a client that attaches is sent, after `status`, the newest `done` and the `thinking` of a request still under way. *(w13)* `trigger` may also be `gate`: the deciding model and the writer asked at once after Jev's gate opened, so the technical view shows who decided with no change to the app; its `done`'s `calls` list those calls (the quick one, then the writer's; the writer's alone when it follows a quick card already shown, or when its card went out before the quick answer came). Jev's own look is no part of a `listener` request and is in no `calls` list: it is a `requests.jsonl` row of its own; *(w13)* or `private`: someone asked to keep something off the record, and the `done` names the `notice` card that asks Atin "Someone asked to keep that off the record. Go off the record?"; *(w16)* or `direct`: a direct question (wake words, below); the writer's answer after a quick card already shown is a request of its own, begun and ended at once, trigger `direct`, and `held` may then be `superseded` (the question was said again). *(w13)* In either mode the `thinking` that begins a gate request carries `jev` `{moment, worth_a_glance}`, from the look that opened the gate (never the writer's request after a quick card, begun and ended at once): `moment` maps each of Jev's choices (`nothing`, `unsure_fact`, `open_question`, `invites_question`, `worth_keeping`, `asked_assistant`, as Jev names them) to its probability, and both are to 3 places (F60's pending card; `card.replaces`, below); a client that attaches gets it with the `thinking`. *(w18)* A look of the deeper look (The deeper look, in the rules) is no `listener` message: neither a `thinking` nor a `done` is sent for one, live or to a client that attaches, since the phone's thinking mark is the room's listener's (the Merge Captain's ruling, Fri Dec 4); its `requests.jsonl` row carries an `r<n>` id all the same |

Event kinds: `started`, `consent`, `ai_out`, `ai_in`, `disconnect`, `reconnect`, `say`, `react`, `stopped`, `gap`
(`from_sample`, `to_sample`): audio the server gave up waiting for and zero-filled in place; *(w2)* `mode` (`mode`; *(w16)* `talk`, `until` when
his START or END named or met a carded talk: the `mode` message, above),
`speak` (`proposal_id`; *(F61)* a card's line: `card_id`, `line_id`), `spoken` (`proposal_id` or *(F61)* `card_id`
and `line_id`, `started_at`, `ended_at`), and `proposal_closed` (`proposal_id`,
`reason`: `accepted`, `talk_mode`, *(w20)* `spoken_never`, `dismissed`, `expired`, `off_record`, `stopped`); *(w13)* `decide` (`by`: who decides
from then on, as the listener answered); *(w14)* `capture_gap` (`samples`, `seconds`): the phone recorded nothing for
`seconds` before stored sample `samples` (an app that was killed), found from how its audio arrives (a lag behind the
clock of 20 s or more that holds steady: live again after a stall, or after a backlog), placed where live audio began;
in events.jsonl only, sent to no client; *(w14)* `energy_switch` (`on`) and `energy_feedback` (`reading_id`, `feedback`,
`ref`); *(w12)* `end_asked` (`reason`): `familiar stop` asked the session to end (no words); *(w12)* `stopped` carries
`reason` when the stop was not its producer's own or the session was asked to end, and `by` `producer` when its
producer's own `stop` ended a session asked to end (its phone had sent all it recorded: it never reopens). Every proposal closes exactly once; an accepted one closes `accepted` when its `speak` goes out. *(w15)* `badge` (`agents`, `shown`). *(w15)* `ai_out`
carries `samples` (stored before it) and, for his LEAVE on a no-AIs card, `reason` `no_ais`, `by`, `heard` (when
known), `requested_at` (when the producer said the request was made) and `talk` (`{title, stage, starts_at, ends_at,
until}`, `until` its end or 30 minutes after its start; null when no talk is known). `ai_in` carries `samples`.
*(w15)* `no_ais_ask` (the card raised: `by` `server` with `heard` and `requested_at`, or `schedule`; `talk`), sent
live and *(review R6)* held until his answer: replayed, the same event (same `id`, `by`, `heard`, `requested_at`,
`talk`), to a producer that resumes ("The conference's rules", Held until answered); `no_ais_stay` (his STAY: `by`,
`heard`, `requested_at`, `talk`, `samples`). *(w18)* `prefs` (`cards`): his card volume from then on, written
when a producer's `prefs` changes it; *(w19)* with `deep`, the deeper look's dial, when that changed (each only when it
changed).
Neither carries `reason`, and neither changes the record's state. Gaps may total
at most 1% of a stream; none is the goal, since the phone keeps the whole recording and re-sends. *(w13)* `speakers` (`why`, `speaker`, `names`, `lines`): lines already sent now belong to another voice
or show under another name. `lines` maps each line id it moves to its voice's id (empty when none moves) and `names`
maps every voice id of the session to the name it shows under now; a client gives each line in `lines` that voice,
then shows every line under `names[its voice]`. `why` is `same_voice` (two voices were one: `speaker` stays, `was`
went), `introduced` (the voice `speaker` gave its name; `person`, the people file's slug, when the name is from it),
`apart` (the voice model heard `was` and `speaker` as one voice and their own words say otherwise: no line moves,
and `names` gives each of the two that is a voice of the session its number back, `Speaker 3`),
`withdrawn` (the line that gave the voice `speaker` its name was his words to the app, not the room's: the voice
shows under its number again, and may say who it is)
or `resumed` (to a producer that resumes, and to it alone: every correction of the session at once, `lines` holding
each line any event moved with the voice it has now; `speaker` is empty, its id starts `v`, and it is in no file).

## Rules the server enforces

- `start` without `realm` is `realm_required`; a realm other than `personal`/`company` is `realm_invalid`; a `mode`
  other than `talk`/`casual` is `mode_invalid`. *(w13)* A `decide_by` other than `model`/`jev`/`both` (JSON `null`
  included) is `decide_invalid`.
- *(w12)* **A deploy is not a stop.** A server shutting down (SIGTERM, a deploy) takes no connection, closes every
  one, then finalizes each live session with the reason `server stopped`; every phone is away by then. Such a session
  is still open, as one closed after the grace period is: `familiar sessions` lists it as closed by the server, the
  archive does not settle it, and its phone's return (`resume`, or a repeated `start_id`) reopens it and takes what
  it recorded meanwhile.
- *(w12)* **One session at a time, seen and ended from the server.** A `start` within 10 s of another `start` whose
  session is still live (not stopping or stopped) is logged `two_starts` (`session`, the new id; `other`, the earlier
  one; `gap_s`), one line per such pair, with no words. `familiar stop` (`POST /sessions/<session_id>/stop`, below)
  ends a session from the server without losing audio: the phone may hold minutes it recorded with no link and has
  not sent, so the server asks it to end (`end`) rather than ending it, and finalizes once the phone has sent all of
  it and its `stop`. The request is kept: `session.json` `end_asked` `{at, reason}` (`at` local) and an `end_asked`
  event `{reason}`, which survive a disconnect, a server restart and a repeated `start_id`. After each reattach of such
  a session (`resumed`, or `started` for a repeated `start_id`) its producer is sent `end` again, right after that
  answer, until its `stop` comes. Every stop of a session asked to end, its phone's or the server's own (the grace
  period, a server stopping), has the reason `stopped from the server`, so once stopped it is sealed: not listed by
  `familiar sessions`, and `familiar stop` answers 404 `stopped`. A sealed session whose phone comes back: a producer
  with `accepts_end` reopens it (as a grace-closed one reopens), is answered `resumed` (or `started`) then `end`, sends
  the rest and `stop`, and the server finalizes it again; a producer without it (the 0.7 app) is answered `resumed`
  then `stopped` with the reason, never reopened, and what it had not sent stays on the phone (the behaviour before
  w12's End, kept only for the old app). *(w12)* A session its phone already stopped after `end` (`stopped` `by`
  `producer`) is never reopened: a phone whose `stopped` was lost is answered `resumed` (or `started`), then
  `stopped`, and nothing is finalized twice. *(w12)* A session another server on this machine holds open (two servers
  on one FAMILIAR_HOME) is never sealed: 409 `held`, nothing changed. Each request is logged `stop_from_server`
  (`session`, `state`: `ending`, `asked`, `stopping`, `sealed`, or `unknown`, `stopping`, `stopped`, *(w12)* `held`
  when nothing changed; `producer`, whether one was connected; `audio_left_on_phone` for a producer without
  `accepts_end`). *(w12)* A producer back while its session is being finalized waits for it (`resume`, above), logged
  `resume_while_stopping` (`session`), and `resume_put_off` when its link is closed instead.
- *(w17)* **One phone at a time** (FAMILIAR_ONE_PHONE `on`, the deploy's default; the Captain, Dec 3, 11:35 AM;
  the review of 4ccb68f, Dec 3). A session's phone is its `start`'s `phone`, else the iPhone
  (`{"id": "iphone", "name": "iPhone"}`).
  - **Recording.** A session records while it is live in the server (not stopping, stopped or asked to end, and not
    an ended recording's upload) and its phone is not gone. **Gone** means its producer has been away 60 s
    (PHONE_GONE_S): a link blip, a reconnect (a new link that supersedes the old one) or a session revived from
    disk is never gone. After a server restart, a session only on disk (its phone not back yet), open after a crash
    or stopped as the server shut down (`server stopped`: a deploy, the keeper's SIGTERM), records while its
    audio.pcm was written within the last 60 s; one the server closed after the grace period never does.
  - **Refused.** A new `start` (a repeated `start_id` reattaches as before and is never refused) while another
    phone's session records is refused: `error` `phone_busy`, `message` "Your <name> is recording. End it there
    first." (the recording phone's `name`), `phone` that phone's `{id, name}` and `session_id` its session's, then
    close; nothing is opened or stored. The sessions in this server are asked first, so a phone that keeps trying
    reads no disk while the other phone's session is live here. Logged `phone_busy` (`session` the recording one,
    `phone`, `other_phone`, `refused` the count for that pair) at a phone's first refusal and every 60th after,
    since a phone tries again on each new link. A phone never blocks itself: its own older session may still be
    sending its rest and its `stop` while its next `start` comes.
  - **Ended uploads.** A `start` or `resume` with `ended: true` is a recording already ended on its phone (End, or an
    End kept on the phone before it was relaunched), sending what is left: it is never refused, never asks another
    session to end, and, being no recording, never refuses another phone's `start`; a repeated `start_id` that
    reattaches a session keeps its `ended`, from disk too. Both phones send it: the iPhone
    app since this change (`SessionEngine.uploadOnly`), and the Pixel.
  - **Hand-over.** A `start` that goes ahead marks every other phone's session that might still record before
    anything else runs (no pause between its decision, its opening and the marks): each live one in this server is
    asked to end (session.json `end_asked` and its event, as `familiar stop` asks), and its phone, when it comes
    back, is answered `end` right after `resumed` and still sends everything it recorded; each open only on disk
    (closed after the grace period, or open after a crash) in the newest two day folders of each realm is sealed as
    `familiar stop` seals it, keeping its `stopped_at` and spend when it has them (its `stopped` row then says that
    `stopped_at`). Each is logged `phone_took_over`
    (`session` the old one, `by` the new one, `phone`, `other_phone`, `state` `asked` or `sealed`). A session whose
    files cannot be read is left out and logged `phone_scan_skipped` (`session`, `error`) once a server; one that
    cannot be written is logged `phone_take_over_skipped`; the rest are still handed over.
  - **Returns.** Whenever a producer attaches again (`resume`, a repeated `start_id`, a session revived from disk or
    reopened after the grace period), the newest session that records wins, decided with no pause before its
    answer: if another phone's newer session records, the returning one is asked to end (`end` after its answer;
    logged `phone_took_over` with `at` `return`); if older ones of another phone record, they are asked to end.
    A return during a hand-over, a reconnect or a restart so never leaves two phones recording.
  - Off, any number of phones record at once, as before. The iPhone app before w17 (0.8 up to (4)) names no phone,
    sends no `ended` and shows no refusal: a `phone_busy` is not among the start refusals that end its recording
    (`refusedForGood` in `ios/Familiar/SessionEngine.swift`), so it keeps recording on the phone and sends its
    `start` again on each new link (within 1 s of the close), and once the other phone ends, its session opens and
    takes everything it recorded. The iPhone app since this change shows the refusal's `message` in a strip at the
    live screen's foot (`session.phone_busy`), over any card in view and on whichever session is on screen (the
    words are kept per server, `PhoneBusy`, not per session), keeps recording and trying the same way, and clears
    the words once a recording's start to that server is answered or a Start begins anew.
- *(w18)* **The deeper look** (FAMILIAR_DEEP `on`, the deploy's default; `familiar/deep.py`). Beside the room's
  listener, never behind it, a live session runs looks: one request each to FAMILIAR_DEEP_MODEL (Opus 5.5, effort
  high), a conversation of its own, never the room's. It reads a 15-minute window, never a line at a time, and only
  his `deep` (`prefs`, Deeper cards; `normal` until one comes) sets its pace: `off` begins no look, and one under way
  as he turns it off is closed (a call that streams ends at once) and its card, whenever it ends, is never shown
  (`held` `deep_off`; a look still reading the programme makes no request). `cards` no longer moves it.
  *(w19)* **The quick tier calls it** (FAMILIAR_DEEP_TRIGGER `on`, the deploy's default; Atin, Dec 4: "Maybe Jev or
  Haiku invokes Opus. That way Opus isn't on every line"). A nudge is a moment the quick tier found: a card of the
  room's listener's own looks (trigger `pause` or `interval`) shown on his phone (`card`), a line one of them offers
  to say aloud, shown or closed by talk mode or Never (`proposal`), or a line he types to the agent (`typed`, as it
  comes; its answer is no second nudge). A Jev gate is never a nudge, its card neither: its writer is Opus already,
  and a look there would be a second Opus call on one moment. Nor is anything off the record, a direct question, an
  app question, or a card the server writes itself. A nudge makes a look due once the dial's gap since the last
  look's start has passed and the dial's new speech has come; a newer nudge takes the place of one waiting, a look
  of any cause takes the one waiting, and one not taken within 120 s lapses. With no nudge, a look still comes after
  the dial's floor of new speech (`floor`), so a stretch the quick tier passes over is still read, and at a lull where
  the dial keeps one (`lull`: FAMILIAR_DEEP_LULL, 25 s without a final line or a partial). The retry after a failure,
  the ceiling and every rule below hold for each, however many nudges come. The dial (`deep.DIAL`, seconds; speech is
  new speech since the last look):

  | `deep` | gap | a nudge needs | floor | lull after | looks an hour, at most | an evening's talk |
  |---|---|---|---|---|---|---|
  | `fewer` | 600 | 120 | 900 | none | 6 (≈ $0.18) | 3.5 (≈ $0.10) |
  | `normal` | 240 | 60 | 600 | 180 | 15 (≈ $0.45) | 7.6 (≈ $0.23) |
  | `more` | 120 | 20 | 180 | 60 | 30 (≈ $0.90) | 17.3 (≈ $0.52) |

  At about $0.03 a look, the gap alone holds each hour to its most, whatever the quick tier
  does; the ceiling ($2) stays above all three. The last column replays an evening session (5 h
  9 min, 231 min of speech, 19 cards of the listener's own looks and 4 typed lines, so 4.5 nudges an hour; Jev's
  15 gate cards no nudge) through these rules, one tick a second; at `normal` about half its looks come at a nudge, a
  quarter at the floor and a quarter at a lull, a nudged one on average about 25 s after its moment. *(w18, the clock)* With
  FAMILIAR_DEEP_TRIGGER off, a look is due after FAMILIAR_DEEP_EVERY (240) seconds of new speech, or at a lull
  (FAMILIAR_DEEP_LULL, 25 s without a final line) after FAMILIAR_DEEP_LULL_MIN (90) seconds of it, never within
  FAMILIAR_DEEP_GAP (90) of the last look's start; `deep` `fewer` doubles all three, `more` halves them (the same
  replay: 6.4, 11.8 and 22.9 looks an hour). Never two at once. Its system prompt is the session agent's canon,
  verbatim and cached; its one user turn is a cached block (the frame, where he is and who is there, the programme)
  and a block new each look: the clock and his picks, the mode, his `deep` (`more` and `fewer` each add a line), the
  cards on his phone in the last hour (the room's alone, by an
  allow-list, `server.deep_lists`: the quick tier's cards of the room's speech, person and talk cards and the look's
  own, each with his rating; any other card stays out, a kind not yet named there included: never an answer to a
  line he typed or to a direct question, talk mode's `answer` of its line to say included, nor a card about his
  words to the app, a ledger card, a notice, an afterglow, an attended talk's, a talk page's or a night card),
  the transcript of the last FAMILIAR_DEEP_WINDOW (900) seconds (what came before the last look marked as context),
  and the ask. The window and the cards are read after the programme, with no wait between them and the request. It
  answers NOTHING or one card, a facet and under 120 words (*(w22 D1)*, the point in its first sentence; D1: longer
  cards); most looks answer NOTHING. Its card is shown as the
  listener's are, marked `deep` (the card, above), outside the room's card spacing, and the room's next request is
  told of it (`<also_shown>`) so the quick tier never repeats it. A look never runs off the record (the server
  neither feeds nor ticks a listener then, and a look under way is closed as he goes off: `held` `off_record`, its
  speech counted again for the next), nor while a no-AIs ask waits for his answer, nor once End is asked (`familiar
  stop`, or an ended recording's upload). From the top of a stop no look begins and one under way is closed; its
  card, whenever it ends, is never shown (`held` `stopped`), and the stop never waits for a look still connecting.
  Lines his words to the app claimed and names a Chatham House span takes back are out of every later look, as they
  are out of the room's: when names are taken back, a look's card not yet told to the room goes, a conversation of
  the room's that holds one is dropped (as for a line it holds), the cards listed so far go, and a card written
  before (one the server no longer quotes, or of a request under way then) is neither listed nor told. A look that
  failed is tried again after 60 s with its speech; one refused is dropped. No look begins once the looks of the
  last hour cost FAMILIAR_DEEP_MAX_USD_HOUR ($2): a look that failed with no usage counts at an estimate of its input
  (4 characters a token, at the model's input price; log line `deep_estimated`), and a revived session counts its
  looks of the last hour from `requests.jsonl`. Each look is a `requests.jsonl` row (*(w19)* with `due`, why it came:
  `interval`, `lull`, `floor` or `nudge`, and for a nudge `nudge`: `card`, `proposal` or `typed`) and a server log line
  `deep` (`trigger` the same as `due`, *(w19)* `nudge`, `outcome`, `reason`, `facet`, `usd`, `usd_hour`, `latency_s`,
  *(w19)* `dial` (his `deep`; `cards` until w19), `mode`); *(w19)* each nudge taken is a log line `deep_nudge`
  (`reason`) and each change of the dial `deep_dial` (`dial`, `closed`: whether a look under way was closed). A look
  sends no `listener` message (above), so neither `due` nor `nudge` reaches a client.
- *(w2)* **One canon per agent.** A session's `agent` is `gregorovich` (also when absent) or `phosphor`; any other
  value, JSON `null` and the empty string included, is `agent_invalid`. Each agent has one canon, its own private one:
  `gregorovich`'s is FAMILIAR_CANON_PRIVATE, `phosphor`'s FAMILIAR_CANON_PHOSPHOR. Every session, personal or company,
  uses its agent's canon; `canon`, when present, must be the string `private` (the session agent's canon); any other
  value, JSON `null` included, is `canon_refused`. The system prompt of every model request is the session agent's
  canon file's bytes, verbatim (Hearth's `build_request`), never the other agent's; each request row records its
  sha256 as `system_sha256`. The listening frame, the transcript, any `say` and any `react` go in user turns.
- *(w14)* **Afterglow.** While afterglows are on (`FAMILIAR_AFTERGLOW`, the switch), a session's final transcript
  lines make up a conversation until it breaks up: no final line for `FAMILIAR_AFTERGLOW_QUIET` (90) seconds of
  *session audio* the speech-to-text has taken in (stored audio less what its engine still holds uncut), once its
  queue is empty and `FAMILIAR_AFTERGLOW_SETTLE` (10) wall seconds have passed since the last line. Audio time is the
  clock, never the wall: a dropout and time off the record both stand still on it, so neither looks like quiet. A
  final line that starts `FAMILIAR_AFTERGLOW_QUIET` seconds of audio or more after the last line's end closes the
  conversation before it where it arrives, so a backlog the phone re-sends after a dropout keeps its conversations
  apart, as the tape does (`familiar afterglow cut`). Going off the record is a boundary too (the Merge Captain, Dec
  3): the conversation under way closes at the audio second he went off and is written once he is back on, so its
  card (`boundary` `off_record`) shows after `ai_in`; nothing is asked while off, and a reply that lands while off
  waits for `ai_in`. It closes only once the speech-to-text has given out the words it held at the pause (the cut
  `ai_out` sends), so a quick off and on loses none of them; a session revived while off keeps the boundary (no audio
  is stored while off, so the pause is where its audio ends). His words to the app *(w12)* (a line with "app question",
  "feedback item" or "mark that", and the lines such a label claims after them) are never the afterglow's: they are
  left out of its conversation, as they are kept from the agent listening to the room. A conversation is closed once, whatever follows: at most one card each, written one at a time in
  the order they closed. One under `FAMILIAR_AFTERGLOW_MIN` (120) audio seconds or `FAMILIAR_AFTERGLOW_MIN_WORDS` (80) words makes no
  request (logged `afterglow_skipped` `short`). Otherwise one request, outside the listener's conversation, asks for
  `{glow, door, who}` or NOTHING; its system prompt is the canon of `FAMILIAR_AFTERGLOW_AGENT`, Phosphor's by default
  in every session (the one exception to the session agent's canon: Phosphor writes the afterglow, "the glow after
  it"), verbatim; when that canon cannot be read, the session agent's. It is announced by `listener` `thinking` with
  trigger `afterglow`, and its `done` carries `reason` for every outcome but `card` (`nothing` with `pass`;
  `stopped` or `switched_off` with `held`). NOTHING and every other reply that does not show is a row of
  `unshown.jsonl` (`step` `afterglow`). Its words are never in the server's log. Switched off, a session lets the
  conversation under way go, and any closed one not yet written, and tracks nothing; switched on again, the next
  conversation starts from then; a reply to one begun before a change of the switch shows nothing (held
  `switched_off`). Each change is kept in `session.json` (`afterglow_upto`, `afterglow_off`), so a revived session
  never takes up what was heard while off.
  - **At a stop** (End included), an afterglow still being written is waited for (at most its deadline), so its row
    and spend are the session's, and what it says is held `stopped`. The conversation under way closes unwritten
    (logged `afterglow_skipped` `ended`): the app lets a session go at End, so no client could show or keep its card.
  - **Keep.** LIKE on an afterglow (`like`, any liked reason, or the lens's `keep`) keeps it in the `kept.jsonl` of its
    session's day (the date of the session's folder, the day whose digest reads that session), so an evening
    session's afterglow kept after midnight is that day's memory, once; a later dislike (any disliked reason) takes it
    back out; a `dismiss` (a swipe on the lens) only clears a display. Only a change writes a row. A react on an
    afterglow never reaches the listener: it is not the listener's card. `--listener fake` writes afterglows with no network; `off` writes none.
- *(w6)* **The room in the listening frame.** The frame (the first user turn of a listener conversation) says where
  Atin is, "You are at <FAMILIAR_EVENT>.", and who is in the room: one line per speakable person of `FAMILIAR_PEOPLE`
  (*(w12)* attendees aside), in the file's order, `- <name> (speech-to-text has written it "<sounds_like>", ...): <one_line, at most 30 words>`
  (the parenthesis only with `sounds_like`, the colon and line only with a `one_line`). It then says that these names
  are often misspelt, to be read as the person they sound like (one that sounds like two as either, without
  choosing), and that the server shows a person's card by itself when a name is heard (*(d1)* one card naming both,
  for a tie), so the listener never writes a card that says who someone is. *(d1)* A person whose `status` says `not
  coming` has ` [NOT COMING: the people file says they are not at the event]` at the end of their line, and the frame
  then says never to write that such a person is here, present, attending or on the attendee list, nor that he could
  find them. Whatever the model writes, a listener card or proposal that names a not-coming person (their full name,
  or their surname of four or more letters written with a capital) loses each sentence that says someone is here,
  present, attending, in the room, on the attendee list or to be found (logged `not_here`); a card left empty is held
  `invalid`. It is built once per session
  (a fresh conversation after a reset gets the same text), so the cached prefix holds. Neither set: the frame is as
  in w5. In `serve`, a people file the listener cannot read leaves the roster out (logged `roster_off`); it never
  fails a session.
- *(Dec 5)* **Nothing is spoken; what would be said is a card.** Atin's ruling, Sat Dec 5 about 12:30 AM: he will not
  use the phone's speaker, and if the agent has something interesting to say he will echo it himself. The server sends
  no `proposal` and no `speak` (the `say_aloud` answer aside, with FAMILIAR_SAY_CARDS `on`, off in the deploy). Every
  line the listener offers to say (a proposal of the deciding model or the composer, a wake-word or typed answer that
  is a `say`) is shown, in every mode (talk mode and `spoken` `never` included), as an ordinary `card` with its full
  text: kind `answer` when it answers a line he typed or said to the agent (it carries that line's `ref`), else
  `comment`, the agent's `agent` voice as for any card, and the optional field `would_say: true`, which a phone may
  use to label it and today's phone ignores. The card spacing holds it as any card (the listener's `card_gap`); off
  the record it is held `off_record` (a line he typed to gets the usual notice). Its request row and its `done`
  carry `card_id`, never a `proposal_id`; a proposal left open by an older server is not reopened by a revive and no
  speech is owed. The rest of this item is the history of the proposal rules, no longer in force.
- *(w2)* **Speech waits for Atin's accept.** A proposal reaches clients only in a casual session that is on the
  record. In talk mode the server closes any proposal the listener returns at once (`proposal_closed`, `talk_mode`)
  and sends no `proposal`. A `speak` goes out only after a `react` `keep` on that proposal's id, received before its
  `expires_at`, and at most once per proposal. A `dismiss` closes it (`dismissed`); no accept by `expires_at` closes it
  (`expired`); going off the record, switching to talk, or `stop` closes every open proposal (`off_record`,
  `talk_mode`, `stopped`). *(w20)* His `prefs` `spoken` `never` does the same as talk mode without touching the
  mode: a proposal closes at once, unsent (`spoken_never`), and the one open when it comes closes `spoken_never`. A
  `react` on a closed proposal sends no `speak` and no error; on an id never sent to a
  client (a talk-mode proposal included) it is `unknown_id`. Every proposal the listener returns gets an id, a
  `proposals.jsonl` row with every field of a `proposal` message, and its request row's `proposal_id`, sent or not.
  Each listener reply is nothing, one card or one proposal. The model's reply says which, as one JSON object: a card
  is `{"kind": "comment"|"question"|"fact"|"remember", "text": ...}` (wave 1); a proposal is `{"kind": "say",
  "text": "<the line to speak>"}`; either text is under 40 words (*(w22 D1)* a card's, but for the longer lanes: D1:
  longer cards); anything else is nothing. The live listener parses
  every reply, from the model or a recorded one, through the same function. *(w5)* Only a `keep` accepts a proposal:
  a rating or a `stop` on an open proposal neither speaks nor closes it.
- *(w5)* **The deciding model and the composer.** Every listener request goes to the deciding model
  (`FAMILIAR_MODEL`, Haiku on the deploy). When its reply is a proposal (with `FAMILIAR_COMPOSE_FOR` `all`, a card too)
  that the card spacing lets through, the same request (same canon, same turns) goes to the composer (`FAMILIAR_COMPOSE_MODEL`), and the composer's reply
  is what shows: a card, a proposal or nothing. A reply of nothing, a card (by default), or one the spacing holds is
  the deciding model's alone. When the composer fails before answering (network, off the record, or an overload,
  which it never waits out) the deciding model's reply shows at once; when it refuses, nothing does. Both models read one append-only conversation: each assistant turn is the reply that
  was used, thinking blocks included, replayed byte for byte to both (the API drops, unbilled, a block the reading
  model cannot read: Haiku cannot read Opus's). Each model call is its own `requests.jsonl` row.
- *(d1)* **Safety cards** (`familiar/safety.py`; the Captain, Sat Dec 5, after day one, when the quick listener put
  crisis cards on his phone over a story about the past, garbled lines and a song lyric). A safety card is a card or a
  line to say that urges someone in the room to get help for their safety or health (an emergency or crisis number,
  the emergency room, not driving, someone to stay with them) or asks whether someone is safe: the listening frame asks
  the model to add `"safety": true` to one (the user turn, never the canon), and its words are checked as well. *(train
  59)* The words checked are crisis wording aimed at a person ("call 911", "go to the ER", "are you safe", "don't
  drive", someone collapsed), never safety or health as a subject: a card on an AI safety evaluation, a
  suicide-prevention study or emergency department research is an ordinary card, and the frame says so. It applies to what
  the room's listener would show: the deciding model's own card at a pause or an interval, a gate's quick card and its
  writer's, and a look of the deeper look; never an answer to a line he typed, a direct question's or an app
  question's (he asked). One written by the quick model (the deciding model's model, whatever lane) never shows as it
  comes, and at a gate never goes out first: the deeper writer (the composer, else FAMILIAR_DEEP_MODEL; never the
  deciding model's own model, so his `writer` `haiku` puts it to the deeper look's) is asked in a request of its own,
  the agent's canon verbatim as the system prompt and one user turn (`[familiar: a safety check]`: the card, the last
  ten minutes of final transcript lines, his claimed lines left out and unnamed lines without the name, and the rule:
  show it only when the danger is clearly his or someone's in the room, happening now and said in clear words; a story
  about the past, a lyric, a garbled line or a joke never is). It answers `{"safety_card", "show", "why", "text"}`.
  *(train 59)* A clear `"safety_card": false` (safety or health as a subject; nobody urged to get help) shows the card
  as the ordinary card it is and starts no quiet (`why` `not_safety`); anything else leaves it a safety card. Only a
  clear `"show": true` shows a safety card, in the writer's `text` when it gives one under 40 words. Anything else (no, an
  unreadable answer, a failed or late call, no deeper writer at all) shows nothing: `held` `safety`, the card in
  `unshown.jsonl` with reason `safety`, and the next request of the room's told it was not shown. The check is a
  `requests.jsonl` row (`step` `safety`, the request's `trigger`), bounded at 20 s and by the request's own deadline.
  One a deeper model wrote shows as it is. Once a safety card has been held or shown (each one starts the clock again),
  for 20 minutes: *(train 59)* a quick one is still put to the writer, told when the last was shown or held back and
  to show this one only for a new clear statement of present danger said since (a real emergency after a false alarm
  is never held unchecked); a deeper model's shows only when the final lines since hold such a statement (someone
  calling for help, a doctor or an ambulance, not breathing, collapsed, fainted, unresponsive, an allergic reaction,
  chest pain, a weapon, a fire, self-harm said in the first person), else it is held at once (`safety`, `why`
  `quiet`, nobody asked), and a `quiet` hold never starts the 20 minutes again. Off the record none of this runs: the server feeds and ticks
  no listener, and a check under way ends `off_record` (held as any reply then). A gated session's `decisions.jsonl`
  row says how it was screened (`safety`, The session folder).
- *(w13)* **Who said what.** With `FAMILIAR_VOICES` (and `--stt whisper`), each chunk speech-to-text transcribes is
  also cut into stretches of one voice, on the CPU of the server's own machine while Whisper runs (room audio goes
  nowhere else), and Whisper times its words: the chunk becomes one `transcript` line per stretch of words of one
  voice, each with `speaker` and `speaker_name`, at the time the line is emitted. A chunk one voice speaks is one
  line (measured: the same text as without speakers in 60 of 60 chunks; Whisper's word timing can move a word). A
  stretch is an enrolled voice (`atin`) when it is close to that voice's file, else a voice heard earlier in the
  session, else, with 2.5 s of speech, a new one (`s2`: Speaker 2, numbered from 2 when a voice is enrolled, in the
  order first heard); a stretch too short to tell takes the voice it was read as, or the voice beside it, when its
  sound could be that voice, and is then a line of its own under that voice that can never name it; else it makes a
  line with no `speaker`. Voices are kept in memory for the session only: nothing about anyone's voice is written but the enrolled
  files, and a revived session numbers its new voices after every number its files have used, so a number is never
  a second voice's. A voice of the session is renamed only by its own words, and a wrong name is the one thing
  this must never do, so both the sound and the words must say so. The sound: a span is given its voice whole, so
  a second of a newcomer at its edge goes with it; the sentence that holds the `I'm ...` is therefore heard again
  alone, and must be close to the voice as it stood before the chunk and to the rest of its own line, each where
  there is one (a second of sound at least, 0.50 close), and no further than 0.42 from the span that first opened
  the voice, which a newcomer taken into the voice since has not changed; a voice the chunk itself opened has
  nothing before it, and only words inside the span that opened it may name it, heard against the rest of that
  span's sound, words or none (`Diarizer.own_words`, on the voice thread, waited for 1 s at most), or the line
  names no one. Speech-to-text times a word a few tenths of a second off where the voice changes, so the sentence
  may begin in the last of the voice before it, or end in the first of the one after; with 0.4 s cut from each
  side its line has other sound on, what is left must therefore still be the voice by the bar a span is (0.42
  close to the same two, and to the span that first opened the voice) (the row's
  `speaker_own` false, the server's only: on no message and in no file; server log `speaker_not_own`). A segment
  Whisper timed no word of is never heard again, so an `I'm ...` in it names no one. The words: the capitalised words right after `I'm`, `I am` or `my name
  is`, at the start of the voice's turn: nothing but greetings may stand before the phrase, in its sentence
  (`Hi Atin, I'm ...`; a capitalised word is a greeted name only right after a greeting, since Whisper capitalises
  every sentence's first word), in the sentences before it in the line (`Hello there. I'm ...`), and in what the
  voice has said since another voice last said a line of its own. Anything else before it names no one (`he said
  I'm ...`, `let's say I'm ...`, `Okay. If I'm ...`, `He walks up and says. I'm ...`, a story in one line and its
  quote in the next), as does `he said` after the name: the rule lists what may come before, not what may not, so
  an introduction in the middle of a turn is missed on purpose. A listener's `Mm-hmm.`, `Really?` or single word
  ends no one's turn; a line with no `speaker` that says more than a greeting may be anyone's story, so after it,
  and after a restart, no voice is named until a line with a `speaker` and words of its own has gone by. A voice
  that has already spoken is named only in answer: the line of its own before its turn asked who someone is
  (`What's your name?`, `And you are?`, `your name`, `Who are you?` as the whole question, never `Who are you
  rooting for?`, `introduce yourself`) or was itself an introduction (`I'm Atin.`), since anything else a listener
  says (`Oh my God.`, `Go on.`, `Then what?`) may stand between a story and its quote; a bare `And you?` asks what
  the line before it asked, and nothing of its own; a voice's first words need no asking. A quotation mark speech-to-text wrote
  before the phrase names no one. The words are a person of the people file (`person` on the event) when the file settles them on one
  person and they are that person's whole name as it is said (initials and what the file adds in brackets or
  after a comma, a slash or a bar aside, or as the file says the whole name sounds) and the clause ends with the
  name (`I'm Ronan Varga pilled` names no one); the voice then shows under the person's `shown_as`, else under
  the name as it is said. A first name alone shows the voice under that first name, as no person, and only where
  the clause ends with it and it is not also an ordinary word (`I'm Dean of ...`); words the file does not hold
  name the voice as said after `my name is`, where the clause ends with them, and no one after `I'm`. A possessive
  (`I'm Bob Smith's assistant`) names no one, nor do two different names in one line, whichever phrase is the
  speaker's own, and the first name a voice gives stands. A name stands only with its `speakers` event: where
  the event cannot be kept, the line goes out under the name the voice had. A line that was his words to the app
  (plain in its words, or claimed by a label after it) names no one: a name it gave its voice is taken back,
  `speakers` `withdrawn` (server log `speakers_withdrawn`), and the listener is told in one line. A producer that resumes is sent one
  `speakers` event, `resumed`, with every correction of the session (none when no event ever changed anything), so
  the lines a phone kept follow a correction it was away for; applied to lines as first told, or as any earlier
  event left them, it gives what the events in order give, and applied twice it changes nothing.
  The `speakers` event `introduced` comes before the line that says it, which
  already carries the name. Two voices that turn out to be one are joined: `same_voice`; not where the one that went has
  said who it is and the one that stays is an enrolled voice or said another name (a first name alone that begins
  the other's whole name is the same name, as is the same person of the people file): the words and the voice
  model cannot both be right, so neither is shown. The lines keep their voices, each of the two that is a voice
  of the session shows under its number and is never named again, and a `speakers` event says so: `apart` (server
  log `speakers_kept_apart`). A voice later joined with one of them shares that: its lines move, under the
  number, and no line of a voice kept apart ever moves to an enrolled voice. `transcript.jsonl` keeps
  each line as first told; the session's `speakers` events, applied in order, bring it up to date
  (`familiar.speakers.resolved`; the day's digest reads it that way, each line as `Name: text`). The listener's
  transcript carries each line as `Name: text`, and a `speakers` event that changes a line it has read as one line
  in brackets before the next line (two on one line are read in order, the second against the names the first
  left; a line that is his words to the app, said or claimed after, never reaches the listener, and what it showed
  of the voices still does); earlier turns are never rewritten. Its frame says a line may begin with a
  name, in the same words whether or not voices are on.
  **Under the Chatham House rule no model reads who spoke.** A line heard in a Chatham House span of the session
  (W15 Rules', read through `talks.session_rules`), or in a talk attended in it whose record is under the rule as
  the pages read it (`chatham` anything but `false`: from his arrival, or the talk's start, to its end or his
  leaving), goes to the room's listener and the gate's models as its words alone: no `Name:`, no `Speaker 2:`, not
  his own name, and no line in brackets about a voice. The digest and the night cards read such a line the same
  way (`familiar.digest.told`; Night settles it from the session itself, since a day's view keeps neither its whole
  events nor its clock). It fails closed: when the rules cannot be read, when a record that names the session
  cannot be read, or when there is a span and the line cannot be timed (its capture clock still unsettled, or no
  clock at all), no speaker goes out. A session with no talks watches no audio arrive, so there a line counts from
  when it was heard (by a clock read from the session's files) to when it was emitted; and in a session the phone
  began offline (`began_at` before `started_at`) a line counts from where the phone's own Start places it. A span
  that reaches back
  (W15's runs from the talk's start, and is known only once the rule is said) takes the names out of what the
  listener already holds, within a second of the events file showing it, in every session (the listener's own
  tick reads the spans). A line not yet sent is held as its words alone and the lines about voices go. Where a
  line already stands in the conversation, what the model itself wrote after reading it may say the name too, so
  the conversation is dropped whole and the next request opens a fresh one (`Engine.unname`, the shadow's too;
  listener log `conversation_reset` reason `unnamed`, server log `names_withheld`). A request under way that read
  such a line finishes: its further calls carry the lines unnamed, and nothing of it joins the conversation
  (`turn_dropped`). A card the model wrote from a named line may say the name, and a `react` quotes its card's
  text to the model: from then on a reaction to any card or proposal written before, or by a request under way
  then, is carried without the quote (its kind and verdict still go), and Jev is told of none of them as shown. So
  no later request names anyone in the span; a request already made cannot be unmade. A line his words to the app
  claimed stays out under either form, named or not. The transcript, its file, the
  `speakers` events and his own screens keep
  who spoke (he is in the room), and a name a voice gave inside a span still stands on its lines outside it. A
  session with no voice told reads no rule and is as it was. The voice model never costs a line its words or its pace:
  a chunk's words wait at most 4 s for its voices, a chunk that arrives while the voice model is still on an
  earlier one is not sent to it, and either goes out without speakers, as does one the model failed on or whose
  timed words are not the line's words (server log `voices_missed`, `why`: `late`, `busy`, `words` or the error;
  a failure in the names is `speakers_error`). Once warm the server logs `voices` (`folder`, `on`, and `enrolled`
  or `why`): a model that cannot load or run means no speakers, never no server. Measured on Atlas:
  `docs/research/w13-diarize.md`.
- *(w6)* **The composer's research.** With the composer on and a tool configured (web search unless
  `FAMILIAR_COMPOSE_SEARCH` is `off`; dossiers when `FAMILIAR_DOSSIERS` names a folder), the first user turn of every
  conversation is followed by one system message: a line saying the tools are for lines to say aloud, that a search
  query names only a public person, organisation or event and a topic (never words said in the room, nothing about
  Atin, nothing from a dossier that is not already public), then a `tool_addition` per tool, by value (`web_search`,
  server-side, `max_uses` 1; `read_dossier` `{slug}`, run by the server from the dossier folder, whose slugs and names
  its description lists). Every request then carries the beta `inline-tools-2026-09-15`, never a `tools` key, and the
  canon stays the system prompt verbatim. A research setting that cannot be read when a session starts (the dossier
  folder gone) runs that session without research and logs `research_off`; `serve` refuses a bad one at start.
  - The deciding model is asked with `tool_choice` none and never calls a tool; its request ends with a system note
    saying so (a `say` that needs a fact is researched before it is spoken), which the conversation keeps only before
    a deciding reply it keeps. A deciding reply with no text at all (it stopped where it would have called a tool)
    wants research, and the composer is asked as for a proposal, with the request as it was before the note.
  - *(Dec 5)* The composer is asked for a line to say in either mode, and the line shows as a card (Nothing is
    spoken, above); the server tells the listener the mode at a session's start and at each switch. Cards are composed as in w5.
  - The composer may read a dossier (run here, then it is asked again with the result) or search (a paused search is
    resumed): at most 4 calls per request; none is begun with under 2 s left before the deadline, and one still
    running at the deadline is closed. Out of calls before the deadline, the deciding model's reply shows.
  - What the conversation keeps of a composed reply: when it ended its turn (`end_turn`) with text, its turns, or,
    when it used a tool, only its line as one text block, so search results and dossiers never ride later requests;
    otherwise the note and the deciding model's reply. The line is the text after the reply's last tool block (a
    sentence before a search is not part of it), else all its text.
  - A composed reply ready later than `FAMILIAR_COMPOSE_DEADLINE` seconds after its request began shows nothing
    (`held` `late`), and so does the deciding model's when the composer fails or is closed after the deadline; the
    next user turn then says the last reply was not shown (`<not_shown reason="late">`). Before the deadline a
    composer failure shows the deciding model's reply as in w5, and that call's row is the one credited with it.
  - A deciding request the API refuses (HTTP 400 or 413) starts a fresh conversation (`conversation_reset`) carrying
    what it held; refused again with nothing before it, what it carried is dropped. A conversation whose last deciding
    prompt passed 80,000 tokens starts afresh too. What a failed request carries forward is capped (200 lines, 20 typed
    notes, 50 reactions, the newest kept). A slug not in the folder answers an error result; nothing outside the
    folder is read.
- *(w13)* **Who decides.** A session decides by `model` (the deciding model at its pauses, as in w5), `jev` (Jev looks
  at every final line; when its gate opens, the deciding model and the writer, the composer's model when the composer
  is on, else the deciding model, are asked at once) or `both` (either may put a card up; the card spacing and the one
  conversation keep them from doubling). Whichever does not decide
  shadows unless `FAMILIAR_SHADOW` is `off`: it is asked at the same moments and its answer is only logged. A typed
  line is answered as in w8 in every mode. The server tells the listener what the session asks for at its start and
  at each switch (with the mode), and keeps the listener's answer as what is in force: `model` when Jev cannot be used
  (`FAMILIAR_JEV` off, no key, a key refused), and `model` for a listener that does not take the setting (`--listener
  fake`, `off`), which never writes `decisions.jsonl`. `session.json` keeps what the start asked for; a revived
  session asks again for its last `decide` event's `by`, else that. With Jev off nothing else changes.
  - *(w13)* **The quick card and its replacement.** When the gate opens, the deciding model and the writer are asked
    at once. When the deciding model's card is ready first it shows first (its request ends with it, as any other),
    and the writer's answer follows as a request of its own (`trigger` `gate`, begun and ended at once): when it is a
    card and the quick card was shown, the new card has its own id and `replaces` that card's id (`card.replaces`,
    below); both stay in the history in order and both stay reactable; when the quick card was not shown, the
    writer's card goes out as any card. When both answers are ready together, or the writer's first, or the deciding
    model wrote no card, there is one request and one card: the writer's when it wrote one, else the quick one. The
    writer's card never waits for the quick answer: when the writer has a card first it goes out at once, and the
    quick answer is only logged when it comes. The writer is given 12 s (later than that the quick card stands) and
    the quick answer 6 s. *(w13)* With research on (w6) and outside talk mode the writer may read a dossier or
    search, as the composer does: it is asked without the deciding model's note and with a free tool choice, in the
    composer's loop (at most 4 calls, each a `write` row with its `tools`) and under `FAMILIAR_COMPOSE_DEADLINE`
    in place of the 12 s; its `decisions.jsonl` row carries the seconds and spend of all its calls, and the
    conversation keeps a researched reply as its line alone. The quick answer never calls a tool, and in talk mode
    the writer does not either. *(w13)* When neither answered (the network, an overload, off the record under the
    calls, a history the API refused, once, in a fresh conversation) the open waits again with its words and is
    asked again as any open is: after the retry wait, counted from the failure, once he is back on the record, and
    no later than 60 s after it opened (then `held` `late`, or `card_gap` inside the card spacing). A newer open that
    waits asks about its words instead (`held` `superseded`), and once the deciding model decides alone (a switch to
    `model`, a refused key) the words are its own to read (`held` `switched`). A typed line that arrives while the
    writer researches waits for it as it waits behind the composer's research: with little of its own time left it
    is answered by the deciding model, or told why not (`late`). Off the record under the writer's call after a
    quick card ends the writer's request `held` `off_record`. In talk mode a line to say never takes a card's place. With no composer
    (`FAMILIAR_COMPOSE_MODEL` off) one model is asked, as the writer. The server remembers the card of the newest 64 requests for this; another replacement of the same moment
    takes the newest card's place. *(w19)* With `FAMILIAR_WRITER_CACHE` on, a writer request reads the conversation
    from the cache up to the turn the writer was last asked on, and writes only what came after.
  - *(w13)* **Off the record, asked.** When Jev hears someone ask that something be kept off the record, the listener
    asks Atin with a card the server writes itself, kind `notice`: "Someone asked to keep that off the record. Go off
    the record?" Its request has `trigger` `private`, and its `done` is `card` with the notice's id. It is outside the
    card spacing; off the record it is not shown (`held` `off_record`), and a text that is empty or not under 40
    words is not shown (`held` `invalid`). It never pauses anything by itself. He is never asked about words that
    end at or before his last off-the-record pause (the server tells the listener the pause's second as he goes
    off): he has already done what they ask. While he is off the record nothing is asked and no `private` request
    starts: a look under way when he went off ends then, and its words are before the pause.
    *(d3)* Two tiers decide, and either asks. Main's own condition stands unchanged (`gate.asks_bare`): its bare words (`PRIVATE_WORDS`) anywhere in its
    space-joined window, at Jev 0.60 or more. The forms add offers (`gate.asks_private`, at Jev 0.25): someone
    asking, in their own words, not to be recorded or shared ("keep this off the record", "can we go off the
    record?", "can we have an off the record conversation?", "between us, ...", "please don't repeat this", "could
    you stop recording?", "I'd rather not be recorded", "can you delete that?"), or remarking to him that they are
    recorded ("hang on, so you're recording us?", "is this being recorded?"). Talk about recording is no form (an
    offer, a report, a word used of something else, reported speech), but main's words on it still ask at 0.60, as
    on main. The forms read the window's lines each to its own end (a transcript line often has no end
    punctuation), and reported speech only within its sentence. *(the Merge Captain's ruling, Dec 6, about 2 AM)*
    The backstop has no mention veto: six rounds of fresh sets found one eating real asks, so it is main's condition
    exactly, and every line main offers on, the head offers on (`tests/test_d3_off_record_lines.py`, every set of
    the verifiers and Astra, through the listener). Cutting main's own false prompts waits until after the
    conference, with those sets as the bench. The log line `private_ask` says which asked (`by`: `forms` or
    `words`).
- *(w8)* **A typed line is always answered.** A request that carries a `say` ends, within FAMILIAR_ANSWER_DEADLINE
  seconds of the line (plus about 1 s to close a call, and up to 1 s for the server's tick), in something he can read:
  - The listening frame says a typed line is Atin speaking to the agent directly and is owed a direct answer to what
    he asked, never NOTHING and never a question for the room unless he asked for one; the turn that carries it ends
    by saying so again. Its reply is `{"kind": "answer", "text": ...}`, or `question` or `say` when what he asks for is
    a question to ask or a line to say aloud. A reply of any other kind shows as an `answer`. An `answer` to anything
    else (nothing typed) shows as a `comment`.
  - *(d1)* **What the app does.** Before that last note, the turn says in about 120 words what the app itself does
    for him (`canon.APP_NOTE`, from this file): his keys to the app, typed or said, with their typed close forms (W12,
    below); "my day"; that a typed answer runs as long as the question needs or as he asks; LIKE or DON'T LIKE, MORE
    and NOTE on a card; *(w22 D3)* the FEEDBACK key and HIGHLIGHT, one sentence each; the recording key off the record;
    START and END on a talk's card; the Menu's rows; and that the agent can save or log nothing itself, so it names the
    words or the key (the Captain, Sat Dec 5: on day one an answer said no feedback tool existed, then offered a keep
    button). Never in a canon.
  - *(d1)* **A long answer, asked for.** A typed line that asks for one (`canon.wants_long`: "as long as you want",
    "in detail", "go long", "full answer", "tell me more", "elaborate" and close forms, or "More?" typed alone) ends its
    turn with `canon.LONG_NOTE` in the usual note's place: answer as fully as it needs, up to about 250 words of
    plain sentences. What shows is an `answer` card with the whole text, its line breaks kept (at most one blank
    line). The phone draws a reply in its conversation, and a card's page, whole; the feed's card and the lens show
    its first lines. *(w22 D1)* Any other typed line's note asks for 30 words or fewer when that answers it, and
    longer, up to 250, when the question needs it; every typed line's reply is read under the same limit (D1: longer
    cards).
  - The card spacing never holds it (it still counts as the last card). The wait after a failed request does not
    delay it.
  - It is read leniently: the first JSON object with a text, whatever is around it, its inner quotes escaped or not;
    with no object at all, its words. *(w22 D1)* One of 300 words or more (`protocol.LONG_MAX_WORDS`), NOTHING, or one
    that cannot be read is asked for once
    more (`step` `again`), saying what was wrong, never with a tool (asked for in 250 words or fewer). Still too long,
    it is shortened: its whole
    sentences that fit, else its first words and an ellipsis. A shortened line to say aloud is an `answer`, never
    offered. A call that fails on the network or with a server error is made once more; an overload is waited out only
    while there is time. An HTTP 400 or 413 starts a fresh conversation, in which the line is asked again.
  - FAMILIAR_ANSWER_BY `decide`: the composer is asked only for a line to say aloud (not in talk mode), or, in any
    mode, when the deciding reply has no text at all because it wants a tool, or hands the line over to be looked up:
    with research on, the deciding model's note offers `{"kind": "research", "text": "<what to find>"}` for a line
    that needs a web search or a dossier. When the composer then has no answer in time, the deciding model is asked
    once more to answer from what it knows and say what it could not check; asked for research again, there is no
    answer (`unknown_kind`); *(w9)* his notice then gives the look-up's own reason (it took too long, the model could
    not be reached, ...), and when nothing shows, the hand-over is a `replaced` row of `unshown.jsonl`. `compose`: for
    every typed line. Its time ends 4 s before the deadline, or at FAMILIAR_COMPOSE_DEADLINE if sooner. An over-long
    composed reply is asked for once more from the composer. When it has no usable reply, the deciding model's shows; a
    composed `late` never holds it. A model that declines ends the request.
  - Text only: an `answer` is never spoken. *(Dec 5)* A `say` is no proposal any more, in either mode: its text shows
    as an `answer` card with `would_say: true` (`done` is `card`; Nothing is spoken, above).
  - With no answer, the server sends a card of kind `notice`: `No answer to "<the last line's first 8 words>" [and
    <n> earlier line(s)]: <why>. Type it again to ask again.` The reasons, in plain words, are `protocol.NO_ANSWER`
    (*(w13)* `lost` for a line sent again that nothing answers any longer: `say`, above).
    Its id is the `done`'s `card_id` (`outcome` `pass` after NOTHING, `error`, `dropped` or `held`) and on no request
    row. The line is not asked again on its own. When the model replied but nothing it said could be shown, its next
    turn says he saw no answer; after a failed call the line is not in its conversation at all. A line that has waited
    the whole time behind another request ends so too (its own `thinking` and `done`, no call), and so does one the
    listener raised on, and one no request took before the session stopped (`held` `stopped`, as a line typed
    while the session stops is at once). A deciding call without a
    typed line, and the composer it asks, are closed after 60 s, so none blocks for longer.
  - A line asked for once more follows the reply that fell short. When that reply had no text at all, the ask is added
    to the typed turn of that one request, so two user turns never stand together; the kept conversation is unchanged.
  - Off the record wins. Nothing is sent while off, notices included. An answer that lands while off stays held
    (`off_record`) and never shows, even when `ai_in` comes before the server's next tick has taken it; once he is back
    on the record, a notice says why (the next turn tells the listener its reply was not seen). Notices owed are kept in
    `session.json` (`notices_owed`), so a restart still pays them. A line typed while off, or whose first call was given
    up on going off, is asked when he is back, its time counted from then. A switch of mode does not restart that time.
  - Every client shows both kinds with no change: the app names an unknown kind by its own name (0.5 `ANSWER`,
    `NOTICE`), and so do the web panel and the lens. The digest leaves notices out. `--listener fake` and `off` are as
    before: neither answers a typed line, and neither sends a notice; *(w13)* the fake does with `FAMILIAR_FAKE_ANSWER=1`.
  - *(w13)* Whatever settles a typed line carries its `ref`: its `answer` or `question` card, the proposal that answers
    it (and the `answer` card talk mode makes of one), or its `notice`, whenever and however it is sent, so a client
    knows which of its lines is answered. A line typed on a card's page names that card as its subject in the user
    turn that carries it.
- *(w8)* **Nothing is dropped silently.** Every model reply that does not show as it came, for any trigger, is a row
  of `unshown.jsonl`, written when its request ends, never in the server's log: `at`, `listener_id`, `trigger`, `step`
  (`decide`, `compose`, `again`), `model`, `reason`, `text` (the reply's text, at most 8,000 characters, empty for a
  call that failed; never its thinking) and, for a failed call, `error`. An untyped request that shows something adds
  no row; a typed one keeps the rows of the replies it passed over. `reason` is one of:
  - `nothing` (it said NOTHING), `empty` (no text at all), `not_json` (not exactly one JSON object; for a typed line,
    nothing that can be read), `unknown_kind`, `no_text` (no text in the object), `too_long` (*(w22 D1)* its lane's
    limit or more: D1: longer cards);
  - `card_gap`, `late`, `off_record`, `talk_mode`, *(w20)* `spoken_never`, `stopped`, `invalid`: held, as in `held`; *(w19)* `deep_off`: a
    look of the deeper look closed as he turned Deeper cards off (`prefs` `deep` `off`); *(d1)* `safety`: a safety card
    held (Safety cards), with a row of `step` `safety` for the deeper writer's answer when it gave one;
  - `error` (the call failed), `refusal`, and `replaced` (a deciding reply the composer's took the place of, when
    neither showed).

  A `done`'s `outcome` is `pass` only when the reply was NOTHING (the composer's included); a reply that showed nothing
  for another reason of its own is `dropped`, with that `reason`. `held` and `error` are as in w5. The app on main shows
  a new outcome and its `reason` in its TECH view as they come. Nothing said off the record is ever in the file.
- *(w12)* **His words to the app: app questions and feedback items** (`familiar/help.py`). Every final transcript line
  and every typed line is read for two keys. It is his phone and his mic, but the room speaks into it too, so the
  phrase is the key and only as a label: it opens a clause (the start of the line, or after `.` `!` `?` `,` `;` `:` or a
  dash), with nothing before it in the clause but a lead of fillers (`oh`, `okay`, `so`, `hey Familiar`, ...), an
  intro (`I have`, `here's`, `that's`, `this is`, ...), an article (`a`, `an`, `another`, `my`) and an adjective
  (`quick`, `new`, ...), at most 7 words; said inside a sentence ("the killer app question", "every feedback item")
  it is the room's. After an intro or an article the key must also end its clause, or be followed by a colon or a
  dash: "I have an app question. How ..." and "That's a feedback item: ..." count, "I have an app question for the
  speaker" and "that's a feedback item for the vendor" do not.
  - **App question**: `app question`, any case, a hyphen or none. What Whisper writes for it now and then (`At
    question`, `Up question`, `Ab question`, `Add question`, `Ask question`, `Ap`, `Apps`: measured with eight voices,
    `docs/research/w12-help.md`) counts only as its own label: fillers alone before it, and a stop or a comma right
    after it (`At question, how ...`, `Up question.`; never `At question time`). Never `a question` or `I have a
    question`, which Whisper also writes for it but which the room says at every Q&A.
  - **Mark**: `mark that`, opening a clause with fillers alone before it ("Okay, mark that.", "That's great, mark
    that."); never after other words ("did you mark that down", "we should mark that date"), never `Mark, that's`,
    never with a verb straight after it (`Mark that was a great talk`: Mark is a person), never after an app question
    or a feedback item in its sentence ("Feedback item: mark that is too easy to trigger" is an item about marks).
    Its words, as he said them: the rest of its sentence ("Mark that: ask her about the vagus paper"), else the next
    sentence when that is not a key's ("Okay, mark that. Ask her ..."), never further, and never a later key's; a
    `one`, `down`, `please` or `now` straight after it is dropped ("Mark that one."). It never waits for a next line.
    A false mark costs a timestamp and a small card, and keeps its line from the room's listener. Measured: 78 of 80
    Whisper lines of five mark phrasings, none of 48 room ones.
  - *(d1)* **Typed close forms** (the Captain, Sat Dec 5: on day one "log that as feedback" and "save this convo",
    typed, logged nothing). Typed only, never said, a few more phrases are the same keys (`help.FORMS`): for an item,
    `log that as feedback` (`this`, `it`; `as a feedback item`), `that's feedback` (`thats`, `that is`, `this is`);
    for a mark, `save this`, `save that`, `mark this`, `keep this`, `keep that`, each with an object or not
    (`conversation`, `convo`, `chat`, `moment`, `one`, `thought`, ...) and a tail or not (`as a note`, `as of note`,
    `for later`, `please`). Each counts only where the typed line or one of its sentences opens with it, after at most
    a greeting or a filler (`Oh,`, `Hey Familiar,`, `Please`), and when nothing, a stop, a comma, a colon or a dash
    follows it: "Lovely panel! Save this chat as a note." marks; "Keep this short.", "Save this for the end of the
    talk", "That's feedback for the speaker." and "Can you save this?" only go to the agent, and so does a form that
    is itself asked about ("Save this?", "That's feedback, right?"): nothing is filed. **The key alone** is a line
    that is nothing but the form, greetings and fillers (`oh`, `okay`, `please`, `thanks`, an agent's name), with no
    question mark: it is the app's, and no model is asked. **Anything more in the line,** before the form or after
    it ("What was that paper? Save this for me.", "Save this. Translate the last sentence."), keeps the key and sends
    the line to the agent as any typed line, as it went before d1: its `say` event has no `to`, its answer carries its
    `ref`, and the key's card carries none (unless an older key is in the line too: then it is the app's, as before).
    An item's words: what follows a colon or a dash, whatever it says ("Log that as feedback: show the zoom level.");
    else what follows the form in the line, unless that asks or bids the agent (a question mark, or a sentence that
    opens with a question word, a request such as `tell`, an agent's name, or a modal before its subject) and there
    are words before the form; else the words before it. Only a form with no words of its own on either side takes
    the line before it, as "That's a feedback item." does (his typed line, or one of his to the app), else the next
    line typed. A mark's words are as "mark that"'s, none when a question or a bid follows it. The old keys are as
    they were.
  - **Feedback item**: `feedback item`, singular; typed, also `feedback:` opening a clause. By his own names too,
    the same key in every way, said or typed, leading or trailing, with a colon or none: `app request`, `feature
    request`, `bug report` (Atin, Thu Dec 3, 8:33 AM: "So that's an app request." after a request, and nothing was
    saved), except that these, everyday words at a tech conference, lead only after fillers (`So, app request.`) or
    in a that's-frame (`that's`, `that is`, `this is`, `it's`, then `a`, `an` or `another`: `So that's an app
    request.`); after another article, a possessive, a verb or an intro (`a bug report`, `my feature request`, `I
    filed a bug report`, `I have a feature request.`) the line is the room's (Captain, Dec 3; `help.NAMED_LEAD`).
    *(w12)* `app requests` is the same key too, as Whisper writes his spoken `app request` (Atin, Thu Dec 3, 10:02 AM,
    in one of his sessions: "App requests." twice, then his words on the next line, and nothing was logged), but
    only that artefact (Merge Captain, Dec 3, after a verifier found room talk claimed; `help.PLURAL`): in the line's
    first sentence, with nothing before it but fillers (never `and`, `also`, `now` or `right`), and nothing, a full stop
    or a colon after it (`App requests.`, `App requests: the cards are small.`, `So, app requests. The photo never
    loaded.`). Never as a later sentence (`What do we get most? App requests.`), never with a comma, a semicolon, a
    dash, `!` or `?` after it (`App requests, the cards ...`, `App requests – location and camera.`, `App requests! So
    many.`), never in a sentence (`The app requests location access.`), and never `feature requests` or `bug reports`,
    which are always the room's (`Bug reports, we triage on Mondays.`). "App requests." said again alone, or beside a
    bare item label either way round ("App requests." then "App request." or "Feedback item.", or the singular first:
    Whisper may spell his repeat either way), while the first still waits (the next line, or the next sentence of its
    line), is one label: one item, its words what comes after the last, its lines every line that said it, its wait from
    the last, and with none the line before the first, once, as a bare label takes. Any other label, a singular said
    twice included, ends the wait before it as any key does ("The cards are too small." then "Feedback item." then
    "Feedback item." logs the cards, and the next line as a second item). Never `feedback items`, and never a sentence
    that asks with nothing after the key (`Feedback item?`, `App request?`, `App requests?`), so "How can I log feedback
    items?" is not an item (as an app question it is answered). Spoken, `feedback:` is not a key. `app request` is never
    an app question,
    nor `app question` an item. A filler before a key (`So, app request. The cards ...`) is not words before it.
  - **Their words** (one transcript line is a 4 to 12 s chunk of the room, so the room is often in it too):
    - after a colon or a dash, what follows it (`App question: how do I end?`, `Feedback item - the cards ...`);
    - with a lead that looks back (`that's a`, `this is a`, `it's a`), what came before it in its line, else the line
      before (below), else what follows it ("Oh, that's a feedback item." after "Testing one, two, three, four.");
    - an app question takes the words that ask, before it or after it, when just one of them ends in `?` ("How do I
      end a session? App question. So the next slide ..." asks how to end a session);
    - a key that ends its line (nothing after it before the next key) waits like a key said alone: his words may be
      the next line, and what came before it in its line is taken only when no line of his comes ("... across all
      three cohorts. Feedback item." then "The countdown is wrong for Saturday." logs the countdown);
    - else what came before it when it closes its sentence after words ("The cards are too small, feedback item.");
      a key that is a sentence of its own between words cannot tell his from the room's ("The photo never loaded.
      Feedback item. So the next slide ..." and "... three cohorts. Feedback item. The countdown is wrong."), so an
      item takes both and an app question the words before it; else what follows it ("Feedback item. The countdown
      ...", "... three cohorts. Feedback item, the countdown is wrong."), up to the next key's clause.
    Fillers and stops at either end are dropped. A line may hold several keys, each with its own words.
  - **Said alone.** A key with no words in its line takes the next line said within 20 s (`WAIT_S`); typed alone, the
    next line typed (a typed line is never taken by a key the room said, nor a said line by a typed key). An app
    question takes instead the final line just before it when that ended in `?` and was said within 10 s, and either
    key with a lead that looks back takes the line before it (an item: within 120 s). The line before is only ever
    one said before the key, of the key's own kind (said or typed), or one of his own to the app, which gives an item
    what it said (its question, after "App question. How do I change the voice?" or after "How do I change the
    voice?" then "App question.") and an app question nothing (his question is never asked twice). A typed key never
    takes the room's words: only what he typed or said to the app. A line with keys of its own ends an earlier wait
    as it is. A wait ends when a line of its kind said more than 20 s after the key comes, or, with none, once 20 s
    have passed and (said) the audio the transcriber has returned from is 32 s past the key (`WAIT_S` plus
    `help.CATCH_UP_S`, a transcript chunk at most): words said in time but transcribed late, after the phone was out
    of reach and its backlog came at once, still fill it. Going
    off the record leaves a wait open: the words just before the pause, transcribed after it, may be its own. A wait
    that ends, or that a stop ends: the words before the key in its line, if any; else an item takes the line before
    it (or none), and an app question shows a `notice` saying no question came with it (`help.ALONE_TEXT`; none at a
    stop while off, where nothing is left to ask).
  - **Said again.** The question he just asked, said again in the same words within 10 s ("How can I log feedback
    items? App question. How can I log feedback items?" across lines), is his too, and shows nothing more. Only a
    line said: a typed line is never taken as a repeat, and goes to the agent, which answers it (w8).
  - **When it was said.** What goes with what follows when each line was said, not when it was transcribed, in
    seconds on the session's clock (since `started_at`): a line heard at its `audio_end` plus the seconds off the
    record before it (`record_clock`), a typed line when it was typed. So lines transcribed together after the phone
    was out of reach mean what they meant when said, and a span off the record counts as the time it was.
  - **Never the room's.** A line with a key, and a line a key said alone took, go to no request of the room's
    listener and to no read of the ledger *(w14)* (a person named in it is still carded). The room's listener gets every
    other final line at once, so its pause request comes on time; a line a label on a later line claims ("How do I end a
    session?" then "App question.", or "... then "That's a feedback item.") is then taken out of every later request
    (`listener.forget`, by its `audio_start` and text): out of the lines not yet sent, and out of the conversation so
    far, where that whole transcript line reads `[mm:ss] ` plus `listener.FORGOTTEN` (never part of another line); a
    request under way when the claim comes has its turn cleared as it joins the conversation. The limit: a room request
    made in the seconds between the line and its label has carried it, and cannot be unmade (Captain, Dec 3: room timing
    comes first; it is his own words, to the same providers). A typed one's `say` event carries `to` `app`; the digest
    leaves those out, with `help`, `feedback` and `mark` cards. A rating of a `help`, `feedback` or `mark` card, or of a
    notice about his words to the app (`help.app_notice`), is recorded as ever and not carried to the listener.
  - **The answer.** An app question is a listener request of its own (trigger `help`, `thinking` at once, never
    behind a request of the room's), one model call (step `help`) to the composer (FAMILIAR_COMPOSE_MODEL, Opus on
    the deploy; the deciding model when the composer is off), whatever FAMILIAR_ANSWER_BY says, in a one-turn
    conversation of its own: the system prompt is the session agent's canon, verbatim as ever; the user turn is the
    help frame with the whole of `familiar/help.md` (one block, cached for the hour), then his line and the question.
    The frame says to answer from the help alone, plainly, what to tap, in 30 words or fewer, with keys named as the
    phone shows them, and NOTHING when the help does not answer it. The reply is read as a typed line's (w8) and
    shows as a `help` card; one of 40 words or more is shortened. Bounded by FAMILIAR_ANSWER_DEADLINE; a network or
    server error is tried once more while there is time. It never enters the room's conversation.
  - **No answer.** NOTHING, an unreadable reply, a failed call, a stop: a `notice`, `No answer to app question
    "<its first 8 words>": <why>. <what to do>` (`protocol.no_answer`, `help`): for NOTHING, "the help does not cover
    it. Say "feedback item" with it to ask the Captain."; else the w8 reasons and "Ask it again." With no live
    listener (`--listener off` or `fake`) the reason is "answers are off on this server". Its `done` and
    `unshown.jsonl` rows are as a typed line's (trigger and step `help`).
  - **A mark** is written to the session's `marks.jsonl` (below), then confirmed by a `mark` card: `Marked 3:42 PM`
  (when it was said), with `: <his words, at most 30>` when he said some. No model is asked. Off the record its row is
  written at once (its time is its line's) and only its card waits for `ai_in`; a restart while off writes it no second
  time.
  - **A feedback item** is written to the session's `feedback.jsonl` (below), then confirmed by a `feedback` card:
    `Noted for the Captain: <his words, at most 30>` (`(no words with it)` when none). No model is asked, so it works
    with any listener or none. Neither his words nor the answers go to the server's log.
  - **Off the record** nothing is asked, logged or sent: what his words to the app asked for waits, in order, and is
    done at `ai_in` (after the notices owed); a typed line held so survives a restart (from its `say` event). A
    session that stops while off logs its items unconfirmed and owes its app questions a notice; reopened after the
    grace, it does not do them again. An answer that
    comes while off is held, and a notice says so once he is back (w8); a call not yet made is asked at `ai_in`.
- *(w16)* **Wake words** (`familiar/wake.py`, read by W12 Help's desk; off with FAMILIAR_WAKE `off`). Every final
  transcript line (never a typed one: a typed line is already said to the agent, w8) is read for "hey" (or what
  Whisper writes for it: `hay`, `hi`, `hate`) followed by a name: GregorOvich, Phosphor or Familiar, matched by their
  consonants as Whisper spells them (`Grigorovich`, `Grigorevich`, `Gregorovic`, `Gagorovic`, `Gregor Ovich`; `Fosper`,
  `Fosfor`, `Phosphorus`, never `Fisher` or `Foster`; Familiar only as `familiar` itself, never `family` or `female`). It is a wake word only as
  an address: "hey" opens a clause (the line's start, or after `,` `;` `:` or a dash) with fillers alone before it
  (`okay`, `so`, `um`, ...); the name is followed by a stop, a comma, the line's end, or a word that opens what he asks
  (`what`, `how`, `can`, `tell`, `please`, ...: "Hey familiar should be for app ..." is talk about it; `is`, `are`,
  `was`, `am`, `may`, `should` only with a pronoun next: "Hey Phosphor are we late", never "Hey, Familiar is the app
  you built?"); no quotation
  mark stands right before it, and the clause before it does not end with `said`, `says`, `goes`, `like`, `asked` and
  their kind (reported speech). A line that names two different agents, or one agent twice in a sentence, is talk
  about the wake words ("I think hey Grigorevich, hey Fosper, and hey familiar."): none. A line with a W12 key (an app
  question, a feedback item, a mark, my day) is that key's, whatever wake word leads it ("Hey Familiar, feedback item:
  ..."). His words: what follows the name in the line, else what came before it in its sentence ("What should I ask
  her, hey Phosphor?"); said alone ("Hey Phosphor."), the line just before it when that ended in `?` and was said
  within 10 s, else the next line said within 20 s (`help.WAIT_S`), else nothing (no notice: a name said alone asks
  nothing). The line, and the line its words came from, are his, as W12's are: never the room's listener's, the
  afterglow's, the talks' or the ledger's, and no person card comes of it. Measured on every real session's
  transcript: `docs/research/w16-wake.md`.
  - **Hey Familiar** is his words to the app: an app question when his words ask (they end in `?` or open with a
    question word), else a feedback item, each as W12 does it. It never reaches a canon's voice.
  - **Hey GregorOvich, hey Phosphor**: a direct question, one listener request (trigger `direct`, `thinking` at once,
    beside any other request, never behind the room's), in a one-turn conversation of its own: the system prompt is
    the named agent's canon, verbatim (FAMILIAR_CANON_PRIVATE or FAMILIAR_CANON_PHOSPHOR, whatever the session's agent;
    the session's own when that one cannot be read, logged `direct_canon_off`); the user turn is the direct frame with
    where he is and who is in the room (as the listening frame says it) and the programme (cached for the hour), then
    the clock note, the room's last final lines before it (up to 20, the room's only), his line and his words. The
    programme and the clock note are `familiar.programme.for_turn`'s ("The programme", below: the whole programme,
    then the time, what is on now and next, how the next day opens and, in a personal session, his picks); with
    FAMILIAR_PROGRAMME off, neither. The deciding model at low effort (the quick card, step `quick`, bounded at 6 s) and the writer (the
    composer, step `write`, bounded by FAMILIAR_ANSWER_DEADLINE) are asked at once. The quick card shows the moment it
    is ready, and the writer's card takes its place (`replaces`); the writer first, one card (its own) and the quick
    answer is only logged, when it ends (`unshown` `replaced`): the writer's card never waits for the quick call.
    The reply is read as a typed line's (w8): `answer`, `question`, or
    `say` (a line to say aloud), *(w22 D1)* under 300 words, an over-long one shortened; one of 40 words or more is an
    `answer` card (D1: longer cards). A line to say is never a stand-in: it is offered as a
    proposal in the named agent's voice (its `agent`), the writer's, else the quick one's when the writer has none; in
    talk mode it shows as an `answer` card. With no composer the deciding model alone answers, at its own effort. A
    question said again (the same agent, within 20 s on the said clock, with the same content words, question words
    and prepositions included; or, after the name called alone, every one of the earlier's and few more, never
    `more` or `other`: `wake.restates`; "where is lunch?" then "when is lunch?" is a question of its own) takes the
    earlier one's place: the earlier answer shows nothing more (`held` `superseded`), and
    the new one's first card `replaces` its last card. A rating of a direct answer (its cards, proposals and notices,
    after a restart too) is recorded as ever and never carried to the room's listener. Nothing shows (NOTHING, an
    unreadable reply, a failed call, a stop): a `notice` `No answer to "<his first 8 words>": <why>. Ask it again.`
    (`protocol.no_answer(said=True)`), one at most for a question, none once a card of it showed. Off the record
    nothing is asked: a question held is asked at `ai_in`; a call given up on going off is asked again then; one
    held at a stop is owed a notice; an answer that comes while he is off is held (`off_record`) and its question owed
    that notice, at `ai_in`.
- *(w5)* **What the listener is doing.** Every request the listener starts is one `listener` `thinking` and, when it
  ends, one `done` with the same id, on the producer and every viewer: `card` or `proposal` when one reached the session
  (a proposal that closes at once is `held`, with its close reason), `held` when the listener's card spacing
  (`card_gap`) or the session (`off_record`, `talk_mode`, *(w20)* `spoken_never`, `stopped`, `invalid`; *(d1)* `safety`,
  Safety cards) kept it back, `error` when the request
  failed, `pass` otherwise (the composer's nothing included). A `done` follows the `card` or `proposal` it names. A
  request that ends while the session is off the record ends then, within a second: its card or proposal is held
  (`off_record`) and never shown, even after `ai_in`. *(w8)* `pass` is only NOTHING; any other reply that shows nothing
  is `dropped` (above).
- *(w5)* **Ratings and stop.** The listener's next request carries every rating in Atin's words (`wrong_time`
  "Interesting, wrong time", `decent` "Decent", `not_great` "Not that great", `miss` "A total miss", `too_technical`
  "Too technical", `too_basic` "Too entry level") and every `stop` ("Stopped while it was being said"), each with the
  kind (`person` for a person card, `say` for a proposal or its spoken line) and the first words of the text of what
  it answers, since the model never sees ids; of ratings of one id not yet carried, only the last is. Every rating and
  stop is a `react` event. *(w6)* Ratings come by side: liked, `like` "Liked it", `excellent` "Excellent",
  `right_time` "Perfect timing", `new_to_me` "New to me", `right_level` "The right level", `useful` "Useful" (and
  w5's `decent`); not, `dislike` "Didn't like it" and the w5 negatives. The listening frame lists each side's words.
  A like or a reason, like any rating, neither accepts, speaks nor closes a proposal (only `keep` accepts).
- *(w7)* **A react recorded once, and acknowledged.** A `react` with a `ref` is written to `events.jsonl`, then sent
  to every client as its `react` event with the `ref`: that event is how its sender knows it is recorded. The same
  `ref` again in that session, whatever else it carries (a client resends what was not acknowledged before its link
  dropped), records nothing and carries nothing to the listener: the event already recorded goes to that client alone.
  The refs are read back from `events.jsonl`, so this holds across a server restart. A `react` that could not be
  written (a full disk) is not recorded, leaves nothing in the file, and gets no answer by its `ref`: its sender sends
  it again. Without a `ref`, a `react` is as before.
- *(w14)* **The talk card.** In a personal session with FAMILIAR_TALK_EVERY on and `serve --listener live` (or `fake`:
  its writer names the card's number and the agent, no network), the server looks each second, on the talk clock,
  for the talk Atin is in. *(w14, Dec 3, triage 6)* Names are weighed: each final line of the session that names a
  talk's speaker (as the person card rule reads names, carded or not: an introduction, the chair's welcome, a mention;
  *(T5)* a first name alone that an attendee shares included),
  timed when it was heard (below), weighs 1 inside the talk's slot, and 0.5 in the 5 minutes before it began, there
  only when he was then in no talk or in one on the same stage (the chair's welcome counts; a talk on another stage
  saying who is next door counts nothing); each weight halves every 20 minutes. A talk on now leads when it is the only
  one named, or weighs at least twice any other. In this order:
  1. his pick in his day running now (`familiar.myday.current`), unless another talk leads it: one named while his pick
  is not, or one with at least 2 namings of its speaker (a mention of his pick's speaker does not hold him there): he
  went there instead;
  2. else the talk that leads;
  3. else, when no talk on now is named and the only one is in the main hall (its `stage` is `Main hall`), that
     one;
  4. else he may be anywhere (a hallway, either of two stages, the names even): unsure, logged `talk_unsure` once per
     slot, and nothing is written.

  A talk found stays found while it is on and its own speakers weigh anything, unless another talk, his pick included,
  is found with at least 2 namings of its speaker (a mention of the next stage never moves him; a real move does).

  The talks on now are my day's programme (`familiar.myday.on_at`, meals, breaks, check-in, socials and parallel
  blocks left out) when it is there, else the people file's `talks` (one talk per start and stage, its speakers
  together; each speaker's name is the people file's for their slug); a talk is keyed by its start and stage whichever
  source named it. My day is asked at most once a minute, and again when `my-day.json` changes. A talk's content is
  the seconds of speech (`audio_end` less `audio_start`, at most 60 a line) of the final lines heard in it since he
  arrived (*(w14, Dec 3, triage 1)* his arrival as in his record, below: never what was heard before he came in, such
  as the hallway he came from). *(w14, triage 2)* A line is timed when it was heard, on the talk clock: the session's
  start, plus the stored audio before its end, plus the time off the record before it and any stretch the phone
  recorded nothing (`capture_gap`), never after it arrived; audio the phone sends late after a dropout counts for the
  talk it was heard in, never the one on when it arrives. A line heard while that lag is watched (a backlog draining, or
  a gap not yet proved: at most 5 minutes of audio arriving, 10 since the watch began) waits, and is counted and filed
  once it is known. *(w15)* A no-AIs gap (W15 Rules, read again whenever the session's events change) is never heard: no
  line that meets it counts or is in a request. *(w12 seam)* Nor are his words to the app (W12 Help's app questions,
  feedback items and marks, and the lines a label claims, taken back out once counted): never a talk's content, a naming
  that finds a talk, or a record's line. A revived session's visit still open keeps his talk found as it was, from his
  arrival; a revive leaves out his words to the app (every line W12 Help took as his, by any path, has its id kept live
  in session.json `afterglow_left_out`, the list W14 Afterglow keeps too; lines plain in their words are also read
  again, for a session begun before the list held them), and never rewrites a finished record. A line whose
  audio times are not finite is taken by no talk (logged `talks_error` once). A card is due once its
  content is a whole interval more than when the talk's interval before was settled (its card shown, passed or held;
  zero at first), so a talk found late never gets two at once, one being written at a time: at most one card per
  interval of content, about 4 an hour at 15. The hard ceiling, whatever the interval or a fault: at most 8 asks in any
  hour of a session (logged `talk_ceiling`). None is asked for off the record or while the session stops. The off
  switch: FAMILIAR_TALK_EVERY `off` (or `0`), and a restart.

  A card due is one `listener` request (`thinking` and `done`, trigger `talk`) of two model calls made at once, by
  FAMILIAR_TALK_MODEL: GregorOvich's, whose system prompt is GregorOvich's canon (FAMILIAR_CANON_PRIVATE) verbatim, for
  `{"question", "line"}`, and Phosphor's, whose system prompt is Phosphor's canon (FAMILIAR_CANON_PHOSPHOR) verbatim,
  for `{"line"}`, whichever the session's agent (one canon per agent: each voice is written on its own). The user turn,
  the only one, says where he is, the talk (title, speakers, stage, times) and how it was found, and carries the
  entries (`listed_as`, `one_line`, `lately`) and dossiers (FAMILIAR_DOSSIERS, the first 16,000 characters each) of
  its first 4 speakers, the transcript heard in it since he arrived (each line `[+m:ss]` from its start, the newest
  60,000 characters), and this talk's earlier cards in the session, so it says something new. Either may
  answer NOTHING when what was heard is not this talk or too little to say something true. Each call is closed after
  90 s. Only the canon carries a cache breakpoint (an hour). A question is cut to under 30 words and a line under 25
  (whole sentences, else its first words and `…`), a line without its writer's name at either end. *(w15)* Under the
  Chatham House rule (a W15 span that meets the talk) the request names no one: no speakers, entries, dossiers or title
  (a title can name someone), and it says so; the card carries `chatham: true`, `talk.speakers` `[]` and `talk.title`
  `""`.

  With a question, the card shows: kind `talk`, `text` its parts one per line (`FOR THE Q&A: <question>`,
  `GregorOvich: <line>`, `Phosphor: <line>`, each line only when written), `question`, `lines` (`[{agent, text}]`, in
  that order) and `talk` (`{key, title, stage, starts_at, ends_at, speakers: [{slug, name}], n, minutes, source}`: `n`
  the talk's nth card shown in the session, never used twice; `source` one of `my_day`, `heard`, `whole_venue`). It
  is never spoken. With no question there is no card; a line
  written without one is a `no_question` row of `unshown.jsonl`. Every call's row is in `requests.jsonl` (`trigger` and
  `step` `talk`, `agent`, the `system_sha256` of the canon it was written on, `card_id` on the rows whose replies it
  shows), and every reply that did not show is in `unshown.jsonl` with its `agent` and `talk` (`{key, n, minutes}`);
  a held card is a row per voice (GregorOvich's question and line, Phosphor's line). Its `done`: `card`; `held`
  (`off_record` or `stopped`: he went off the record at any moment while the card was written, even when back on by
  its end, or the session stopped; it never shows, and the next card is due at the next interval); `pass` (GregorOvich
  said NOTHING: the next card is due at the next interval); `error` (a call failed or was late, or the card could not
  be kept: asked once more 60 s later, then passed); `dropped` (a reply that could not be read). A card being written
  is a request under way for a client that attaches. A stop waits up to 5 s for it, for its rows; past that its
  `done` is `held` `stopped`. A server restart reads back the session's talk cards (whose numbers are not used again)
  and its talk rows of `unshown.jsonl` (each interval asked for is not asked again), and its lines of the last 4
  hours.
- *(w19)* **The talk angle** (FAMILIAR_TALK_ANGLE `on`, the deploy's default; `familiar/angle.py`; Atin, Fri Dec 4
  morning, after an evening session: "too focused on just kind of boring historical facts. And I was looking for insight
  and additional adjacent ideas or disagreements"). In a talk, each producer that writes a card about it is told, in
  the newest, uncached part of its user turn, that he knows the field and a background fact is the least useful card,
  and to lean to four angles: an insight (the non-obvious point, implication or consequence of what the speaker
  said), an adjacent idea (another field or thinker, another talk or person at the event), a counterpoint (the
  strongest objection, or who would argue the other side) and a sharp question for the speaker; a fact only when the
  speaker has it wrong or it changes how he would see the talk. The room's listener (the deciding model, the composer
  and the gate's quick card, which read one conversation): a note ends each turn while the mode is `talk`, after the
  clock and his `cards`, and says silence stays the default. The angle ends with the talk: the conversation keeps its
  turns until it resets (its size, a rejection, a name taken back), so outside talk mode, while a talk-mode note
  stands in it, each turn's note ends instead with a line that the talk is over, he is back in conversation and the
  talk-mode notes no longer apply; a fresh conversation holds none, and the line stops. The gate's writer: one more
  line after the gate's note in talk mode (after the talk, the room's line above it says it is over). The deeper
  look: its ask in talk mode. The talk card: a paragraph after its ask, in either mode (it is always about a talk);
  under the Chatham House rule (where it is told to name no one) its adjacent idea leaves out another talk or person
  at this event. An adjacent idea and a counterpoint are comments whose text begins `Adjacent:` or
  `Counterpoint:` (a look's: facet `point`), so the angle is the first word under the card's `Comment` head; a
  question is a `question`; the talk card's lines name their voice and carry no label. No card kind, message or
  phone change; no canon's system prompt and no cached block changes (the listening frame, the look's frame, roster
  and programme, and every canon are the same text either way). Off, or outside talk mode (the talk card and the
  line after a talk aside), every request is as before. Measured on one evening session (a private review): with a card
  wanted at Haiku's 22 moments in the talks, 8 of its 18 readable cards were background facts under the old prompt
  and none under the new; as the server asks, the rate did not move.
- *(w14)* **The talks he attended** (Atin, Dec 2, 11:23 PM: "we should be storing these sessions as a data type, so
  whichever sessions I attend, we end up with the transcripts of ... handle me getting to a session late and arriving
  early elegantly. Maybe a confirmation whenever I leave"). With FAMILIAR_ATTENDED `on` or `quiet`, a personal session
  keeps a record of each talk he is in, found each second as the talk card finds it (whether or not talk cards are on),
  in `$FAMILIAR_HOME/personal/attended/<id>.json` (`<id>` the talk's date, start and stage on the conference's clock:
  `2026-12-06-1400-main-hall`), one file per talk across every session, written whole: `version` 1, `id`; `talk` as
  the programme names it (`key`, `schedule_id` my day's item id or null, `title`, `track` its first speaker's, `stage`,
  `starts_at`, `ends_at`, `kind`, `speakers` `[{slug, name, links}]` with the people file's names and links); `visits`
  `[{id, session, session_started_at, arrived_at, left_at, source, left, off}]` (`id` the session's id and the visit's
  number); `arrived_at`, `left_at` (null while he is there), `minutes`, `late_min`, `early_min`, `left_early_min` (each
  0 under 2 minutes); `finished` (the talk has ended and no visit is open: a page may be made from it; a reader may also
  derive it from `ends_at` and the visits); `lines` `[{start, end, who, text, session, id}]` (and `confidence` when a
  line has one), the final lines heard on the record in his visits, in the order heard, times on the talk clock with the
  conference's offset (`end` when it was heard, `start` less its speech), `who` `stage`, `room` or `unknown` (a line's
  own `who` when it has one); `gaps` `[{start, end, why}]`, every stretch of the talk of 5 s or more not heard:
  `not_there` (before he came, between visits, after he left), `not_recorded` (no session: before it began, after it
  stopped) or `left_out` (off the record: not shared at the speaker's word); `kept` (null, true for keep, false for not
  me), `kept_at`, `card_ids`, `updated_at`; `talk_cards` `[{id, at, n, minutes, question, lines}]`, the talk cards shown
  in it (The talk card, above), in order. *(w15)* With W15 Rules (`familiar.rules`): `no_ais` `[[start, end]]`, the
  speakers' no-AIs requests met in the talk (W15's session gaps), each a gap of its own, `why` `no_ais` (and `reason`
  `no_ais`; whatever else that stretch was), from his LEAVE to his return (*(w15)* everything before the leave is a
  normal recording, Atin, Dec 3, 8:22 and 9:16 AM). It holds no line that meets it and no talk card shown in it,
  read again at each `ai_out`; and `chatham` (the Captain, Dec 3, 1:36 AM; its meaning is W15 Rules' line):
  `false` on every record as W14 makes it, `true` once a Chatham House span meets the talk, and never `false` again.
  When W15 Rules fails (logged `rules_error`) what was known stands; a record's own `no_ais` keeps its stretches out
  without it. A Chatham House span whose times cannot be read covers the whole session.
  *(w14, Dec 3, triage 1: was "the first line heard since 5 minutes before the talk began")* He arrives no earlier than
  the evidence shows, nor before the session's start or his leaving it before: found by its speaker's name (or his pick,
  when named), at the start of the first line of the last run of namings that count (each within 5 minutes of the one
  before: a stray mention further back is not when he came in) (a chair's welcome in the 5 minutes before it began, his
  name right after a welcome phrase: "please welcome Felix Fenwick", "our next speaker, Felix Fenwick", "join me in
  welcoming", "give it up for", "welcome to the stage, Felix Fenwick", "a warm welcome to Felix Fenwick", never "welcome
  back": he was early; a bare mention then never makes him early, the Merge
  Captain, Dec 3); else with the first line heard after the
  talk began, the quiet minute before it counting as there,
  never before the talk began (never early by inference); and never before the end of a line heard before it. No visit
  begins before a line is heard, and no line heard before he arrived is in it: the hallway he came from is never in a
  record, a page or a talk card. A talk left for another ends where the other's evidence begins, never before the last
  naming of the talk he left. He leaves when it ends (`ended`), when another talk is found (`switched`), when which talk
  he is in is unsure for 2 minutes (`walked`, from when it became so), when nothing is heard for 10 minutes on the
  record (`quiet`, at his last line), or when the session stops (`stopped`). A line heard after he left it is a new
  visit; a revived session takes up its open visit and never opens one again on lines already counted. *(w16, talk
  signals)* His START on a talk's card (`mode` `talk` with `talk`, `FAMILIAR_TALK_SIGNAL`) is his own word and wins
  over all of that: a visit in that talk begins at his tap with no line needed (`source` `signal`, and `signalled_at`,
  the tap; one he was already found in keeps its arrival and gains `signalled_at`), a visit open in another talk ends
  there (`switched`), quiet does not end it, and it runs until the talk ends or his END (`mode` `casual`; `left`
  `signal`, at his tap), after which that talk is not found again by what is heard unless he starts it again. A
  revived session takes a START or an END still in force up from the record. *(Astra and the verifier on 5733b04e)*
  His tap is the time he made it (the `mode` message's `at`), however late it is delivered: a START that lands after
  its talk ended writes the visit from his tap to the talk's end (`left` `ended`), and an END that lands after its
  visit was closed at the talk's end moves that end back to his tap (`left` `signal`), this session's lines heard
  after it leaving the record. Off the record his START opens and marks nothing: the visit begins when he is back,
  never in a moment off the record. A talk the programme runs on keeps his visit open to its new end (the record's
  `talk.ends_at` follows). A stop closes his visit (`stopped`); the revived session opens the next one from there by
  his word, with the first START's `signalled_at`, unless the session was asked to end. *(w14, triage 2
  and 4)* A line is filed by when it was heard (The talk card, above): audio sent late after a dropout joins the visit
  it was heard in, and a line heard in a visit already closed (a talk's last words, transcribed after its end) joins
  that record once, by session and line id; a revived session's closed visits take what the transcript holds that they
  missed, and a finished record never becomes unfinished. Off the record is never leaving (its stretch is kept in the
  visit's `off` as it ends, and is the `left_out` gap), and neither is silence or doubt while the phone is not
  connected; `quiet` counts from the later of his last line and his last moment off the record; a session revived while
  off the record keeps the whole stretch from its `ai_out`. Each minute the records are looked over: one whose talk has
  ended with no visit open is marked finished, and a visit another session left open 30 minutes past its talk's end
  (that session never came back) is closed at that session's last line, `stopped`. A record that cannot be read, or is
  not in this shape (no visits, no talk times), is set aside (`<id>.json.unreadable-<time>`), never written over.

  When he leaves (not at a stop, never off the record) and FAMILIAR_ATTENDED is `on`, one card of kind `attended`,
  at most 6 an hour: `text` (`Left Mira's talk at 2:24 PM · there from 2:05 PM, 5 min late`; `... ended at 2:30 PM
  · ...`; `Left ... at about ...` when he went quiet) and `attended` (`{id, key, title, stage, starts_at, ends_at,
  speakers, arrived_at, left_at, left, late_min, early_min, left_early_min, minutes, lines}`, `lines` a count). It is
  never spoken and never in the listener's conversation. A `react` on it, `keep` or any reason on the like side
  (`like`, `excellent`, ..., `decent`), sets the record's `kept` true; `dismiss` or any reason on the don't-like side
  (`dislike`, ..., `miss`), false (not me): the phone sends the reason, not its side. *(w15)* With `chatham` true it
  names no one: `the Stage 1 talk` (or `the talk`), `speakers` `[]` and `title` `""`; `familiar attended` lists it by
  its stage alone. Its event is recorded as any `react`, and the listener is not told. `familiar attended [--day
  YYYY-MM-DD] [--all] [--json]` lists the records (not those he said were not his, without `--all`); `familiar attended
  <id>` prints one's transcript, `--json` the whole record.
- *(w2)* **A name heard, a person shown.** When a final transcript line holds an introduction naming someone in the
  people file, the server emits that person's `person` card, once per person per session, within a second of the
  line, with no model request. An introduction is one of `I'm <name>`, `I am <name>`, `my name is <name>`, `this is
  <name>`, `meet <name>`, case and punctuation ignored. `<name>` is a person's full name, or their first name when no
  one else in the file shares it. A first name alone counts only when the sentence ends after it, or a comma or one
  of exactly `speaking`, `here`, `by the way`, `and`, `from`, `at`, `with` follows it; any other word after it is
  taken as a surname not in the file ("my name is Mara Will from Boston" shows nothing). A wrong card is worse than
  a missed one. From a name that was said, never from a camera.
- *(w4, Atin Nov 24)* **A name mentioned, a person shown.** A final transcript line that names someone in the people
  file, in an introduction or not, brings that person's `person` card in every mode, within a second of the line,
  with no model request. The card's `heard` is `introduced` when the line introduces that person (the rule above),
  else `mentioned`. An `introduced` card shows at most once per person per session, whatever was mentioned before it;
  an introduction of someone already introduced this session counts as a mention of them. A `mentioned` card shows
  only when no card of that person was emitted in the session in the last 10 minutes, by the session's own clock
  (`emitted_at`: wall time in `serve`, the simulated clock in `listen`). A server restart keeps both, from
  `cards.jsonl`. *(d1)* In `serve` that window is 60 minutes, back to 10 once he rated the person's newest card (any
  `react` but `dismiss`) or typed a line about it (a `say` whose `about` is that card), read again from
  `events.jsonl` after a restart; `listen` keeps 10. *(d1)* In `serve` these hold too:
  - **Heard by the phone.** A name in a final Atlas line cards only when the phone's words for the same seconds
    (its `words` lines touching the line's span widened 3 s both sides, off the record's aside) hold one of that
    person's name words, case and accents ignored, a first name or a surname being enough, matched as the phone's lines
    are matched (a letter off, from five letters; their own start of four or more) or, both words of four letters or
    more, one letter off (`orin` for Orrin); a `sounds_like` word or the words as heard count too. When the phone's
    words do not yet reach the line's end, the name waits for them and is decided as each `words` line comes (logged
    `person_waits`): dropped once they pass it without the name (logged `person_unheard`), and carded as before when
    2 minutes go by with the phone's words never reaching it (logged `person_wait_over`; a timer settles it, a phone
    whose words stalled included). With no phone words for 3 minutes (an older app, the words off), or
    when the phone's lines for those seconds were let go (it keeps its newest 400; a line Atlas sends long after, as
    audio held back by a gap comes in), an Atlas line cards as before. The phone's own lines card as before.
  - **On stage.** No person is carded while on stage: a speaker of a talk the programme has on now (check-in, meals
    and breaks aside), or of the talk whose START is in force (logged `person_on_stage`).
  In an introduction, `<name>` may also be the first-and-last form below. Outside an introduction, a name is one of:
  - a person's full name, or its first and last words when it has more than two (`Petra Brandt` for `Petra J. Brandt`),
    when no one else in the file has the same; case and punctuation ignored. A one-word name (`Bastian`) is a full name.
  - a first name alone, only when all of these hold: no one else in the file shares it; it is written with a capital
    and is not the first word of its line or sentence; none of `a`, `an`, `the` stands just before it; the word after
    it is not written with a capital, other than `I` and its contractions (`Grace Hopper` is someone else); and it is
    not one of the ordinary capitalised words listed in `familiar/people.py` (at first `Christian` and `Dean`).
    *(w6)* It may be the first word of its line or sentence when it is that whole sentence (the line, or a `.` `!`
    `?` `…` `:`, comes right after it): `Wren.` said alone, as Whisper writes it with the names prompt on.

  Either form counts as a possessive (`Saoirse Brennan's`, `Saoirse's`). A wrong card is still worse than a missed one: a
  first name two people share, a first name in lower case or opening a sentence (`Will you come?`), and a surname
  alone show nothing. A person whose entry has `"speakable": false` is never carded from speech, introduced or
  mentioned, though their name still counts as taken when deciding whether a first name is shared. When an entry has
  `shown_as`, the card shows it (`person.name` and the card's text); matching always uses `name`. The people file
  for the conference holds speakers, organisers and likely attendees with `kind` `other`, and *(w12)* an attendee list
  the operator supplies, with `kind` `attendee`.

  *(w12)* **Attendees.** An entry whose `kind` is `attendee` (case aside; from an attendee list the operator supplies,
  a few hundred people at a conference) is matched by none of the rules above or below. It is carded only by its full
  name said exactly, every word (not its first and last words alone), case, punctuation and accents ignored, in an introduction
  (`introduced`) or not (`mentioned`), possessive included, and only where no one else's name that matches at that
  place (exactly, with a letter off or as a `sounds_like` entry) covers as many of its words or more, and no one
  else's name starts inside it and runs on past its end (`Morgan Rhys Talbot` is Rhys Talbot when Morgan Rhys is an
  attendee; an attendee's name equal to a speaker's never shadows the speaker). *(w12)* A shorter name of someone else
  gives way: said exactly, an attendee's full name that goes on from another entry's one-word name or full name
  (`Corwin Kole` and the speaker `corwin`, `Benedikt Shore` and `benedikt`) cards the attendee, and the shorter name alone
  still cards its own person (the conference data seat, Wed Dec 2, 9:01 PM: they are not the same people, and "Each should
  card only on its own exact name"). Never by a first name alone, in an
  introduction or not; never with a letter off; never by their own `sounds_like`. The name is read without asides in
  brackets or double quotes and without anything after a comma, `/` or `|` (`Halvard Ystad (Hal)`,
  `Juniper "June" Solberg`, `Rafferty Roux, @handle on X`); a name of one word so read (`Wendell`, `Tidewrack / Felix`)
  is never carded, nor is an attendee whose `slug` is someone else's (that person keeps their card, photo and recall).
  Two attendees with one name name no one, and it still takes its words. Attendees are in no one else's indexes: a
  name an attendee shares with someone else is not shared, and they join no tie. *(T5, the code audit of Dec 3)* But
  for person cards (the server's and `familiar listen`'s: `named_as(..., cards=True)`), a first name alone that any
  attendee also has (the first word of their name, read as above) names no one, in an introduction or not, and still
  takes its words: attendee Talia saying "I'm Talia" no longer shows speaker Talia Quinterra's card. A voice's name (w13) and
  the talk's namings (w14) read first names as before: "Hi, I'm Talia." still names the voice `Talia`, and "Please
  welcome Talia." in Talia Quinterra's slot still counts toward her talk (and shows no card). An attendee who is someone else
  in the file (their `slug`, or their whole name as read matching that person's name or its first and last words) is
  that person and takes nothing from them. Full names and one-word names (`corwin`) card as before; in a
  large people file, common first names shared by attendees stop carding alone. Said exactly, an attendee's name is a name like any other: it takes
  its words (a first name inside it is not read alone: `Morgan Rhys` no longer cards a Rhys) and ends its
  introduction (`I'm Theo Brandvold and this is Marlow` introduces both).
  The card is an ordinary `person` card of what the entry holds (most have no photo, openers or talks: `photo_url`
  null, and `GET /people/<slug>/photo` 404 as for anyone without one). Attendees are not on the listener's roster (w6,
  the room) and not in the Whisper names prompt.

  *(w14)* **Agents.** An entry whose `kind` is `agent` (case aside; the AI agents attending, slug `agent-<name>`, `name`
  as said aloud, `docs_name` as the conference's Docs spell it) is matched by none of the rules above. Many of their
  names are everyday words (`Trellis`, `Slate`, `Herald`, `bracken`, `Opus of Vellum`), and at this conference `AI`, `agent`
  and `bot` are said all the time, so an agent is named only by its full name said exactly, every word, case,
  punctuation and accents ignored (`Claude Code` and `claude code` alike, but see `capital` below), never right after `a`, `an`
  or `the` (`the herald`, `a bracken`), and only where the name itself is greeted or described *(the Merge Captain,
  Dec 3)*:
  - **greeted:** `Hi`, `Hey`, `Hello` or `Thanks` immediately before the name, with no comma between, and
    punctuation or the end of the line right after it (`Hey Claude Code, what are you working on?`, `Hi Trellis.`,
    `Thanks Ethos`). `Hey, Claude Code crashed again.`, `Thanks, Claude Code saved me a week.`, `Hey Claude Code
    users, gather round.` and `Hey Trellis's founder!` greet no agent, and a name followed by a comma is never an
    address on its own (`Trellis, can you hear me?`, `Which do you use: Claude Code, Codex or Cursor?`);
  - **described:** `agent`, `agents`, `AI`, `AIs`, `bot` or `bots` right before the name, the name then followed by
    punctuation, the end of the line, or a word that starts the next phrase (`at`, `in`, `on`, `from`, `with`, `for`,
    `to`, `by`, `about`, `and`, `or`, `but`): `the agent Bracken.`, `We met the agent Trellis at lunch.`, never `I wrote an
    AI Claude Code plugin.`. Or after the name, past at most a comma and then at most `is`, `was` or `'s`, an article
    (`a`, `an` or `the`) and then the words themselves (`AI agent`, `bot`), followed by punctuation or the end of the
    line: `Trellis is an AI agent.`, `This is Trellis, the bot.`, `meet Heron the bot`, `Lichen's a bot`. Without the
    article, or with more of the clause after the words, it is no description: `Trellis is AI.`, `Claude Code is
    AI-powered.`, `Claude Code is an agent framework.`, `The best part of Claude Code is the agent loop.`, `I gave
    Claude Code the agent spec and it built everything.`, `With Claude Code, the agent writes the code and you review
    it.`, `Ethos, the AI Act and copyright were the hot topics.`, `three Claude Code agents`.

  So the name, or its description's last word, closes its clause; nothing else names an agent. Those words anywhere
  else in the line, or in the line before, name no agent (`I used Claude Code to build the agent.`, `The herald was
  an AI.`, `I'm Everett, I work on AI safety.`), and nor does a name that opens a longer name or a title (`Hey Tarn
  Sato!`, `Are you going to the AI Slate Review?`). An agent entry may carry `"capital": true` or `false`: true,
  its name counts only where the transcript writes every word of it with a capital first letter (`Hey Herald, can you
  hear me?`, never `The AI herald was rude.` or `the agent bracken`); absent, it is true for a one-word name that is a
  common English word (a dictionary's lowercase entry: `Herald`, `Slate`, `Bracken`, `Lichen`, `Heron`, `Tarn`, `Silt`,
  `Trellis`, `Ethos`; accents and case aside, so `They built an AI trellis.` names no one) and false for every other name
  (`Claude Code`, `Everett`, `tamsu`). Never by a first word alone (`Hey Opus` is not Opus of Vellum; `Field`
  or `Claude` is not Field Claude), by `docs_name`, with a letter off or by a `sounds_like`. An introduction right
  before the name makes it `introduced`, else `mentioned`.

  A person with the same name always wins over the agent. A person in the file whose name (as written, or as said
  without an attendee's asides) is the agent's name, case and accents aside, means that agent is never named. A stranger
  met with the agent's whole name means no agent is read wherever that name is said, at the start of a sentence too,
  whether or not the stranger's card shows (`Everett, how's the startup going?` and `Everett is an AI agent.` with
  Everett met). Only a stranger's meeting blocks: an agent's own (filed under its slug, heard or by `met add`) never
  does, so `Hey Trellis, what are you building?` still cards Trellis after Trellis was met. Agents are matched apart, after
  everyone else: they take no one's words, are in no one else's indexes (nor among the names a stranger met may not
  have), and are not on the listener's roster or in the Whisper names prompt; and no word that someone else's name took
  is read as an agent's: a person's name said exactly or with a letter off, a `sounds_like` entry that counts, a first
  name alone (`Marcus Trellis is an AI researcher.` is Marcus Trellis only; `Hey Heron` is Heron Park when he is in the
  file), or a stranger met (`Devon Tarn`). Two agents with one name name no one. At most one card per agent per session
  (rebuilt from `cards.jsonl` after a restart, like every person card). The card says it is an AI agent attending:
  `text` is `<name>. An AI agent attending. <one_line>` (just `<name>. <one_line>` when `one_line` already says `AI
  agent`, any case), `one_line` and `listed_as` are `An AI agent attending.` and `AI agent attending` when the entry has
  none, and `person` carries `"kind": "agent"` (as a stranger met's carries `met`; a file person's card carries no
  `kind`). In the met ledger, an agent introducing itself (`I'm Trellis, an AI agent.`) is that agent, `file` true, its
  meeting kept without a second card, when its exact name is greeted or described in the meeting's quote or the window's
  new lines; otherwise the name is read as anyone's (`I'm Everett.` is a stranger, `met-everett`). `familiar listen` has
  no met ledger, so there only people in the file win over an agent.

  *(w5)* A name said with a letter off also counts, in an introduction or not, only where no name above matches at
  that place (`Marlow Brentice` for `Marlow Prentice`). It is a person's full name of two or more words, or its first and
  last words when it has more than two; never a one-word name or a first name alone. The words said are as many as
  the name's, with nothing between them but an initial's period; each is written with a capital, and the word after
  them is not, other than `I` and its contractions (`Marlow Brentice Foster` is someone else). Each word equals the
  name's word, case and accents ignored, or, when the name's word has 5 or more letters, is the same but for one
  letter changed into one speech-to-text confuses with it by sound: `m` and `n`, `b` and `p`, `d` and `t`, `f` and
  `v`, `s` and `z`, either way (the lead, Nov 30); no letter added, dropped or swapped. At least one word is equal. Exactly one person
  in the file may have a name that near: when two or more do, the words name no one, and no first name inside them
  counts. Unspeakable people count here too. The possessive counts (`Marlow Brentice's talk`). The card's `heard_as`
  is the words as heard, so the phone can show them and a wrong card is recognisable.

  *(w6)* **What the ear writes.** A person's entry may carry `sounds_like`, a list of strings: what speech-to-text
  writes for their name, measured and curated by hand for that person (`"sounds_like": ["Myra"]` for Mira,
  `["Bastien"]` for Bastian, `["Marlow Brentice"]` for Marlow Prentice). An entry heard counts like the person's name, in an
  introduction or not, only where no name above matches exactly or with a letter off at that place; the card's
  `heard_as` is the words as heard. Matching is case and accent insensitive, on whole words, with these guards:
  - each word is written with a capital where the entry writes it with one, and the word after the entry is not
    written with a capital, other than `I` and its contractions (`Myra Kent` is someone else);
  - a one-word entry also stands in for any one word of the person's name of two or more words (`Renn Orr` and
    `Hugo NASA` when `Renn` and `NASA` are entries);
  - outside an introduction, a one-word entry counts as a first name alone would: written with a capital and after
    none of `a`, `an`, `the`, and the first word of its line or sentence only when it is that whole sentence
    (`Bastien.`, `NASA`; never `NASA launched it` or `Myra, hi`). It also counts only when the word before it is not
    written with a capital, unless that word opens its sentence or is `I` (`Glen Renn` is something else), and,
    when it is heard all in capitals (an acronym: `NASA`), only as its whole sentence (never `It was like NASA.`; the
    name's stand-in `Hugo NASA` still counts). An entry of two or more words may open its sentence;
  - in an introduction, a one-word entry followed by any word that would take a first name on into a longer name
    (the w2 rule) is held back like that first name (`I'm Renn will from Boston` shows nothing);
  - an entry in two people's lists, or one that is another person's first name (other than the ordinary words of
    w4, `Dean` and `Christian`), is a tie (the lead, Nov 30, 10:24 PM: "show both cards rather than one guess";
    `Myra` may be Mira or Myra Haddix): each of the two is carded, `mentioned`, each with `heard_as`, under the
    guards above, and an introduction of it introduces neither (an introduction after it in the line still counts).
    *(d1)* In `serve` one heard name makes at most one card. When exactly one of the two was named or carded in the
    last 10 minutes or is on stage now, the name is theirs (and one on stage is not carded, below); else one `notice`
    names both, `Heard "<heard_as>": <name> or <name>.`, carrying `people` (`[{slug, name}]`) and `heard_as` (logged
    `person_tie`). That notice repeats under the w4 window as a person of its own (the same two again within the
    hour, none; either named in full still cards), and none goes out while either is on stage. `listen` cards each,
    as before.
    Three or more people name no one, and the entry still takes its words (no first name inside it counts).
    Unspeakable people count toward a tie but are never carded.

  The longest entry at a place wins. A `sounds_like` that is not a list is ignored, as is any item that is not a string
  or has fewer than two letters.

- *(w16)* **The phone's lines.** A `words` line on the record is decided at once, as a final Atlas line is: the desk
  reads it (his words to the app, a key said alone, *(w16)* a wake word; on the said clock of its `audio_end` plus the
  time off the record before it), the people file names in it (`sounds_like` included) card their people under the
  w4 rules, and, when the desk did not take it as his, the room's listener hears it (its text as the phone wrote it,
  with no speaker: the phone cannot tell voices). It reaches nothing of the record: no `transcript` message or row, no
  voices, talks, attended talks, ledger, energy or afterglow. Those take Atlas's line for the same audio when it
  comes, and Atlas's lines alone are archived and read after the session.
  - **The same words twice.** Each source's decided lines are kept (the newest 400 of each). A line of one source is
    seen, and decided no more, when the other source's decided lines that touch its span (each widened 0.4 s on both
    sides: the two recognizers cut the same speech a little apart) cover at least half of its span and hold at least
    half of its words (a word matches its equal, its own start of four letters or more, or, from five letters, a
    spelling a letter or so off: one edit in four letters). So on cellular, where the phone's lines come first,
    Atlas's line is seen; on Wi-Fi, where Atlas's may come first, the phone's is. Only lines that are the same
    speech carry it: they share at least half of the shorter line's span, and over 0.4 s unless the shorter is that
    short. A line beside it never does (his *"Mark that."* to 19.9 s and a room line from 19.6 s share 0.3 s). A
    seen Atlas line still goes out as `transcript`, still takes the record and still cards a person its words name (the w4 rule keeps a card
    from coming twice), but the desk and the room's listener do not read it again (what it told of voices, they do),
    unless it holds a key the lines it was matched with did not (*"The cards are too small, feedback item."* against
    the phone's *"the cards are too small feedback item"*; a wake word too, *"Hey Phosphor, what time is lunch?"*
    against the phone's *"what time is lunch"*): then the desk reads it without the lines matched with it (the
    phone's *"feed back item"* is never the line before Atlas's *"Feedback item."*), and when it takes it as his,
    they are his too and leave the room. The same either way round. A line that is the same speech as a line the
    desk took or a label claimed is his, and its key is not acted on again; a line his only that way makes no
    other line his. A line that is not seen is decided whole: a
    line the phone missed, or one it heard only in part (the words both carried then reach the listener twice). A
    seen line carries nothing to the decide path, so the phone's line that covers the rest of it is not seen
    against it.
  - **The said clock.** With two sources, a line can come a minute after lines said after it. The desk goes by when
    lines were said, whatever order they came in: a line said before a key said alone neither fills its wait nor
    ends it, nor does a key said before it (a wake word included), and a label takes the line said just before it.
  - **His words to the app.** A line the desk takes as his (by its own words or by a label after it) takes with it
    the other source's lines matched with it: an Atlas line matched with a phone line he spoke to the app is his,
    never the room's, as if the desk had read it; one a label claims later leaves the record as any claimed line
    does. A phone line a "My day." said alone gave back is heard by the room's listener then, and Atlas's lines
    matched with it go to the record.
  - **Off the record.** The phone hears nothing off the record, so a line that comes while the session is off was
    said after his own tap back on, which waits behind the audio still to send: it is held and decided at `ai_in`,
    in order. A pause a viewer made (`ai_out` from any client but the producer) is one the phone hears through until
    it learns of it: a line whose `said_at` (else when it came) falls in it, widened by 1 s each side, is dropped
    (`why` `off_record`), whenever it comes; the viewers' pauses are kept in session.json (`words_viewer_pauses`) for
    a restart. The server does not take the phone's word for its own pauses either: a line whose audio runs more
    than 0.1 s past a point where the session went off the record was heard across it, and is dropped (`why`
    `off_record`). *(w15)* Nor by the said clock: a line whose `said_at` (else when it is taken) falls in any pause
    of the session as the server took it, from an `ai_out` to the `ai_in` after it by their `at` in `events.jsonl`
    (to now while still off), is dropped (`why` `off_record`), whenever it comes, held at `ai_in` included. The server
    takes his tap back on behind the audio before it, so a line said after that tap but before the server's `ai_in`
    drops too, and Atlas's line decides on its words when their audio lands. Lines held at a stop (`why` `stopped`;
    *(w15)* `off_record` when said in the pause), or before a company session's consent, are dropped. *(w15)* A line
    dropped `off_record` reaches nothing: no desk, listener, people, ledger, talks or transcript, and its row in
    `words.jsonl` has no `text` (below). *(w15 follow, the Merge Captain's review of 1ac6b68)* A phone clock off by
    seconds, or no `said_at`, never lets a line through: a line's time is the earlier of its `said_at` and when it
    came (a held line's is when it came, never its release at `ai_in`, which replaces "else when it is taken"
    above), and a line that came in a viewer's pause, widened by 1 s each side, is dropped whatever its `said_at`.
    So a line with no `said_at` that came during his own pause drops too. Events that cannot be read drop the line.
  - A restarted server reads `words.jsonl` and the newest transcript lines back, so an Atlas line that lands after
    the restart is not decided again; the refs it took stay taken, and a line "My day." gave back stays the room's
    (`given_back`, as an Atlas line's).
  - *(w16)* A `more` reads the phone's lines too: on a card they made, those said before it (and Atlas's lines for
    them, which came after it) are its words before; with no card, the session's last lines end with the phone's
    lines no Atlas line carries yet.

## His day *(w14)*

- **The programme** is the conference's schedule (`FAMILIAR_SCHEDULE`), each session an item: `id` the ticket site's
  schedule number as a string (`"38"`), else `<date>T<HH:MM>/<stage>`; `starts_at` and `ends_at` on the conference's
  clock (Pacific, ISO 8601 with offset; `ends_at` null when unknown, and then the item counts as 30 minutes long);
  `title`, `stage`, `kind` (the file's, lower-cased: `talk`, `keynote`, `lightning`, `checkin`, `meal`, `plenary`,
  `social`, `break`), `slugs`, `names` (each slug's name in the people file, else the file's `hosts`), `url`. Rows of
  kind `parallel` (an umbrella over the stages) and `tba` are not items. `checkin`, `meal`, `plenary`, `social` and
  `break` are landmarks: the frame of a day. An item's `label` is its speakers' names joined with "and", else its title.
- **His day** is `$FAMILIAR_HOME/personal/my-day.json`, written only through `familiar/myday.py` (under
  `personal/my-day.lock`, atomically): `{"version": 1, "updated_at", "threshold": true|false, "picks": [...], "changes":
  [...]}`. Each pick is a whole item as above plus `date`, `start`, `end` (`HH:MM`), `label`, `picked` (true),
  `picked_at` and `via` (`cli`, `typed`, `spoken`), so a reader needs no programme. A pick of his own has `kind` `own`
  and an `id` `own-<n>`. `changes` keeps the last 200 changes, oldest first: `{at, via, words, session_id, added:
  [{id, label, starts_at}], removed: [...]}`. A new pick drops every pick it overlaps (he is in one place at a time),
  except from `familiar myday pick --keep` (two in one change that overlap: the later is kept). An own item's `id` is
  given under the lock. A missing or unreadable file is an empty day; it never fails a session, and a change first
  moves an unreadable one aside (`my-day.json.unreadable-<time>`) rather than write over it.
- **Readers** (other parts read his day only so): `myday.load()` (`.picks`, `.any`, `.on(day)`, `.current(at)`),
  `myday.current(at)` (his pick running at an aware time, or None; of picks kept overlapping, the latest to start:
  `myday.running(picks, at)`, the one rule every card uses for "now"), `myday.on_at(at)` (everything running then,
  programme and his own, each with `picked`), `myday.next_after(at)` (his next pick or landmark on that day),
  `myday.programme()`, `myday.morning_star(day)`. Timed decisions read the server's clock (`familiar/clock.py`,
  `FAMILIAR_CLOCK`); every time written is the real one.
- **The Threshold.** When a personal session is opened by a `start`, the server sends, right after its `started` event
  and `status`, one card of kind `day` when a Threshold is due; after a `resume` (or a repeated `start_id`), right
  after `resumed`, only when the morning's is due: the first Start or resume from 04:00 (`clock.MORNING`,
  `clock.day_of`, `clock.morning`, shared with W14 Night's Morning Star), so a session left open overnight still opens
  its morning with one, and a resume before 04:00 never does. A session on the record all night on one connection has
  no resume: its first final line heard on the record from 04:00 (he is up and talking) does the same, once. A Threshold is due when it is on
  (`FAMILIAR_THRESHOLD` and `my-day.json` `threshold`), no Threshold card was made for this part of this day
  (morning 4:00 to 12:00, afternoon until 17:00, evening until 4:00 the next day, on the conference's clock: a Start
  after midnight counts against the evening before, and its card opens `Early Sunday` (on the eve too), carries no
  Morning Star, and says the clock's day: its pick on now (one that began before midnight too) and that day's picks;
  `myday.part_of_day`, `myday.day_of`), and none was made in the
  last `FAMILIAR_THRESHOLD_GAP` seconds (read back from the personal sessions' `cards.jsonl`). It says the day and its
  part, where (`FAMILIAR_EVENT`), the pick on now with its end, then the picks and landmarks still to come that day
  (breaks left out) with their times and stages, as many as stay under 40 words; without a pick that day,
  "Nothing picked yet." when he has none at all, else "Nothing picked for today." ("for tomorrow" on the eve); and
  "Nothing more on the programme today." only when nothing of the programme or his picks is still on or to come that
  day, by its times, never by what fits the card (`Friday
  afternoon at the conference. Next: check-in 2:55 PM, opening session 4:25 PM, Teodor Kask 5:10 PM (Stage
  1), Calla Ruskin 6:10 PM (Stage 1), dinner 6:40 PM, ...`). On a day with no programme and no picks, the eve of a
  programme day says what tomorrow opens with (`day.eve` true; its `part` is the real one, so its ceilings hold);
  any other day has no Threshold. It is built from local files, with no model request. A company session never has
  one. `serve` refuses a `FAMILIAR_THRESHOLD_GAP` that is not a number of seconds.
- **The Morning Star** (seat W14 Night writes it): `$FAMILIAR_HOME/personal/morning-star/<YYYY-MM-DD>.json`, the day
  it is for: `{for, written_at, text, vectors: [{kind, text}], ...}`. The first Threshold of that day carries its
  `text` (else its vectors' texts joined), at most 45 words, after the schedule as "Morning star: ...", and in
  `day.morning_star`, unless it was shown already: by a Threshold whose `day.morning_star.written_at` is the
  record's, or by W14 Night's own `morning_star` card whose `morning_star.written_at` is (its fallback, 120 s after a
  Start that carried none).
- **A `day` card's `day`:** `{reason, at, date, part, items, picks, morning_star}` (a Threshold adds `eve`):
  `reason` `threshold`, `asked`
  ("my day?"), `changed`, `answer` or `unclear`; `at` the clock time it was made for; `items` what its text names, in
  order, and `picks` all his picks that day, each as in `my-day.json` (an item not picked has `picked` false);
  `morning_star` the object above or null.
- **"My day."** A fourth key of his words to the app (w12, `familiar/help.py`, read with the others by the same
  Desk): a final transcript line or a typed line that says "my day" as its own label, as "mark that" is read: the key
  opens its sentence or a clause, with nothing before it but fillers (`okay`, `so`, `hey Familiar`, ...), and a stop, a
  comma, a colon, a dash (not a hyphen: "my day-to-day" is the room's) or the line's end follows it (`My day: skip
  the 3 PM`, `My day, I'm going to the Rosalind talk instead`, `My day?`). Whisper's `Mayday` counts as the key; typed,
  `day:` at the start counts too. Inside a sentence ("my day was long", "how was my day?", "that was my day") it is
  the room's; after another key in its sentence it is that key's words. His words are everything after it in its
  line up to the next key, every sentence of them (`My day: skip Dagny Ferreol. Pick Rosalind.`; `the 2:10 p.m. Rosalind talk`;
  `Petra J. Brandt`), except that a next app question or feedback item that looks back for its words keeps the sentence
  (or, in its own sentence, the clause) just before it (`My day: skip Dagny. How do I end? App question.`); a mark never
  looks back (`My day: skip Dagny. Pick Rosalind. Mark that.`). With nothing after it in a line that asks (`My day?`, said or typed) he asks, at once. Said with no
  words and no question ("My day."), it waits, as an app question said alone does, for the next line said (Whisper
  often cuts "My day. Skip the 3 PM." in two), which is then his words; with none in time (w12's wait) it has none.
  Like every key, the line (and a line it waited for) is never the room's: no person card, ledger read or listener
  request comes of it, and a typed one's `say` event has `to` `app`; but a line a "My day." waited for that the read
  finds is not his (`none`, or a read that failed) shows the `asked` card instead and goes back to the room, late (its
  afterglow in its place by its audio, its people's cards, the ledger, the room's listener). In a company session nothing is read or changed, and a typed one
  is told so (`notice`; off the record, then End: a notice owed in `session.json`, reason `personal`; *(w13)* with no
  words too, quoted `my day`). *(w13)* Each card or notice made of a typed line carries its `ref` (`say`, above).
  - With no words (or only `what's next`, `show`, `today` and the like), a `day` card (`asked`) says what is left of
    today. Otherwise one model request reads them (the composer's model and effort, Opus on the deploy, else the
    listener's; the session agent's canon verbatim as the system prompt; in the user turn, the time, the programme
    from today on with his picks marked, and his words), a row of `requests.jsonl` with `trigger` and `step` `day`,
    added to the session's spend. Its reply is one JSON object: a change (`add` programme ids, `remove` ids of his
    picks, `own` items of his own `{title, date, start, end}`), an answer about his day, unclear, or, for a spoken line
    only, none (not his instruction: nothing shows). Only ids in the programme are picked and only his picks dropped;
    each new pick drops the picks it overlaps. A `day` card then says what changed (`Picked Rosalind 2:10 PM Sun. Dropped
    Dagny Ferreol 11:40 AM Sun.`), what of the reply it could not do (`Not done: 999 is not on the programme; Dagny Ferreol
    11:40 AM Sun is not in your day.`) and what is left of today (`changed`; no "Nothing picked" after a change), or
    the answer (`answer`), or why nothing changed
    (`unclear`: `Your day is unchanged: <why>. Say it again, as in "My day: Rosalind instead of Dagny Ferreol."`; a pick
    he already has is an `answer`: `Already in your day: ...`). A reply whose `add`, `remove` or `own` is not a list
    changes nothing. The model's own words on a card are at most 30. Reads go one at a time across the server, in the
    order said or typed.
  - Off the record nothing is read or shown: what he said or typed waits, with the Desk's other actions, until he is
    back (a restart included); so does a read queued behind another when he goes off (the state is checked right
    before each request), and a card from a read that ends while he is off. At a stop nothing new is read: a read
    queued is refused, and a typed line with words is told so (on the record an `unclear` card, `the session ended
    before it was read`; off the record a notice owed in `session.json`, as an app question is); *(w13)* a typed one
    with none (he asked what his day is) is shown it on the record (`asked`; no read is needed), and owed the notice
    (`my day`, reason `stopped`) off it. The read under way
    ends first (its card before `stopped`, its request in its spend), for at most `LiveReader.WITHIN` + 5 s; one still
    out then is dropped: when its reply comes nothing is changed, shown or counted, and a typed one is told it was
    not read. `serve --listener
    fake` reads a fixed grammar with no model (`pick X`, `X instead`, `skip X`, `drop X`; a question is answered
    `fake answer`); `--listener off` reads nothing: a typed line is told that nothing could read it, a said one shows
    nothing, as when a read fails. *(w13)* A typed line whose read fails before any reply (the programme cannot be
    read, ...) is a `notice`, reason `error`.
  - Its ceiling is his own words: nothing about his day is shown unless he said or typed the key, or a Threshold is
    due. The digest leaves `day` cards out.
- *(w14)* **People met and promises made** (`familiar/ledger.py`). With FAMILIAR_MET or FAMILIAR_PROMISES on, a final
  line that sounds like an introduction (`I'm`, `I am`, `my name is`, `my name's`, `call me`, `this is`, `meet`, then
  a word written with a capital, in any script: `Élodie`) or a promise or an ask (`I'll send you`, `email me`, `send me`, `you should meet`,
  `let's stay in touch`, ...; `ledger.PROMISE_CUE`) opens a window, and so does a line that completes such a cue with
  the line before (`I'm` | `Wren Ito.`; a cue the line before held on its own is not read twice). It is read 6 s
  after its last such line (at most 20 s after its first), at most 40 lines from the line before its first cue (a
  burst beyond them is read next, at once): one request (`trigger` and `step` `ledger`), the session agent's canon verbatim as the system
  prompt and, in the user turn, what to find and the lines from the one before the first cue on, with up to 90 s
  before them marked `(earlier)` (at most 40 lines), and the names of people met so far. The reply is one JSON object
  `{"met": [{name, does, quote}], "promises": [{person, owner, what, quote}]}` (`owner` `atin`: he owes it or was
  asked; `them`: they owe him). **Only what a source says:** an item whose `quote` is not in the window's words, in
  order (case and punctuation aside), or is said only on `(earlier)` lines, is left out; so is a meeting whose quote
  does not hold the name, a name not said in the window, one of FAMILIAR_SELF, a word that is not a name (`Friday`,
  `Sorry`), one of more than 4 words, or one with a word not written with a capital (a particle inside it aside:
  `Mara van Dijk`, `José de la Cruz`, as `people.PARTICLES`); two promises are one when their owner, person and
  `what` are (one sentence may hold two: `I'll send you my deck if you send me your paper`); a promise's person the window never names is blank (never a guess from the
  people met); a `does` or a promise's `what` whose content words are mostly not in the window is replaced by their
  own words (the quote; for a meeting, what it says after the name). Off the record no window is read, and a read
  waiting to retry gives up: a window that falls due while off is read once he is back; a reply that lands while off
  keeps its rows and holds its card (`off_record`). At the stop, every open window is read before `stopped`, a
  burst's in turn (the last words' promises are kept); one still open when he stops off the record is not read, and its `ledger.jsonl` row
  says `off_record`. A failed read, or a reply the code cannot use, costs its items (`reason` `error`), never the
  session. A revived session numbers its promises on from the highest on disk and keeps the ceiling's count.
  - **A meeting** is a stranger (no file person's introduction matches the name: a `met-<name>` slug) or a file person
    (that person's slug, when the name heard is their whole name, as the file matches it: exact, a letter off, or any
    `sounds_like` of theirs, however many words; a first name alone is always a stranger's, `met-<first>`, whoever in the file shares it; `thin`
    when the file gives them no `one_line`, `lately`, `look_for` or `site_profile`). It
    is a `met.jsonl` row; a card goes out only for someone not met before in any session, once per session, and never
    for a file person with more than a name (their person card already shows) or one with `"speakable": false`, whose
    row is `held` `known`.
  - **A promise** is a `promises.jsonl` row, numbered in its session (`key` `<session_id>/<n>`), with the slug of a
    person met by that name, else null.
  - **The card** (the ceiling): at most one per window, kind `remember`, under 40 words, its time the window's first
    cue line's: `Met Wren Ito, 3:42 PM:
    builds memory tools for agents.` and `Promise: send Wren the paper on agent memory.` (`Promise, 3:44 PM: ...` alone;
    the person in brackets when `what` does not name them), with `met` (`[{slug, name}]`) and `promises` (keys); at
    least 15 s after the last (`gap`) and at most 12 in an hour (`hour`). The gap and the record delay a card, they do
    not drop it: what `gap` held shows in one card once the gap has passed (with the next window's card when that
    comes first), what `off_record` held once he is back (after the gap, if one is running), and at the stop what
    the gap still holds shows before `stopped`; past `hour` it is dropped. A held item's row says why (`held`), and
    the card that shows it later is a `ledger.jsonl` row `{at, released: <card id>, met: [slugs], promises: [keys]}`,
    so `familiar promises` and `familiar met` read those rows as shown. A shown card's own rows carry its `card_id`.
    Its people count as carded `introduced` (w4 recall).
  - **The weekend's people.** Every `met.jsonl` row of the realm's sessions, read when the first session of the
    realm opens in this `serve`, folds into one entry per slug that grows with each new `does`; the sessions open at
    once share those entries, so someone met in one is known in the others at once (an End then a Start while the
    first is still read). A stranger met is carded like anyone in the people file
    afterwards: a `person` card (`person.kind` `met`, sent on the card, `one_line` `Met Fri 3:42 PM: <does>.`, `lately` what they said
    since, `listed_as` `Met at the event`, no photo, talks or links; `photo_url` null), `introduced` after an
    introduction's words, else `mentioned`, under the w4 recall. Their name is read so: every word written with a
    capital (a particle inside it aside) and the word after it not (`I` aside); a one-word name of 3 or more letters only as a first name alone is
    (w4: not opening its sentence unless it is the whole sentence, after no `a`, `an`, `the`); in the possessive, a
    mention (`this is Wren's laptop`); never a name that is the name, first name or `sounds_like` entry of anyone in
    the people file (the file wins). A file person met with nothing but a name (`thin`) has their own card's
    `one_line` and `lately` from what they said. Nothing is written to the people file.
  - **The listening frame** (w6) gains one line while the ledger is on: the server writes its own card for a meeting
    or a promise, so the listener never writes one that only records either.
  - Company sessions keep their own: the realm's sessions, never the other's.
  - *(w14)* **Met by hand.** `familiar met add "<name>" [--note "..."] [--by <agent>] [--at <time>] [--realm R]
    [--stranger]` records someone Atin met in `$FAMILIAR_HOME/<realm>/met/<YYYY-MM-DD>.jsonl` (realm default
    `personal`), outside every session folder, so nothing that lists sessions (the archive included) sees it. Any
    agent runs it on Atlas's deployed app with `scripts/met-add "<name>" ...` (from any checkout: one `ssh atlas`, the
    arguments quoted with `printf %q`, as `scripts/promise-drafts` does). The people file is FAMILIAR_PEOPLE; unset,
    the deploy's (the `FAMILIAR_PEOPLE` of `deploy.json`'s `env`, beside the deployed app); else serve.sh's default,
    `~/familiar-fixtures/people/people.json`, when it is there. None found: nothing is written and it exits 2, unless
    `--stranger` says the person is not in it; `--stranger` with a name the file has exits 2 too. The name is looked
    up as typed, with no speech rules: an entry whose `slug` it is exactly is that entry; else every entry whose whole
    `name` it is (case, accents and punctuation aside; an attendee's also without asides), attendees and agents
    included. One entry: that person (`file` true, `name` the file's). None: a stranger, `met-<name>` (`file` false).
    Two or more: nothing is written, exit 2, and the message lists their slugs (give the slug). The
    row is a session `met.jsonl` row (`at` the real time of the write; `when` and `day` from `--at`, default the
    FAMILIAR_CLOCK time; `name`, `slug`, `file`, `does` (the note), `quote` empty, `card_id`, `held` and `session_id`
    null, `line_ids` empty) with `source` `manual`, `by` (default `manual`) and `note`. `--at` is `3:42 PM`, `3 PM` or
    `15:42` on the clock's day, or ISO 8601 (local time without an offset); anything else exits 2. One manual row per
    person per day: a second add of the same slug that day rewrites that row in place (the file written whole to a
    temporary file, then put in its place; a lock keeps two adds at once from both adding), with `at` new and the
    note (and `does`), `by` and `when` new only where given; a session's row of that person that day is left as it
    is. It prints one JSON line `{"ok": true, "action": "added"|"updated", "slug", "file", "name", "day", "path"}`.
    `familiar met` lists manual rows with the sessions' (by `when`; `--json` with `source`, `by` and `note`; as text,
    `(added by <by>)`). With the ledger on, a server reads the manual rows each time a session opens (the sessions'
    rows only when the realm's first session opens in that `serve`): a person added is known from the next session
    on, carded as a stranger met (`Met Fri 3:42 PM: <note>.`) or, for a file person with nothing but a name, with
    the note as their `one_line`; a rewritten row's note replaces the one it had that day. A person's notes, by hand
    and heard, are kept in the order of their `when`, so the first meeting stays first after a restart and a
    backdated add comes first. A note written by hand is Atin's or an agent's, never the person's own words: it never
    goes into a promise's draft email (`familiar promises --drafts` reads only meetings heard).

## The conference's rules *(w15)*

The organisers' rules for agents at the conference (Dec 2), and how Familiar keeps them. The phrases are
one list, `familiar/no_ais.json` (normalizing rules, patterns, and the examples a test reads), used by the server and
bundled into the phone app as a byte copy, `ios/Familiar/no_ais.json` (a unit test holds them equal). Strict in
favour of asking: a false card costs a tap, a missed one breaks the rule. *(Atin, Dec 3, 9:16 AM: "those sorts of
state change actions require user interface on a card")* Familiar never leaves on its own: a request, or a marked
talk, raises a card on the phone with LEAVE and STAY, and only his LEAVE takes it off the record. Until he answers it
keeps hearing the room. What was said before his leave is kept as any recording (8:22 AM): nothing is sealed or
struck.

- **Heard in the room.** On the server every final transcript line (never a partial), while on the record, is read
  with the last 12 words of the line before it; a request raises the card (event `no_ais_ask`, `by` `server`,
  `heard`, `requested_at`, `talk`), once per request. A line said before the last `no_ais` leave, or *(review R7)*
  before his last STAY on the phone's own card (its audio ends at or before that event's `samples`: a backlog, the
  server's own copy of a request he already answered) is never read for one. What counts as a request (the Captain, Dec 3, 3:23 AM): an AI word (AI, AIs, agents, bots, recording) and
  a request or refusal of presence in the same clause ("no AIs in this session", "AI agents, please leave", "please
  turn off your recordings", "we're not recording this"); a statement about AI in general never is ("A world without
  AIs is hard to imagine."). The phone reads its own words the same way and raises the same card itself, with no
  connection needed (below); a speech request heard by both within a minute is one card.
- **His answer.** LEAVE: the phone's `ai_out` with `reason` `no_ais`, `by` what raised the card, `heard` and `at`
  (when the request was made); the event adds `requested_at` and the `talk` (for an answer to the schedule's card, the
  marked talk). STAY: `no_ais_stay`, logged with the same fields and `samples`, and the record's state does not
  change. *(review R7)* A STAY on the phone's own card (`by` `phone`) also puts that request behind the server: no line
  stored before it is read for one, and a request the transcript emits within 60 seconds of the one he answered (its
  `requested_at`) is that request (the phone's own window, decision 3); both are read back from the events after a
  restart. *(R7 offline)* The phone's STAY carries `samples`, what it had recorded at his tap, because it goes at once,
  ahead of the backlog it has not yet sent: "before it" is then the larger of that and the audio stored, and the event's
  `samples` says which. A figure that cannot be the phone's recording (not a whole number, below zero, or more than
  the session can have recorded: the wall time since the phone's own Start and 30 seconds, at its rate; the Merge
  Captain, Dec 3, 12:51 PM; *(the verification of 09eea77a, item 4)* never less the time off the record, which the
  server sees longer than the phone when his BACK, tapped offline, arrives late) is left out. Without one (a phone from before this) the mark is the audio stored,
  and a request in a backlog that reaches the transcript more than a minute after his STAY is asked again. A card he
  leaves unanswered changes nothing.
- **A request made off the record keeps no words** *(the Captain's fix 2, Dec 3; the Merge Captain's verification of
  39c3a573, point 6)*. A phone away while a viewer paused the session keeps recording, and its own watch may raise a
  card from words said inside that pause; the audio leaves its file when it learns of the pause, but his answer would
  still carry the request phrase. So an answer (LEAVE's `ai_out`, STAY's `no_ais_stay`) whose request time (`at`, else
  now) lies inside an off-the-record span the server knows, any `ai_out` to its `ai_in` in the events (one still open
  included) or a viewer's pause, widened by 1 s before it and 10 s after it (a request's `at` is when its words were
  final, after they were said), keeps no `heard`: not stored, logged, echoed or put in an event. So does one whose
  `at` was sent but cannot be used (unreadable, with no offset, or over a minute ahead; the verification of
  09eea77a, item 2): it is never checked against now. The answer is honoured all the same, with its `by`,
  `requested_at` and `talk`. The phone strips it too when it already knows the
  span when the answer goes (The ask card, below).
- **Held until answered** *(review R6)*. Every ask the server raises is held for the phone until his STAY, any
  `ai_out`, or its time is up (the talk's `until`; with no talk, 30 minutes after the request), and sent again, the
  same event with the same `id`, to a producer that resumes (after the held cards, before `status`), once per attach:
  one raised into a dead link or while the phone was away still reaches him, and a phone that already shows that `id`
  is being sent it again, not asked anew. A revived session holds them again from its events.
- **What is kept.** Everything before his LEAVE, the line that asked and the lines after it included, is a normal
  recording: stored, shown, heard by the listener (a line it had not yet been given is given once he is back), in the
  digest and the archive. Off the record nothing is taken, as for any pause.
- **By the schedule.** A talk whose description in the people file reads as a request for no AIs raises the card
  (`no_ais_ask`, `by` `schedule`, its `talk`) when a session is on the record while it runs, once per talk (also
  across a restart: the asked talks are read back from the events). A talk that began while he was off the record by
  his own tap raises it when he comes back (his `ai_in` looks at once). *(review R6)* It is raised only with a phone
  attached (a phone that resumes looks at once), and not again while its card is held. The talk counts as asked once
  a phone took its card; a card his own pause ends unanswered no longer counts, so it is raised again when he is back
  in the talk (also across a restart). The schedule never takes him off the record.
- **Which talk.** The talk a request is about (the card's and the `ai_out` event's `talk`) is his pick in his day,
  else the people file's; one that starts within 5 minutes after the request comes first (back to back, the host asks
  for the session about to begin: his pick starting then, else the people file's first to start then), but only when
  no talk is under way or the coming one is on the stage of the talk under way: a talk starting elsewhere, or with no
  stage given, never takes a request said in the middle of this one. Else the talk under way.
- **Coming back** is Atin's tap only (`ai_in`), never automatic: a restart, a revive and the reopening after
  "producer never returned" keep the session out with its reason (from `events.jsonl`; `status.ai_out_reason`).
  *(the Captain's fix 5)* Nor a viewer's: while the session is out for `no_ais`, an `ai_in` from any client but the
  session's producer (the web panel, a lens) is ignored, with no event and no change. A viewer's `ai_in` still ends a
  plain pause. *(the verification of 09eea77a, item 3)* His LEAVE that lands during a viewer's plain pause (the two
  crossing, both for the same request) takes the session out for `no_ais` there: an `ai_out` event of its own with
  the reason and his LEAVE's fields, so the viewer's `ai_in` is ignored, a revive keeps the reason, and the gap runs
  from his LEAVE (`rules.gaps`). The same holds for a LEAVE he tapped offline on the phone's own card while a viewer
  paused the session: kept on the phone, it is sent after its `resume` (also into a session reopened after the grace
  period) and takes the reason there (the Pixel seat, Dec 3 evening). A second copy, or a plain `ai_out`, never drops
  it.
- **The gap is the record.** A `no_ais` gap runs from his LEAVE (the `ai_out` event; never from the request's
  `requested_at`, since the time before his tap is a normal recording) to the next `ai_in` (else to the last `stopped`
  after it; open while it lasts):
  `familiar.rules.gaps(events)` / `session_gaps(<session folder>)` (`Gap`: `start`, `left_at`, `end`, `by`, `heard`,
  `talk`, `back`). The digest says each as one line with its reason and local times ("left: a speaker asked for no
  AIs during <talk>, at 10:42; back on the record at 11:31") and never asks Atin to recount it. W14 Talks keeps
  nothing heard inside one (`talks.session_rules`).
- **Chatham House** *(the Captain, Dec 3, 11:27 AM: W15 in two heads)*. This head marks none: no `chatham` event,
  and `familiar.rules.chatham_spans(events, stopped_at)` (the call main's W13 and W14 readers make through
  `talks.session_rules`) returns no span. The attended-talk record's `chatham` stays as W14 makes it. W15's Chatham
  House card (head B) writes this line again.

## The programme *(w16)*

The conference's programme is one model, `familiar/programme.py`, and every part that can be asked about the
conference reads it there: the listener's requests, the composer, a typed line, `say`, `more`, his day (`familiar
myday` and the `day` request), the phone's Schedule. It is the schedule file (`FAMILIAR_SCHEDULE`) joined to the
people file (`FAMILIAR_PEOPLE`), or, with no schedule file, every talk in the people file.

- **The model.** `programme.current()` returns a `Programme`: `sessions` in order of start (then stage), each with
  `id` (the ticket site's schedule number, else `<date>T<start>/<stage>`), `starts_at` and `ends_at` on the
  conference's clock (Pacific; no end means 30 minutes), `stage`, `kind` (`talk`, `keynote`, `lightning`, `checkin`,
  `meal`, `plenary`, `social`, `break`; `parallel` is a row over several stages and `tba` a slot the site holds with
  nobody in it: neither is an item to go to), `title`, `speakers` (each `{name, slug}`: the session's `slugs` as the
  people file names them, then any name the site prints on it (`people`, `hosts`) that is none of those, linked to
  the people file's one entry of exactly that name, else `slug` null), `description`, `url`, `tags`, `going`. `label`
  is who (`corwin and Oriane Valcourt`), else the title; `topic` is the title when it says more than who (`Reading
  Lichens as Climate Records` for `Noor Weld on Reading Lichens as Climate Records`), else empty. `who` holds
  each speaker the people file knows: `{slug, name, line, sounds_like, status, url, photo, sessions}`.
- **Four switches** (the Captain, Dec 3: each new behaviour can be turned off in the room by one deploy, with no
  install): `FAMILIAR_PROGRAMME` for the two texts in model requests, `FAMILIAR_SCHEDULE_PHONE` for `GET /schedule`
  and `status.schedule`, `FAMILIAR_SCHEDULE_GZIP` for that route's gzip, `FAMILIAR_MYDAY_PHONE` for `GET` and
  `POST /myday`. All four are on in the deploy and off when unset. `familiar programme` and his day read the files
  either way.
- **A changed file is read with no restart.** `current()` reads both files again when either's time of change or
  size differs, or when a photo arrives in `photos/` beside the people file (a speaker's page in the phone's copy
  gains it); the server also looks every 20 s. A file read again that is broken (caught half-written, emptied,
  the wrong shape) or gone for a moment costs only itself: what that file gave when it last read whole stands,
  joined to the other file as it is now, until it reads whole again (a schedule taken away on purpose goes with a
  restart). So a broken schedule never holds a people file pushed meanwhile (its speakers' pages and names reach
  the phone's copy and the texts), nor a broken people file a pushed schedule. With both broken, or a programme
  that does not render, the programme read before stands whole. With nothing read before, a schedule that
  cannot be read leaves the people file's talks, else an empty programme (`problems` says why). Half an emoji in a
  file (JSON's lone `\ud83d`) costs that character, read as `?`. No file of any shape fails a request: a programme that fails is logged
  (`programme_error`) and the request is asked without it.
- **In a model request**, two texts, both in the user turn, never a canon's system prompt:
  - `programme.block(scope="all")`: `[familiar: the programme]`, how to read it, then each day (`Friday December
    4`) and one line a session, `weekday date, time · stage · kind · who: title` (`Sun Dec 6, 3:00–3:30 PM · ...`: every
    time a model reads, here and in the clock note and the `day` request, carries its weekday and date, so it never
    guesses the day; Dec 5), with `    About: <description>` under it (at most
    130 words; a line at most 40). The whole text is at most about 6,000 words (the real one is under 2,000):
    past that descriptions are cut shorter, then left out, then the list ends with how many sessions it leaves out. A `parallel` row is a line only when it has a description; a `tba` row reads `to be announced`. It holds no clock word, and not when
    the site was read (the clock note says that), so it is the same text until a session changes, a new crawl that
    finds nothing changed included: it goes early, where the cache keeps it. `scope` `near` (with `at`) is only
    that day and the conference day after it. Empty with no programme.
  - `programme.now_note(at, picks=True)`: `[familiar: the clock] It is Friday December 4, 5:12 PM Pacific.` then what
    follows from the time: the day of the conference, what is on now (each with its stage and `until`), what is next
    (every session at the next start), today's first speaker while still ahead, how the next conference day opens
    (its first session, first speaker and first round of talks; `Tomorrow,` when it is), or that the conference has
    not started or has ended; with `picks`, his picks still to come today and on that next day (each as the programme has it now: a session
    the site moved has its new time and stage; an item of his own, and a pick the programme no longer lists, as
    his day saved it, the latter said so), then his picks of today that have started (`His picks earlier today: ...`;
    one that is running is under `On now` and not said twice), an item of his own that is running under `On now`
    (`Coffee with Ada (his own, Lobby, until Fri Dec 4, 4:30 PM)`), and `his pick` beside
    any named; last, when the site was read (`The programme is as its site listed it on Wednesday December 2,
    10:55 PM.`). It goes last, just before what he asked. Empty with no programme.
  - `programme.for_turn(at, personal=True)`: both, for a request of one turn (a direct question, `more`): the block
    for a cached block of its own, and the clock note. No other module renders the programme for a model, but his
    day's `day` request, which lists it with the ids he picks by (`myday.programme_block`, from this model).
- **The listener's conversation** carries the block in the first user turn's frame (after the roster), so the
  deciding model and the composer both read it and the cache keeps it. Every later turn ends with the time
  (`[familiar: the clock] It is ...`), and with what follows from it only when that differs from what the
  conversation last carried (a session started or ended, a pick changed). When a file changes the block's text mid-conversation,
  the next turn carries the new block once (`[familiar: the programme was read again; this one replaces any earlier
  one]`); a change that leaves the text as it was (a speaker's page, a photo) re-sends nothing.
  The clock is `FAMILIAR_CLOCK` when set. With no programme, or with FAMILIAR_PROGRAMME off, no request changes.
  `more` carries both texts too, the block as a cached block of its own ahead of the card.
- **`GET /schedule`** returns the programme as the phone keeps it, on the tailnet only like the photo:
  `{version, event, zone, read, source, days, speakers}`. `version` is 16 hex characters naming the content (it
  changes when anything in `days` or `speakers` does, and only then); the response's `ETag` is `"<version>"`, and a
  request with `If-None-Match` of it answers 304 with no body. `event` is FAMILIAR_EVENT, `zone`
  `America/Los_Angeles`, `read` when the schedule was read from the site as the file writes it, `source` where from.
  `days` is `[{date, name, sessions}]` in order (`name`: `Friday December 4`); each session `{id, date, start, end,
  starts_at, ends_at, stage, kind, title, label, topic, speakers, description, url, tags, going}` (`start` and `end`
  24-hour `HH:MM`; `starts_at` and `ends_at` ISO 8601 with the conference's offset; `end`, `ends_at`, `url` and
  `going` may be null; `speakers` `[{name, slug}]`, `slug` null for someone not in the people file), `tba` rows
  included and `parallel` rows not. `speakers` is `[{slug, name, line, sounds_like, status, url, photo, sessions, person,
  photo_url}]` by name: `line` one line on who they are, `status` null unless the people file says `not coming` or
  `unconfirmed`, `url` their profile on the conference site or null, `photo` whether `GET /people/<slug>/photo` has
  one, `sessions` their session ids in order of start, and `person` and `photo_url` exactly as a `person` card
  carries them (the `card` row above), so the phone opens that person's page from the programme alone, with no
  network. 404 when the server has no programme or FAMILIAR_SCHEDULE_PHONE is off. With FAMILIAR_SCHEDULE_GZIP on,
  a request whose `Accept-Encoding` names gzip (weight above zero; an iPhone's URLSession always does) is answered
  `Content-Encoding: gzip`, and every answer carries `Vary: Accept-Encoding`; the `ETag` is the same either way,
  since it names the content. The conference's programme is 204 KB plain and 50 KB gzipped.
- **`status` carries `schedule`**: the version the server last read, or null when it has none or
  FAMILIAR_SCHEDULE_PHONE is off. A client that keeps
  the programme fetches `GET /schedule` when this differs from the version it holds.
- **`GET /myday` and `POST /myday`** *(w16)*: his day for the phone's Menu over HTTP, on the tailnet only like
  `GET /schedule`, with no session. `GET` answers 200 `{at, threshold, picks, added, removed}`: the `myday`
  message's answer (the client messages table) without `programme`, which the phone holds from `GET /schedule`.
  `at` is now on the server's clock (ISO 8601 with offset), `threshold` whether the Threshold is on, `picks` each
  pick as `my-day.json` keeps it (His day: `id`, `label`, `title`, `stage`, `kind`, `starts_at`, `ends_at`, ...),
  and `added` and `removed` empty. `POST` takes the `myday` message's body as a JSON object, `{"pick": [ids],
  "drop": [ids], "threshold": true|false}`, each key optional, and its rules, by the one function the message
  uses (`myday.menu`): picks, each dropping every pick it overlaps, and drops by programme id, `via` `phone`,
  `session_id` null, and words `schedule` (the message writes `menu`: the two read apart in `changes`); at most 50
  ids in each list; an empty object only reads. It answers 200 with the same body as `GET`, `added` and `removed`
  (`[{id, label, starts_at}]`) saying what this change did. A body that is not JSON or not that shape, or a `pick`
  not in the programme, is 400 `{"error": "<words>"}` and changes nothing. Only `pick` is checked against the
  programme: a `drop` names a pick held, and one that names none is 200 and drops nothing (the message's rule
  too). A `POST` must say `Content-Type: application/json` (parameters allowed): any other type, one that does not
  read as a type, or none, is 415 `{"error": "<words>"}` and changes nothing, whatever the body holds. That is the route's one guard beyond the
  tailnet: a page open in a browser there can send `text/plain`, a form or multipart to another origin unasked, and
  `application/json` it cannot. Every answer but a 404 carries `Cache-Control: no-store`. 404 on both when
  FAMILIAR_MYDAY_PHONE is off.
- **`familiar programme`** `show [--scope all|near] [--at T]` prints the block, `now [--at T] [--no-picks]` the
  clock note, `json` what `GET /schedule` returns, and `check [--json] [--strict]` the data checked against itself
  (every session has its date, start, end, stage and title; every slug is a person; every person's `talks` agree
  with the schedule; no stage holds two sessions at once; umbrellas and held slots read sensibly), each finding a
  `contradiction`, a `gap` or a `note`; `--strict` exits 1 on a contradiction. It changes nothing: gaps go to the
  conference data seat, which owns the files.

## The room's energy *(w14)*

Atin's idea 17 (Dec 2, 10:38 PM): "a small always-on agent ... try and give an energy level report, and I can give my
own feedback about more or less energy." `familiar/energy.py`.

- **When.** Every `FAMILIAR_ENERGY_EVERY` seconds of stored session audio (the clock is the audio, so a check streams
  minutes in seconds), on the first final transcript line past it, a reading of the last `FAMILIAR_ENERGY_WINDOW`
  seconds of talk begins, if the window holds `FAMILIAR_ENERGY_MIN_WORDS` words. One at a time per session. None
  begins off the record, before consent, switched off, while stopping, or over the ceiling. A backlog is not the room
  now. While audio is stored faster than 1.5 times real time (the phone sending what it recorded through a dropout:
  measured over the last 10 s, and from the first frame after any 2 s without one, at least 1 s) and some came in the
  last 2 s, or while the window ends more than `FAMILIAR_ENERGY_EVERY` before the stored audio's end, the reading
  waits (logged `energy_deferred`, once) and looks again 2 s later; once the backlog is in, it reads the newest window,
  once. A reading whose window has fallen that far behind by the time it comes back is kept `held` `behind`, never
  shown, and the newest window is read next.
- **The room's lines only.** His words to the app (w12: an app question, a feedback item, a mark, and a line a label
  claims after it, by its transcript id) are never in a window, and the words a window needs are counted without
  them. A line his day's read gives back to the room (w14 Day) joins the window in its place by its audio.
- **On return.** A producer that comes back (`resume`, or a repeated `start`) is sent the newest shown reading and his
  answer to it (its `energy_feedback` event), after its proposals and before its `status`; a viewer (`watch`) is sent
  every shown reading in its history.
- **What it reads.** The window's transcript lines with their clocks, and signals measured from the same audio by our
  own code (stdlib, no model): words a minute, laughter and applause the speech-to-text marked, questions, the longest
  gap, loudness (median of the frames 10 dB above the floor, dBFS), its range, the share of time sounding, and loudness
  against this session's usual. A model reader gets one user turn and no system prompt (a sensor, not the agent's
  voice: no canon), thinking off, effort low, a JSON schema for `{level, word}`. Jev gets the window as state and two
  `choice` questions: the step on a five-step ladder (`still` `quiet` `engaged` `lively` `electric`), whose
  probabilities give the level (the expected step, mapped to 1 to 10), and the word.
- **His scale.** `$FAMILIAR_HOME/<realm>/energy/scale.jsonl`, one row per `energy_feedback`, written before its
  event (an answer acknowledged is kept; one that cannot be written is not acknowledged, so the phone sends it again):
  `at`, `session_id`, `reading_id`, `by` (the reader: the model id, `jev` whatever Jev's version, or `fake`), `raw`,
  `shown`, `feedback`. A line that cannot be read is passed over. A reader's offset is the mean, over his newest 8 answers to its
  readings (his newest answer per reading), of what he meant (`shown` + 1 for `more`, - 1 for `less`, + 0 for `right`)
  less `raw`, within plus or minus 5. A reading shows `raw` + offset, rounded, within 1 to 10. Kept across sessions
  and restarts; a company session's scale is the company realm's.
- **Ceilings.** It never interrupts: no card, no sound, no haptic, no `listener` message; a reading's model calls are
  not rows of `requests.jsonl` and not in `status.spend_usd`. At most one reading every `FAMILIAR_ENERGY_EVERY` seconds
  of talk, none once the session's readings cost `FAMILIAR_ENERGY_MAX_USD_HOUR` in an hour (a late shadow's cost included, and
  across a restart: a revived session counts its readings of the last hour) (on 14 real
  three-minute windows, Haiku 5.5 cost $0.0001 to $0.0003 a reading, about $0.003 an hour). Off
  switches: `serve --energy off` (the server), `start.energy` / `energy_switch` (the session), and the app's switch in
  Tech (*(w13)* in 0.8 too: the Menu has no Energy row).
- **Off the record.** A reading under way when Atin goes off the record, or switches the readings off, is held
  (`off_record`, `off`) even when he is back before it ends. Once Atin is off the record no reader is asked: a reading still measuring its audio stops there
  (`reason` `ai_out`). A model call already sent runs to its answer, and the reading is kept `held` `off_record`,
  never shown. At `stop` a reading under way is waited for at most 5 s; one that comes back after is kept `held`
  `stopped`, and one that does not is given up. A reading takes its id only once it comes back.

## Notes on people *(w21)*

His own notes on people, met or not (`familiar/notes.py`; FAMILIAR_NOTES, on in the deploy). Private: kept in
`$FAMILIAR_HOME/<realm>/notes.jsonl` (The session folder, outside the sessions) on Atlas and in the nightly archive;
never in a repo, the log (a note's id alone) or any outside service; never in the people file, which belongs to the
conference data seat.

- **Three ways in, one store.** The NOTE key (`note`, the client message: `source` `key`), a typed note (`chat`), and
  `familiar note add` (`cli`; `scripts/note add` on Atlas's deployed app). A note is about one person, by slug: the
  people file's, a `met-` slug (someone met, The people met), or `note-<name>` for someone in neither (the name folded
  as a `met-` slug is, `Zoë Ångström` is `note-zoe-angstrom`). None of them asks a model, so each works off the record.
- **The people file's own note.** An entry's `atin_note` (a string, Atin's words, written by the conference data seat) is
  read as a note on that person, read-only: id `file-<slug>`, `source` `file`, `at` null, shown in `notes`, the agents'
  block and `familiar note list` like any other, and never written or taken back by Familiar (`familiar note rm` refuses
  a `file-` id, exit 2). It changes when the people file does.
- **A name, typed.** `familiar note add` and a `note` with a name and no known slug read the name as `familiar met
  add` does, with no speech rules: the entry whose slug it is; else everyone whose whole name it is (case, accents and
  punctuation aside), in the people file (attendees and agents included), among the people met and the people noted;
  else, for one word, everyone whose first name it is, except attendees and agents, who are named only by their exact
  full name. One person: theirs. None: a new `note-` slug. Several: `familiar note add` exits 2 and lists their slugs
  (give the slug, or `--new` for someone else); a `note` takes a new `note-` slug.
- **A typed note (CHAT).** *(w21 repair 2, ruled by Merge and the Captain)* Only three forms make a note, at the
  start of the line (after at most a greeting such as `Hey Familiar,` and `a quick`): `Note on <Name>: <text>` and
  `Note about <Name>: <text>`, the name (at most 5 words) ended by a colon, a dash between spaces, a comma or an aside
  in parentheses (kept at the head of the note: `(@wrenhal) wants to compare notes`); and `Note: <Name>: <text>`, the
  name (and any aside) ended by a second colon. *(w21 repair 3, B1)* `Note: <text>` without that second colon is never
  a note, whoever its first words may name: `Note: Mark the time the keynote started` goes to the agents though a Mark
  is known. Who the name is: as `familiar note add` reads it (A name, typed). A name nobody is known by makes a new
  person (`note-<name>`) only in `Note on` or `Note about`, with two or more capitalised words of a name (two letters
  or more each, or an initial `W.`; no possessive): `Note on Juno Vale: ...` does, `Note on HarborCon: ...`, `Note
  about AI safety: ...` and `Note on Stage B: ...` do not; `Note: <Name>: ...` is a note only about someone already
  known. Never a note on an agent (Familiar's voices, GregorOvich and Phosphor, or anyone the people file lists as an
  agent). `Remember that ...` is no trigger at all. An explicit form is always a note, whatever question or bid its text holds, in any sentence (*(Captain, Dec 5)* `Note on Juno Vale: vegetarian?` and `Note on Dana Reyes: builds robots. What should I ask her?` are kept); only a question mark in the name part (`Note on Wren Ito? No, Sam Quell: vegetarian.`) makes the line no explicit form, and it goes to the agents. Every line that is not a note goes to the agents exactly as
  before w21. A note is his to the app (its `say` event has `to` `app`; no request of the agent's carries it), sorted
  on the same path as W12's app questions and feedback items. Then:
  one person: the note is kept at once and answered with that person's card (`person` carrying the new note) with the
  line's `ref`. Several: nothing is kept; an `answer` card with the `ref` says `N people are called <name>. Your note
  is not kept yet: tap NOTE on the right card below and send it there.`, then each one's `person` card (at most 6) with
  `note_pick` `{text}` and no `ref` (his NOTE on one sends that text as a `note`). None: kept at once under a new
  `note-` slug and answered with its `noted` card. Off the record the note is kept at once and its cards wait, as W12's
  marks' do, for his return (`ai_in`); a stop before it shows none. A card already shown for a line is never shown
  again by a resend of its `ref`. With FAMILIAR_NOTES off it is a line to the agent, as before.
- **On every person card.** `person.notes` (newest first, at most 5) and `person.notes_count` (The `card` message). A
  person card shown in a session, by any path (a name heard, met, an agent's), carries the notes standing when it is
  shown.
- **A noted person named.** Matching is unchanged (who a line names, under the rules above). A person with a note who
  is named or heard gets a card carrying their notes once a session even when the recall (10 minutes, A name mentioned)
  would hold it, when no card of theirs that session has carried notes yet; under the card spacing of the person card
  rules otherwise. Someone only noted (`note-`) is carded when a final line says their whole name (two words or more;
  never a first name alone), once a session and then as a mention, with no model request.
- **The agents' notes block.** With FAMILIAR_NOTES on, the room's listener (its deciding model and its composer, which
  read the same turn) and the deeper look each carry, in the user turn of a request, never the canon's system prompt,
  a block that begins `[familiar: his notes on people here]` (with a line telling the agent to use a note when that
  person is near or named, never read it out as written, never say he wrote it), then one line per person, `- <Name>:
  "<note>" (<Fri 2:31 PM>); "<note>"`, at most 3 notes each (the newest, each cut to 300 characters) and 8 people, in
  this order: people named in the turn's own lines and typed lines, people named in the session in the last 15 minutes,
  people met today, then the room's roster (the people file less attendees). A note is carried once a conversation:
  a later request carries only notes its conversation has not had (a fresh conversation carries them again), and no
  block when none is new. The deeper look carries the whole block at each look. A note added during a session reaches
  the agents at their next request; nothing is pushed into the session's feed. *(w21 repair, ruled)* No request that
  carries the web search tool carries the block: a session whose composer may search the web (FAMILIAR_COMPOSE_SEARCH
  not `off`, the default) puts it in none of the room listener's requests, all of which carry the tool's definition,
  so there only the deeper look (no tools) reads his notes.
- **The People list.** `GET /people` (and `GET /people/<slug>/notes`, The web panel): everyone met (The people met)
  and everyone noted, newest first, the noted-but-not-met marked `met` false.

## The session folder

`$FAMILIAR_HOME/<realm>/sessions/<YYYY-MM-DD>/<session_id>/` (local date of the start). A company session writes
nothing outside `$FAMILIAR_HOME/company/`.

| File | Holds |
|---|---|
| `session.json` | `session_id`, `realm`, `agent`, `canon`, `mode` (the starting mode; switches are `mode` events), `input`, `sample_rate`, `started_at`, `stopped_at`; at stop also `spend` `{usd, usd_per_hour, requests}`; *(w5)* `listener_ids`, the highest `listener` id number sent, so a restarted server never reuses one; *(w8)* while any wait, `notices_owed` `[{typed, reason}]` (*(w13)* with the `ref` and `refs` the notice will carry); *(w14)* `energy` (`true`/`false`) once a start or a switch set it, and at stop `energy_spend` `{usd, readings, shown}` when any reading was made; *(w13)* `decide_by`, who the start asked to decide (else `FAMILIAR_DECIDE_BY`; switches are `decide` events); *(w12)* `began_at`, the phone's own Start time, when its `start` carried a valid one; *(w12)* `end_asked` `{at, reason}` once `familiar stop` asked it to end (`at` local ISO 8601; kept after the stop); *(w18)* `cards` (`fewer`, `normal`, `more`) once a producer's `prefs` changed it (changes are `prefs` events); *(w19)* `deep` (`off`, `fewer`, `normal`, `more`) the same way, `normal` when absent; *(w20)* `spacing`, `writer`, `angle` and `spoken` the same way, each absent until set (a revived session takes them up only with FAMILIAR_MIXER on); *(w22 T1, FAMILIAR_ROOM_TALK `offer` or `on`)* `room_tapped_at`, his newest `mode` tap taken (local ISO 8601), one that changed no mode too, so a revived session keeps the room's 10 minutes of quiet after it |
| `audio.pcm` | Every stored sample, s16le mono 16 kHz, appended and fsynced |
| `hold.lock` *(w12)* | Empty; present while a server holds the session open, with that server's exclusive `flock` on it (`familiar sessions`, above). Removed when the server lets the session go; one a crash left is unlocked |
| `transcript.jsonl` | One `transcript` message per line; *(w13)* `speaker` and `speaker_name` as first told (the `speakers` events in `events.jsonl` correct them) |
| `cards.jsonl` | One `card` message per line (person cards included); *(w13)* a card that takes another's place keeps its `replaces`, and a quick card its `quick` |
| `proposals.jsonl` *(w2)* | One `proposal` message per line, for every proposal the listener returned, sent or not |
| `events.jsonl` | One `event` message per line; `ai_out`/`ai_in` carry `at` |
| `requests.jsonl` | One row per model request (*(w5)* per model call): `at`, `model`, `trigger` (`pause`, `interval`, `say`, *(w13)* `more`, *(w14)* `talk`, whose rows also carry `agent`: the voice the call wrote, on that agent's canon, *(w14)* `afterglow`, whose `step` is `afterglow` too), `input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `usd`, `card_id` (or null), *(w2)* `proposal_id` (or null), `system_sha256`; *(w5)* `listener_id` (the `listener` id of its request), `step` (`decide` or `compose`, *(w8)* `again` for the call that asks once more for an answer, *(w14)* `talk` for a talk card's, *(w12)* `help` for an app question's, with trigger `help`), `latency_s`, `ok`; *(w6)* `tools`, the tool uses of that call, in order (`{"tool": "web_search", "query", "results": n}` or with `error` its code; `{"tool": "read_dossier", "slug", "found"}`), empty for none, and `web_search_requests` when the call searched (its usd includes $0.01 a search). A composer that read a dossier has a row per call; the reply's row is the last. A card's or proposal's id is on the row of the call whose reply it is, the last call of its request that answered. *(w13)* A `more`'s call is a row with trigger `more`, step `compose` (`decide` when the composer is off and the deciding model wrote it), `listener_id`, `card_id` and `proposal_id` null, and `more_id`, the card it was about. *(w13)* Jev's calls are rows too, `step` `gate` (`model` Jev's, `usd` its cost), with `trigger` `line` (a look at a new line) or `pair` (a look over the words the model read); a shadow's calls carry `shadow: true`; Jev's look at a line belongs to no `listener` request (`listener_id` null), and its look over the words of a request of the deciding model's own carries that request's id. At a gate (`trigger` `gate`) the two calls are `step` `quick` (the deciding model's) and `write` (the writer's); a quick call that ended after its request did is a row all the same, with that request's id. A typed line answered by a request that a gate began keeps `trigger` `gate` with today's steps (`decide`, `compose`, `again`). *(w16)* A direct question's calls are `trigger` `direct`, `step` `quick` (the deciding model at low effort) and `write` (the composer; the deciding model when it is off), each with `agent` (the voice asked, on its canon: `system_sha256` is that canon's); a quick call that ends after the writer's answer went out is a row all the same, when it ends, with that request's id (and its `unshown` record, `replaced`). *(w18)* A look of the deeper look is one call, a row with `trigger` and `step` `deep` (`model` FAMILIAR_DEEP_MODEL's; `system_sha256` the session agent's canon), `card_id` when its card showed; *(w19)* `due` (`interval`, `lull`, `floor` or `nudge`) and, for a nudge, `nudge` (`card`, `proposal` or `typed`): why it came (The deeper look, in the rules). *(d1)* The deeper writer's check of a safety card is a row of `step` `safety` (its model's, the trigger of the request it screened, after that request's other calls; Safety cards, in the rules); a card it let through keeps its `card_id` on the row of the call that wrote it. The session's spend stays the sum of the file |
| `unshown.jsonl` *(w8)* | One row per model reply that did not show as it came, with its reason and text ("Nothing is dropped silently") |
| `more.jsonl` *(w13)* | One row per card a `more` was answered for, beside that card's `cards.jsonl` row and keyed by its id: `at` (the answer's `emitted_at`), `id`, and `text` or `error` (*(w13)* only `refusal`, `nothing` or `empty`). A repeat, and a restarted server, answer from it. A `more` refused before any model was asked (`off_record`, `stopped`, `no_more`, `unknown_id`, `no_listener`) has no row; *(w13)* nor has one that failed in a way that may pass (`late`, `error`, `network`, `overloaded`, `off_record`), and a restarted server passes over such a row an older one wrote |
| `digest.jsonl` *(w18)* | One `row` `digest` per digest written (The conversation digest, below): `n`, `at`, `reason` (`interval`, `end` or `hand`), `session_id`, `since` and `upto` (the stretch read: after the last digest's `upto`, through this one's), `lines`, `words`, `ok`, `skipped` (`few_words`: under 40 words heard, no request made; else null), `model`, `usd`, `latency_s`, `conversations` (each with its `id`, its place, and each follow-up with its `id`, `slug` and `unsure`), `card_id` (null when there were none), `read` (the `emitted_at` of every line it read), and with a card its `text` and `more`. Its `n` is taken under a lock on the file as the row is appended (a row torn by a crash is closed with a line break first). A digest given up is a row with `ok` false, its `error`, `attempts` and `moved` (true: the cursor moved past its stretch). One `row` `shown` (`card_id`, `session`: the session it showed in, `at`) per card the phone reported `rendered`. The rows stay as written; every reader takes them as they read now (The conversation digest, "Read back") |
| `digest.md` *(w18)* | Every digest of the session, oldest first, to read: rewritten whole at each |
| `words.jsonl` *(w16)* | The phone's lines (`words`) and what became of them, one row each, in the order taken: `row` `words`, `id` (`w<n>`), `ref`, `text`, `audio_start`, `audio_end`, `said_at` (the phone's, or null), `at` (when the server took it), `taken` (true: decided), `why` (null when taken; else `atlas`: Atlas's line for its words was decided first, with `lines` its ids; `off_record`: said in a pause a viewer made, *(w15)* or in any pause by the said clock, or heard across one; `stopped`; `consent`) and, when taken, `mine` (his words to the app). *(w15)* A row dropped `off_record` has no `text`: what was said off the record is never written, only its id, ref, times and why. *(w15 follow)* Nor does any row not taken but `atlas` (whose words Atlas's line holds on the record): `stopped` and `consent` rows have no `text` either. And one row per Atlas line the phone's lines had already carried, so not decided again: `row` `seen`, `line` (the transcript line's id), `words` (the ids of the phone lines it matched), `at`. A restarted server reads it back. Private as the transcript is; never in a log |
| `marks.jsonl` *(w12)* | One row per mark, written before its card: `at` (when it was said, local: the session's `started_at` plus `said`), `said` (seconds on the session's clock: its line's `audio_end` plus the seconds off the record before it, or when it was typed), `audio` (its place in the stored audio: the line's `audio_end`, or the audio stored when typed), `source` (`spoken` or `typed`), `text` (his words with it, `""` for none), `line` (the line that said it, `{id, at, text, source}`), `before` (the final transcript lines said in the 90 s before it, oldest first, at most 40, `{id, at, text, source}`; none for a typed line revived after a restart) |
| `feedback.jsonl` *(w12)* | One row per feedback item, written before its card: `at`, `source` (`spoken` or `typed`: how the key came), `text` (his words), `lines` (the lines it came from, in order: the key's line and, when its words were another line, that line too; each `{id, at, text, source}`, `id` the transcript line's, or the `say` event's), `before` (up to 3 final transcript lines said in the 120 s before them, oldest first, `{id, at, text, source}`) |
| `renders.jsonl` | One row per `rendered`: `id`, `emitted_at`, `rendered_at` (server receipt) |
| `leave.jsonl` *(w14)* | One row per code shown with a line (`POST /leave/shown`; *(w13 My Card)* or per card left, a `leave` message, its `at` when he left it): `at`, `line`, `composed`, `edited`, `with`, `ref`, `rev`. The digest reads it, the newest showing (`rev`) of each `ref`: each is a line `(Atin left his card with <with>) <line>` among the session's, so a promise in it is a follow-up |
| `leave_pending.jsonl` *(w13 My Card)* | One row per card left as it came (`ref`, `at`, `with`, `tz`, `place`: its place in samples, `received_at`), and one per card that kept nothing (`ref`, `settled`: `off_record`). A card noted, neither kept in `leave.jsonl` nor settled, is written by the next server start once its session has ended |
| `decisions.jsonl` *(w13)* | One row per look or decision of either lane (below); made by its first row, so a session that never had one has none |
| `energy.jsonl` *(w14)* | One row per energy reading, shown or not: `id`, `at`, `ok`, `by`, `audio_start`, `audio_end`, `window_s`, `signals`, `read` (the reader's call: `usage`, `latency_s`, `usd`), `reader` (the scale's key: the model id, `jev` or `fake`), `level`, `word`, `raw_level`, `offset` (or `reason`: `ai_out`, `error`, `refusal`, `unreadable`, `late`, ...), `shadow` (the other reader's, never shown), `usd`, `spend_usd`, `shown`, `held` (`off_record`, `stopped`, `off`, `behind`) and `emitted_at` when shown |
| `met.jsonl` *(w14)* | One row per meeting heard: `at` (real), `when` and `day` (FAMILIAR_CLOCK's time of the window's first line, and its local date), `session_id`, `line_ids`, `name`, `slug`, `file`, `does`, `quote`, `card_id`, `held` (`gap`, `hour`, `off_record`, `known`, or null) |
| `ledger.jsonl` *(w14)* | One row per window taken: `at`, `model`, `halves`, `line_ids`, `earlier_ids`, `reason` (`error`, `not_json`, `off_record` (not read: he stopped off the record), or null), `reply` (its text, at most 8,000 characters, never thinking), `met` and `promises` (rows written), `dropped` (each item left out: `half`, `reason` (`not_a_name`, `name_not_said`, `quote_not_said`, `name_not_in_quote`, `no_what`, `bad_owner`), and its name or person and quote), `held` |
| `promises.jsonl` *(w14)* | One row per promise: as `met.jsonl` with `key`, `person`, `slug`, `owner`, `what` for `name`, `file`, `does`. Each ledger request is a `requests.jsonl` row (`trigger` and `step` `ledger`, `listener_id` null) |

*(w13)* **`decisions.jsonl`**, one JSON object per line. The listener gives the server its part; the server adds `at`,
`listener_id`, `card_id`, `proposal_id`, and for a request that could show something (a `listener` request), `shown`
and the final `held`. A row the disk cannot take is lost; the session goes on. Nothing in it goes to any client.

| Field | Holds |
|---|---|
| `at` | Local time with offset, when the server wrote the row |
| `by`, `role` | `model` (the deciding model's lane) or `jev`; `decide` (it could put a card up) or `shadow` (logged only) |
| `trigger` | `pause`, `interval` (the model asked); `line` (Jev looked at a new line); `pair` (Jev asked over the model's words); `gate` (a card asked for after an open, or an open that was dropped); `private` (Jev heard a request to keep something off the record and the server asked Atin; `choice` `notice`) |
| `step` | `gate` rows: `quick` (the deciding model's answer) or `write` (the writer's): an open the two were asked about has a row for each, whichever showed, each time it was asked (again after a request that failed); absent on an open nobody was asked about, and on other rows |
| `audio_end` | Seconds of session audio the row looked up to |
| `pair` | A string shared by a model row and the Jev `pair` row of the same moment; null on every other row. *(w13)* Never given twice in a session: each listener's ids carry a tag of its own, so a session taken up again after a restart gets new ones. A reader joins the two halves by `pair` and `audio_end` together (both halves read up to the same second), as sessions written before the tag may repeat an id |
| `model` | The model that answered (on a `gate` row, its `step`'s) |
| `choice`, `text` | What it wanted (`nothing`, a card kind, `say`, `notice`, or `error`); the card's or line's text when one was written, else null |
| `gate` | Jev rows only: `{choice, kind, p_open, worth_a_glance, mid_thought, covered, private, open, hold}`; on a `gate` row, those of the look that opened it |
| `shown` | True when a card or a proposal reached the session (`done` `card` or `proposal`); false or absent otherwise |
| `held` | Why something wanted did not show (`card_gap`, `talk_mode`, *(w20)* `spoken_never`, `off_record`, `late`, `invalid`; `replaced`: a quick card the writer's card went out instead of, or a writer's line to say with a card already up; for an open nobody was asked about, or one whose request failed and that is not asked again, also `superseded` by a newer open, `asked` (a gate request had read those words, or a card came of them), `switched` (the session went back to `model`, or Jev refused its key), `claimed` (*(w12)* his words to the app claimed the line it opened on; the open it had replaced, already written as `superseded`, waits again and may be asked after all) and `stopped` at the session's end; *(d1)* `safety`: a safety card held, Safety cards in the rules): the server's `held` when it has one, else the listener's; null when shown |
| `safety` *(d1)* | On the row of a request whose card or line was a safety card (Safety cards, in the rules), shown or held: `{flag, by, verdict, why}` and, when the deeper writer was asked, `asked` (its model) and `said` (its `why`, at most 200 characters, when it gave one); `new` true when it came within 20 minutes of the last and the lines since held a new clear statement. `flag`: `marked` (the model's `"safety": true`), `words` (its words) or `both`. `by`: the model that wrote it. `verdict`: `show` or `hold`. `why`: `writer_yes`, `writer_no`, *(train 59)* `not_safety` (the writer found it no safety card at all: shown as an ordinary card, no quiet started), `unreadable`, `no_writer`, `quiet` (*(train 59)* a deeper model's within 20 minutes with no new clear statement, nobody asked; it starts no new 20 minutes), `deeper` (a deeper model wrote it: shown), `off_record`, or the check's failure (`late`, `overloaded`, `network`, `error`, `refusal`). Absent on every other row |
| `reason` | Why a look or call failed (`late`, `overloaded`, `auth`, `rejected`, `network`, `error`, `refusal`), else absent |
| `latency_s`, `usd`, `waited_s` | Of the row's own call or calls (a `gate` row: its `step`'s); `gate` rows: seconds from the open to asking |
| `look_s` *(w13)* | On a `gate` row of a model asked (one with `step`): the seconds of the Jev look that opened the gate. The open's clock, and so `waited_s`, starts once that look is taken, so a card's time from the last words is `look_s` + `waited_s` + `latency_s`. A row written before this field has none: a reader takes the `latency_s` of the opening `line` row (the same `audio_end`) |
| `listener_id`, `card_id`, `proposal_id` | The `listener` request (one under way or lately ended, when the listener names it) and what it showed: the card or proposal of that request (on a `private` row, its `notice`), never the notice for a typed line; else null |
| `replaces` | On a row whose card took another's place: that card's id (as on the card); absent otherwise, *(w13)* and when the card named a gate request's `listener` id instead |
| `fallback` | True on a model row asked because Jev was failing |

*(w14)* `familiar promises` lists every `promises.jsonl` row of the realm (with `--day`, those whose `day` is it) and
each line Atin approved when he left his contact card (`leave.jsonl`, W14 Leave: the newest showing of each
opening, `source` `leave`, `owner` `atin`, `person` its `with`, `key` `<session>/leave-<ref>`; *(w13 My Card)* not a
card left with the head alone, which promised nothing). `--drafts` writes `$FAMILIAR_HOME/<realm>/promises/drafts/<key>.json` (`key`, `promise`,
`subject`, `body`, `for`, `composed_by`, `composed_at`, `saved`) for each that has none, its model call a row of
`drafts/requests.jsonl`: Atin's own voice, two to five sentences, no em-dashes, nothing the promise and its words do not
say, brackets for what he must add (`[link to the paper]`). `--push` saves each draft whose `saved` is null with
the draft command (`--command`, else FAMILIAR_DRAFT_COMMAND): `<command> --to <his own address> --subject ..
--body-file -`, the body on stdin, which prints `saved draft <ID>` and may print `open: <URL>`; the body's first line
is `[For <person>: put their address in To, then delete this line.]` (no address is ever guessed: a name could match the wrong person in his mail),
and prints `{key, draft_id, open}`, writing each save the moment it is made to `$FAMILIAR_HOME/promises-pushed.jsonl`
on the machine that ran it (made, and found writable, before the first save; else nothing is saved): a draft found
there is never saved again (its line says `recorded`, and the script marks
it), so a run cut short or a lost `--mark` saves nothing twice. `--mark` records `saved` `{draft_id, at}`. A draft
the template wrote because the model failed (`composed_by` `template (the model failed)`) is never pushed (its line
says `skipped`) and is written again by the next `--drafts`. With no draft command (the default), `--push` writes
each draft as a text file (To, Subject, the body) to `$FAMILIAR_HOME/promises-outbox/<realm>-<key>.txt` and its line
says `written` with that path: nothing is saved, recorded or marked. Nothing sends.

*(w18)* `familiar promises` also lists each session's digest follow-ups (The conversation digest, below) with Atin on
one side (`owner` `atin`, `them` or `both`; `both` listed as `atin`) whose quote was heard, `source` `digest`, `key`
`<session>/digest-<n>-<conversation>-<follow-up>` (each the place it was written in, kept however many beside it
are taken out since), `card_id` the digest's card. They are read as the digests read now (the digests' views: what
his words to the app claimed since is gone). The ledger comes first, as before the digest (the Merge Captain's cut on
5c5b350d: the two word one promise differently, so 4 of the ledger's 5 came back twice): a follow-up is never a
promise of its own where a ledger row or a card he left of that session, whatever its day, holds it. Only a row heard
inside the follow-up's conversation may (its `when` within the conversation's span, 120 s of slack either side, and
no nearer another conversation's of the session: never across conversations, so never across days), and only one the
same side owes (a `both` either side) to the same person: two slugs only when equal (never alex-kim and alex-chen,
never "Ann Lee" and "Ann Lee Carter", minted or the file's); a row with no slug, or with one the ledger minted from a
first name alone (`met-sam`, `met-alex`: a bare name, not a sure slug), by its name, the follow-up's person's whole
name or a first name alone that starts it ("Jonah" and "Jonah Feld"). Where the names cannot tell (the
follow-up `unsure` or with no slug, either unnamed, or the row's name a first name alone that two of the
conversation's people share), a quote that holds the follow-up's or is held in it (4 words or more) may; a row naming
someone else never does (the Merge Captain's review of 61ecde94). It is listed under that row as `also heard, from
the conversation digest: <what>` (`--json`: in the row's `also_heard`) and never drafted. One the ledger does not
hold is a promise; two of the digest's are one only when the same side owes the same person the same text, case and
punctuation aside, so two obligations that share most words ("send Sam the paper", "send Sam the slides") are always
two rows. A
follow-up has a `slug` only when it names one of its conversation's people surely (their whole name, or a first name
only one of them has) and that person was matched surely; a first name alone that two of them share is `unsure` and
has none, whatever either was heard as, and so is one whose person is `unsure` (a bare "Alex" matched loosely to the
file's Alex Kim). `--drafts` and `--push` take the promises as any other: a draft email, never sent. `familiar met` lists each person of a digest's conversations (not a talk) whose name was said and
matched surely, once per session, `source` `digest`, `does` `talked about: <what the conversation was about>`, unless
that session's ledger or a hand-added row that day has met them; a first name alone outside the people file is left
out. A digest's `does` never goes into a draft: a draft's lookup of who the person is leaves out the digest's rows as
it leaves out a hand-added one (the model's summary of what was said is not their own words). As text, both say
`(from the conversation digest)`. Nothing of the digest is written into `promises.jsonl` or `met.jsonl`, so a live
session's person and promise cards are as they were.

*(w14)* `session.json` also keeps `afterglow_upto`, the audio second through which conversations were closed (or the
switch last changed), and `afterglow_off`, so a restarted server never takes their lines up again, nor any heard while
switched off. *(w14, w12)* `afterglow_left_out`: the transcript ids of lines W12's desk took as his
to the app only after they were heard (claimed by a label after them, or a question said again), which a revived
session leaves out of the afterglow as the live one did. *(w14)* `given_back`: the transcript ids of lines "My day."
said alone took and its read gave back to the room; any later claim of his (a label after it, a feedback item's
lines, a mark's line) takes the id out for good, and a give-back never undoes such a claim made while the line was
being read (the desk is told of a give-back, so a label after it claims the line as one of the room's).
`leave.app_lines` (Leave, the digest, the night cards) reads them as the room's once the session has ended, its
feedback items' and marks' lines being his whatever the list says. Outside the sessions:

| File | Holds |
|---|---|
| `$FAMILIAR_HOME/<realm>/days/<YYYY-MM-DD>/kept.jsonl` *(w14)* | One row per keep or un-keep of an afterglow (its session's day): `id`, `session_id`, `kept`, `verdict`, `via`, `at`; a keep also carries `emitted_at`, `from`, `to`, `glow`, `door`, `who`, `people`. The last row of a card is its state. Read it through `familiar.afterglow.kept(realm, day)` (or `familiar afterglow kept`), which gives the kept ones, each with `kept_at` |
| `$FAMILIAR_HOME/<realm>/notes.jsonl` *(w21)* | His notes on people, the realm's across every session, append-only (Notes on people): one row per note, `at` (real, local ISO 8601: the phone's `at` when it sent one), `id` (`n-` and 10 hex digits), `slug`, `name` (as resolved), `text` (at most 1,000 characters), `source` (`key`, `chat` or `cli`), `session_id` (or null), `deleted` (false); a `key` note also `ref` (the phone's), a `chat` note `say_id` (its `say` event's id). A later row with the same `id` and `deleted: true` takes the note back (`familiar note rm`). Private: it goes nowhere but Atlas and the nightly archive (a realm's top-level files go with it to the archive); the log has a note's id alone. Read through `familiar.notes.store(realm)`, which re-reads the file when it changes. *(w21 repair)* It is read line by line: a line that is not whole JSON in UTF-8 (cut short by a crash, a character split) costs itself alone, logged `notes_lines_skipped` with its line number, never its words; an append to a file whose last line was cut short starts on a new line |
| `$FAMILIAR_HOME/settings.json` *(w14)* | Runtime settings: `afterglow` (`on` or `off`) and `afterglow_at` |

Digests: `$FAMILIAR_HOME/<realm>/digests/<YYYY-MM-DD>.md`, with the sections `## What was said`, `## People met`,
`## Questions worth chasing`, `## Follow-ups`. The digest's model requests are rows in
`$FAMILIAR_HOME/<realm>/digests/requests.jsonl`, in the same shape as a session's. *(w14)* The digest leaves `afterglow` cards out of its sessions and is given the realm's kept afterglows of the day instead, as `<kept_afterglows>` after them; an afterglow never kept reaches no digest. `familiar archive` copies each
session folder of the day to `$FAMILIAR_ARCHIVE_DEST` (`host:/path`) at `<path>/<realm>/sessions/<day>/<session_id>/`
and, with `--verify`, compares sha256 of every file on both sides.

*(w11)* What `familiar archive` copies is a point-in-time clone of each session's files (APFS clonefile, else a plain
copy; a `*.tmp` file and a file gone since the listing are left out), made under `$FAMILIAR_HOME/archive/` and removed
after, so a session still being written is copied as it was at one moment and verified against that moment. rsync
(`-rlpt -I`, never `--partial`) merges the clones' realm folders into the root: every file of a session being copied is
sent whole or not at all, none skipped for its size and time, and an interrupted copy never replaces a good one;
nothing on the destination is deleted. `FAMILIAR_HOME` must exist (a missing one is a failure, not an empty night). A
verified copy is recorded in `$FAMILIAR_HOME/archive/state.json` (`dests` → destination → session path →
`fingerprint`, `copied_at`, `files`, `bytes`, `ended`), the fingerprint (each file's path, size and modification time)
taken just before the clone. `--due` takes every session of every day up to `--until` (default yesterday, local date)
whose fingerprint differs from its recorded one, checks the root's marker even when none is due, and always verifies;
a session whose copy does not verify is not recorded and is tried again the next night. So a session still open at
03:30 is copied as it is and again every night it has changed since; the copy that stands is the one taken after its
last write, and once it has ended (`stopped_at` set by any stop but the server's own after the grace period or
*(w12)* at its shutdown) and its
fingerprint matches, it is settled. One run at a time per `FAMILIAR_HOME` (a lock in that folder). `--due` prints one
JSON line: `until`, `found` (sessions up to then), `copied`, `failed`, `settled` (already there as they are), `open`
(copied while not ended), `files`, `bytes`, `days`; it exits 1 when any copy failed or the destination could not be
reached. `--day` prints `day`, `sessions`, `files`, `verified` as before.

*(w18)* `--session <realm>/sessions/<YYYY-MM-DD>/<id>` (or that folder's absolute path inside FAMILIAR_HOME, reached
through no symlink and holding a session.json; anything else fails, exit 1) copies that one session by the same path:
the clone, rsync through the marker, sha256 verify, and the copy recorded in `state.json`, always verified. When its
recorded copy has the session's fingerprint it copies nothing and checks no root. Unlike `--due` and `--day`, which
fail at once when another run holds the lock, it waits for the lock, trying it every second for up to 30 minutes
(`SESSION_LOCK_WAIT_S`), so a session stopped while the nightly run copies goes once that run is done; past that it
fails. It prints one JSON line: `session`, `copied` (1 or 0), `failed`, `settled`, `open` (copied while not ended),
`files`, `bytes`, `verified`, `waited_s` (seconds it waited for the lock); it exits 1 when the copy failed or the
destination could not be reached. The server runs it at each session's stop and every 90 minutes
while one is open (FAMILIAR_ARCHIVE_LIVE); the nightly `--due` then finds those sessions settled.

*(w14)* **Everything kept beside the sessions.** A realm's other files are archived as a session is: copied to the
same path under the destination, the same clone, rsync and sha256 verify, recorded in `state.json` under their path,
and copied again whenever their fingerprint changes, so a file written after its day ended (an afterglow liked the
next morning, a talk kept later, a digest rewritten) reaches the destination the next night. The units: each day's own
folder, `<realm>/days/<day>/` (the afterglows kept, and every other file a day keeps), once its day has ended; every
other top-level folder of the realm, whole (`attended/` with its kept flags, `morning-star/`, `undertow/`, `night/`,
`pages/`, `energy/`, `leave/`, `promises/`, `digests/`, and whatever a later wave adds); and the realm's own top-level
files (`my-day.json`, `leave.json`) as one more unit at `<realm>`. `sessions/` is the sessions' own; FAMILIAR_HOME's
`archive/` (this run's state) is not a realm's. `--due` takes every day folder up to `--until` and the rest; `--day`
the day's own and the rest. A unit with no file is skipped. A file that cannot be read (its mode, a disk error), or a
folder in a unit that cannot be listed or entered (mode 000, 0600), fails its own unit, never the night: the night
copies and records every other unit, names the file or folder (`verify: cannot read ...`, `verify: cannot list ...`),
exits 1, and tries that unit again the next night. A folder the units are found in (a realm, its `sessions/` or
`days/`, a day of sessions, a session's own) that cannot be listed or entered is taken for a unit of its own and fails
the same way; it is never recorded, so a later night never takes it for settled. A symlink is never followed: a
symlink in a unit, to a file or a folder, and a unit reached through one are left out, so only files inside
FAMILIAR_HOME are copied. The summaries add `folders` (every unit but a session): with `--day` its count; with `--due`
`{found, copied, failed, settled}`, while the top-level counts stay the sessions'. `files` and `bytes` cover both;
`days` lists the days of the sessions and day folders copied.

## The web panel

`GET /` serves the panel; it connects to `/ws` as a viewer (`watch`, `session_id` from the query string `?session=`,
default `latest`) and shows the live transcript, cards, which input is live, realm and agent, spend so far, an
**Off the record** button and a box to type to the agent. It sends `rendered` for each transcript line and card once it
is in the DOM.

*(w4)* `GET /people/<slug>/photo` returns that person's first photo: its `src` is read relative to the people file's
folder, with `Content-Type` from the extension (`jpg`, `jpeg`, `png`, `webp`). An unknown slug, a person with no photo,
a missing file, or a `src` that leaves the people file's folder returns 404.

*(w7)* `GET /people/<slug>/dossier` returns the opening of that speaker's dossier in FAMILIAR_DOSSIERS, as JSON
`{slug, name, section, paragraphs}`: its first `## ` section's title and up to 3 paragraphs (2,400 characters in all),
as plain text without citation marks, links' addresses, comments or emphasis, and nothing from that section's next
heading on (of any level, underlined ones included). Only the file's first 20,000 characters are read, at each request,
never cached. *(w9)* The section also stops at a heading in a list item or a quote (any line whose first mark, past
indentation and list or quote marks, is `#`) and at a rule (`***`, `___`, `---`); only the file's own `# ` title may
stand before its first `## `, and when any other heading comes first there is no opening (no paragraphs), never a later
section. Front matter is the block between a first line `---` and a `---` or `...` line before any heading; a byte
order mark is not text. Images, bare and angled web addresses, and link and footnote definitions are left out, and a
paragraph that would have under 80 characters of room is not begun. *(w12)* Web links are kept, as `[text](url)` (the Captain, Dec 2): a link to an http or https address with a host keeps its text (emphasis gone) and its address (the target's first word, angle brackets gone, any title dropped); a bare or angled web address becomes `[host/path](url)` (no scheme, no trailing `/`, at most 80 characters; `www.` addresses made `https://`), with the `.`, `,`, `;`, `:` or unopened `)` that ends a sentence left outside. In a kept link the text has 1 to 300 characters and no brackets, and the address has no spaces, at most 1,000 characters, and its parentheses written `%28` and `%29`, so each link reads back unambiguously; a longer address is not kept. A link whose text is only a citation's number, images, `mailto:` and other addresses still go, and a link to any other target is its text. The 2,400 characters count what shows (a link counts as its text); a cut falls in plain text at a word boundary or ends before a link that would not fit, never inside one, and nothing follows a cut paragraph. 404 when the variable is unset, the slug is not lower-case letters, digits and dashes, or the
folder has no such file. Like the photo, it is served on the tailnet only, with no other check.

*(w21)* `GET /people` is the People list (Notes on people): `{people: [...]}`, everyone met (the realm's people met,
The people met) and everyone noted, newest first by the later of their first meeting and their newest note, each
`{slug, name, kind, met, met_at, one_line, photo_url, notes, notes_count}`: `kind` `file` (in the people file), `met`
(a `met-` slug) or `noted` (only noted); `met` false and `met_at` null for someone noted but not met (the phone marks
them "Noted, not met"); `notes` all of them, newest first, as on a card. `GET /people/<slug>/notes` is every note of one
person, `{slug, name, notes, notes_count}`; 404 `{"reason": "unknown"}` for a slug no one has and with no notes. Both
take `?realm=` (default `personal`; another value is 400 `{"reason": "realm_invalid"}`), answer with `Cache-Control:
no-store`, and are 404 `{"reason": "off"}` with FAMILIAR_NOTES off. Served on the tailnet only, as the photo is.

*(Dec 6)* `GET /people/all` is the whole people file, for the phone's ALL RESEARCH list: `{people: [...]}`, each
`{group, person, photo_url}` with `person` and `photo_url` exactly as a `person` card carries them (no `notes`), and
`group` `speaker` (everyone the file does not list as an attendee or an agent: speakers, organisers, likely attendees),
`attendee` or `agent`: speakers first, then attendees (most have only a name and their site profile), then agents, each
by name. No people file: an empty list. `Cache-Control: no-store`, gzip when the client takes it, whatever
FAMILIAR_NOTES says. A server without the route answers 404, and the phone shows the people met alone. Served on the
tailnet only, as the photo is.

## Talk pages *(w14)*

**What a page is made from.** One attended-talk record (W14 Talks: `$FAMILIAR_HOME/personal/attended/<id>.json`),
read as plain JSON: `talk` `{title, track, stage, starts_at, ends_at, speakers [{slug, name, links}]}`, `arrived_at`,
`left_at`, `lines` `[{start, end, who, text}]` (`who` `stage`, `room` or `unknown`), `gaps` `[{start, end, why}]` (`why`
`not_there`, `not_recorded`, `left_out`) and `talk_cards` `[{at, question, lines [{agent, text}]}]` (only those from
while he was there; a card with no readable `at` is left out). A line that touches a stretch not heard (by its start
and end) and a talk card inside one never reach the request or the checks; a stretch whose start or end cannot be
read runs to the edge of the talk, and a time with no zone is the talk's. A page is owed
when the record is `finished`, `kept` is not `false`, the talk's `ends_at` has passed on the server's clock
(`FAMILIAR_CLOCK`) and no page was tried for its id. It covers from when he arrived, never before the talk began (the
stage only), to when he left; under 120 words heard is no page (`skipped`, `too_little_heard`). A speaker's links are
the record's, else the people file's for that slug.

**How a page is made.** One streamed Messages request (`FAMILIAR_PAGES_MODEL`, adaptive thinking, the effort): the
rules as the system prompt (`familiar.pages.RULES`), and in the user turn `<talk>` (the programme's entry, the
speakers as listed with their links, when it was heard), `<not_heard>`, `<transcript>` (`[mm:ss] STAGE|ROOM|?: text`,
from when he arrived) and `<agents_lines>` (the talk cards' question and the GregorOvich and Phosphor lines). The reply
is one JSON object: `five_lines`, `shape`, `claims`, `words`, `lines`, `room` (`about`, `asked`, `answer`),
`open_questions` (GregorOvich), `one_move_away` (Phosphor), `mentioned`, `check`. Fixed without asking: lists cut to
their limits, a `mentioned` link not among the speakers' links dropped, the shape's ends put on the transcript's. The
checks that stop a page: exactly five lines of 22 words or fewer; one to five claims, each body 60 words or fewer; at
most three lines as heard, each 25 words or fewer and found word for word in the stage's lines (in the unplaced lines
when no line is marked stage; never in the room's); a question's subject not quoted, its words as asked 45 or fewer
and found word for word in the transcript, its answer 60 or fewer; a shape of one to eight stretches from 00:00 to
the end with no hole or overlap, a `gap` over each stretch not heard of a minute or more; no stamp after the end or
inside a stretch not heard; the page 1,100 words or fewer. "Word for word" means whole words within one unbroken run
of lines of one kind (stage, room or unplaced), never inside a longer word, across a change of speaker or across a
stretch not heard. A reply that fails is asked once
more, with what failed; a second failure, or a record that cannot be read, is a page `failed` with its `problems`,
never made and never asked about again. The client makes one attempt per request (no retries of its own). A request
that fails in transit leaves the page `waiting`, tried again on a later pass at least 2 minutes on, under the ceiling,
3 tries in all (each a row), then `failed`. `page.json` says `composing` before the first request; one left
`composing` over 20 minutes (the server stopped mid-request) is tried once more. `composing` and the outcome are
written under the page's lock, and never over a page taken down meanwhile; `familiar pages make <id> --again` makes a
`failed`, `skipped` or `composing` page again by hand, keeping its token. `make` by hand keeps the maker's rules (the
talk ended on the clock, the record finished and not marked not his, no page yet) but not its ceiling. Every call is a row of
`$FAMILIAR_HOME/personal/pages/requests.jsonl` (`at`, `model`, `trigger` `page`, `record`, `attempt`, the four token
counts, `usd`, `latency_s`, `ok`, `problems`).

**The page.** `$FAMILIAR_HOME/personal/pages/<record id>/`: `page.json` (the state: `id`, `state` `composing`, `waiting`, `made`,
`failed`, `skipped` or `down`, `token`, `title`, `speakers`, `talk_ends_at`, `model`, `usd`, `attempts`, `made_at`, `written`,
`unsure`, `words`, `tries`, and as they happen `card_id`, `card_session`, `card_keys` (each `<session id>/<card id>`), `sent_at`, `first_sent_at`,
`carded_at` (the phone drew it), `put_at` (the first put on the host began), `url`, `shared_at`, `seen`, `changes`,
`seen_at`, `down_at`, `down_reason`), `source.json` (only what a page is made from: the talk, when he was there, the
lines and talk cards less every stretch not heard, the gaps, the speakers' links resolved; none of the record's keys,
ids or visits), `doc.json` (the model's JSON), `private.html` (his copy: the
page and what it was unsure of), `page.html` (the copy a reader gets, without that list) and `page.txt` (plain text,
for agents). One HTML file in the Datasheet look, its CSS and the subset JetBrains Mono inline, no script, no request
to any other site: the only addresses on it are the speakers' links, links the model was given, and its own `.txt`.
`noindex` and `no-referrer` meta; neutral preview tags (`A talk page`). The token is `secrets.token_urlsafe(16)`
(22 characters), kept for the page's life. The masthead names the talk, the speakers exactly as listed, when, where,
when it was heard (and "came in late"), and the reading time; the foot says "Seen by the speaker" (with the day and
the changes asked) or "Not yet seen by the speaker", who wrote it, and that it is fixed or taken down within the hour.

**Chatham House.** A talk under the conference's Chatham House rule (the Captain, Thu Dec 3, 12:06 AM)
gets a page that names no one: not the speaker, not anyone in the room or cited, and no affiliation. The attended
record's top-level `chatham` says so (W15 Rules' line, "The attended-talk record's chatham"); it fails closed (the
Captain, 1:36 AM; the Merge Captain, 12:32 AM): only `chatham: false` lets a page name its speaker. Under the rule
the rule covers every field of every form, through one normaliser (the Merge Captain, 2:45 AM): every text and every
name is read as its runs of letters, each folded (Unicode NFKD, accents dropped, the letters NFKD leaves whole made
plain: ø, ł, đ, æ, œ, ı, ß, ə and their like, and Cyrillic and Greek letters that look Latin read as those; invisible
format characters such as a soft hyphen or a zero-width space dropped, never a split, and a word holding one is also
read as its pieces; casefolded), with every other character (an apostrophe of any form, U+02BC and the okina
included, a quote, a bracket, a hyphen, a dot, an @) a split. A name's forms are its parts and every run of them
joined ("feifei", "obrien", "adalovelace"), from the programme's name, the people file's `name`, `docs_name` and
`sounds_like` and the record's `hidden`, less honorifics (Dr, PhD, Jr); a one-letter part only beside another. Every
word whose folded form is one, its plural ("the Lovelaces"), and two or three words side by side (only a space, a
hyphen or an apostrophe between), each of two letters or more, that together are one ("De Vries" for DeVries), is
withheld as "(name withheld)" from the title, track and stage and from every line and talk card (each read with its
HTML tags dropped and its entities decoded) before anything is asked. The check for a leak searches what a reader
can see of every form (an HTML page's text and content attributes, a JSON form's values) for the same words, read as
written and again with entities decoded and tags dropped (a person reads "Mc&nbsp;Coy" shown as written), and every
form as written for a link. A part that is a common word ("Will" of Will Price) is withheld everywhere, and a page
whose own words use it is not made (accepted, privacy first); the request lists no
speaker and adds the Chatham House rule; the masthead and the text say "Chatham House: no names"; there is no "speaker's own work"
and no `mentioned`; a reply naming the speaker or linking to them is asked again with where (never whom); a failed reply is never sent
back (the retry is the request again with what failed), and no problem line quotes it (they are kept in `page.json`
and `requests.jsonl`); and before a
page counts as made, every form (both HTML copies, the text, `page.json`, `doc.json`, `source.json`, the card and
the API's answer) is checked for a speaker's name or link, and the page is `failed` if one holds it. Any other talk
names its speakers as the programme lists them, and never anyone in the audience.

**The card.** With `FAMILIAR_PAGES=on`, each made page's card goes to a session he can see it in: personal (never
company), on the record, not stopping, with the phone attached; the newest such session at each pass, and any such
session as its phone starts or resumes. It is sent again, the same id, each time the phone resumes that session, and
into a later session with a new id, until the phone's `rendered` for one of its cards (a card is its session and its
id) arrives from the phone (a watching panel's does not count): then `carded_at`, and never again. Offers run one at a
time, and a card is written to `page.json` under the page's lock right before it is published, never for a page taken
down meanwhile. At most 4 new pages an hour. A rating on a page card is not the listener's, and the digest leaves page
cards out: `kind` `page`, `text` `Talk page ready: <title>, <speakers>.` (and `N
names to check before sharing.`), and `page`, as `GET /pages` lists it: `{id, state, title, speakers, read_url,
url, unsure, seen, made_at, shared_at, reason, problems}` (`read_url` `/pages/<token>` and `url` only while made;
`unsure` the number of names and terms to check). His copy marks each of those where the page's words hold it, the first
(or else the list) at `#unsure-1`.

**On the phone** (`ios/Familiar/PageKeys.swift`): a page card in full has READ and SHARE CODE directly under its words,
two keys of half the width, the accent on READ until he has opened his copy, then on SHARE CODE. READ opens `read_url`
in the Safari view. SHARE CODE posts `/pages/<id>/share` and shows the `url` it answers as a QR code over the whole
screen (WAITING holds its place meanwhile), at full brightness; but while `unsure` is above 0, he has not opened READ
and the page is not yet shared, it first opens his copy at `#unsure-1` with SHARE ANYWAY at the foot, and only that tap
shares (the Captain, Wed Dec 2, 11:54 PM). The address a share answers with is kept on the phone by page id: the code
shows at once when opened again (the server is still asked, to refresh it), and a page once shared is never reviewed
again; an answer `gone` drops it.

**Routes** (on the tailnet only, like the photo and the dossier; `Cache-Control: no-store`; 404 `{"reason": "off"}`
when off):

- `GET /pages`: `{"pages": [...]}`, each as above. `GET /pages/<token>`: his copy (`private.html`); `GET
  /pages/<token>.txt`: the text. 404 for a token that is not a made page.
- `POST /pages/<id>/share`: puts `page.html` and `page.txt` on the host, records `url`
  (`<FAMILIAR_PAGES_HOST>/t/<token>`) and `shared_at`, answers the page. Again is the same address. 409 `no_host`,
  `no_key` or `not_made`; 410 `gone` (taken down); 502 with the host's reason; 404 `unknown_page`.
- `POST /pages/<id>/seen` `{"changes": n}`: the seal says seen (today) with `n` changes; the files are made again
  and a shared page is put on the host again. 409 `not_made` for a page that is not made.
- `POST /pages/<id>/down` `{"reason"}`: off the host (whenever anything of it was put there, a share that failed
  halfway included) and `down` for good.

Each change to a page holds that page's lock (the server's threads and a `familiar pages` command alike) and reads
`page.json` afresh, so none writes back an older copy.

**Coming down by itself.** Each pass also takes down a made page whose record is now `kept: false` (`not_his`), and a
page the speaker has not seen once 14 days have passed since its talk ended on the server's clock (`expired`); `familiar
pages sweep` does the same by hand. The passes run while the server runs with pages made, whatever `FAMILIAR_PAGES`
says. The host keeps the same moment too: an unseen page is put with `X-Expires-At` (14 days after its talk ended),
so it comes down even when no server of ours is running; a page the speaker has seen is put with none, which clears
it.

**The host** (`cloudflare/pages/`, the Worker `familiar-pages` on `pages.example.org`; pages in one SQLite Durable
Object, `PageStore`). `GET`/`HEAD /t/<token>` and `/t/<token>.txt` serve a page; a token taken down answers 410 "This
page was taken down." for good; anything else, `/` included, answers 404 "No page here." and nothing is ever listed.
Every response carries `X-Robots-Tag: noindex, nofollow, noarchive`, `Referrer-Policy: no-referrer`,
`Cache-Control: no-store`, `X-Content-Type-Options: nosniff` and a CSP of `default-src 'none'` with inline style and
`data:` fonts and images. Admin, with `Authorization: Bearer <ADMIN_TOKEN>`: `PUT /admin/t/<token>` (HTML) and
`PUT /admin/t/<token>.txt` (at most 1 MB; 409 `gone` after a takedown; `X-Expires-At: <seconds since 1970>` sets
the token's last moment, no header clears it, anything else is 400 `bad_expiry`; past it, the first read takes the
page down for good and answers 410), `DELETE /admin/t/<token>`, `GET
/admin/t/<token>` (`{html, txt, gone, gone_at, expires_at}`); 401 without the key, 503 when the Worker has none.

*(w12)* `POST /sessions/<session_id>/stop` ends a session from the server (`familiar stop`, above; One session at a
time, in the rules). It is taken only from this machine: a request whose remote address is not `127.0.0.1` or `::1`,
or that carries `Origin`, `Forwarded` or `X-Forwarded-For` (a browser's page, or a proxy), is refused 403 (logged
`stop_refused`, with the remote address). It answers JSON `{ok, session_id, state, reason, producer, stopped_at}`
(`reason` `stopped from the server`), by the session's state:

| The session | What the server does | Answer |
|---|---|---|
| Live, its producer connected with `accepts_end` | keeps `end_asked`, sends `end`, waits up to 60 s for the session to end (the producer sends the rest and `stop`) | 200 `stopped` once its files are written, else 202 `ending` (asked; the phone is sending the rest) |
| Live, its producer connected without `accepts_end` (0.7) | finalizes it at once, as before: the producer is sent `stopped` `{session_id, reason}` | 200 `stopped` once its files are written, else 202 `stopping` after 60 s; both with `audio_left_on_phone: true` |
| Live, its producer away (within the grace period) | keeps `end_asked` | 202 `asked` (*(w12)* when it comes back, an app with `accepts_end` is sent `end` and sends the rest; the 0.7 app is told `stopped`, and what it had not sent stays on it) |
| Closed after the grace period or *(w12)* at the server's shutdown, or open only on disk (a crash) | seals it: keeps `end_asked`, appends an `end_asked` and a `stopped` event with reason `stopped from the server`, sets `stopped_at` and `spend` | 200 `sealed` |
| *(w12)* Not live here, but held open by another server on this machine (its `hold.lock` locked) | nothing | 409 `held` |
| Stopping, stopped by its phone, or sealed | nothing | 404 `stopping` or `stopped` (and its `stopped_at`) |
| Unknown | nothing | 404 `unknown` |

*(w14)* **The leave-behind.** Served on the tailnet only, like the photo and the dossier, never cached.

- `$FAMILIAR_HOME/personal/leave.json` (written by hand from Atin's own details; never in a repo) holds `contact`
  `{name, first, last, org, title, phones, emails, urls, signal}` (only `name` required; a string for a list counts as
  one item) and `event`, the head's label (`Summit`). It is read at each request. *(w13 My Card)* `signal`, optional:
  his Signal username, a `https://signal.me/...` (or `sgnl://`) link, or both as a list.
- `GET /leave` answers `{"contact": {...}, "event": "..."}`, every contact field present (strings trimmed, lists of
  non-empty strings; `first` and `last` default to the name split at its last space, so one word is a first name;
  *(w13 My Card)* `signal`, the username less a leading `@`, and `signal_link`, the link, each empty when not set);
  `event` is the file's, else `FAMILIAR_EVENT` less a leading `the `, else empty. 404 `{"reason": "no_contact"}` when
  the file is missing, unreadable or has no name.
- `POST /leave` `{"session_id": "<id>" | "latest" (the default: the newest live session, else the newest on disk),
  "with": "<a person's name>" (optional: sent only when he opened it from their card; it names them in the answer,
  whatever the model heard), "minutes": 1 to 30 (default 10), "tz": "<IANA zone>" (optional: the phone's; the head is
  on its clock; one the server does not know is ignored)}` answers `{session_id, head, body, line, with, began_at, at,
  model, usd, latency_s, reason}`; 404 `no_contact` when there is no card to leave (no call). On a live session the
  words still being transcribed become final lines first (the speech engine's `flush`, as going off the record cuts
  the stream, waiting at most 5 s), so a promise said as he taps is read. The window is the session's final transcript
  lines, person cards and typed lines in the `minutes` up to the request (a live session; on an ended one the lines up
  to its newest, with the cards and typed lines after it too), and never before the last `ai_in`: a pause ends a
  conversation, so the one before it is never offered as the one he is leaving. A line whose `audio_end` is at or
  before the last `ai_out`'s `samples` was said before that pause, whenever it was transcribed. Nothing said or typed
  off the record is in it, and nothing he said or typed to the app (W12 Help): no line `help.read` takes as his, no
  `say` with `to`, no line a label after it claimed (W12's desk, replayed over the lines heard on the session's clock
  and, in a desk of their own, over the lines typed on the clock they were typed by; on a live session its own desk's
  too, and every line it holds as not the room's), no line session.json's `afterglow_left_out` names, and no line a
  feedback item or a mark kept; a line W14 Day gave back to the room (a live session's) is read. A live session whose newest heard line is over 3 minutes
  before the request answers `nothing_heard` (no call): no goodbye is happening. One model request: the session agent's canon verbatim as the system
  prompt (Hearth's `build_request`), the leave frame (`<familiar_leave>`: who reads the line and when, find the latest
  conversation and leave out a talk and earlier ones, open with "we talked about" and the thing they will recognise as
  theirs in their own words, then each promise made aloud, "<first> will send ..." or "You'll send ...", neutral when
  who made it cannot be told, at most 30 words, nothing private and nothing said of someone absent, misheard names and
  terms spelt as meant), the people, what he typed, the `with` hint and the heard lines in the user turn. The reply is
  one JSON object `{"with", "began", "body"}`, read leniently (the last object with a `body` that is not empty, else the first). `head` is the label and
  the clock of the line the model named as the conversation's first (`began`, the first HH:MM:SS in it; of lines
  sharing that second, the earliest), else of the request (a live session, or an empty window) or the window's newest
  line, on `tz`'s clock, else that time's own: `Summit, Fri 6:40 PM`, the time alone without a label. `body` is kept to one line,
  without a head repeated (only the one the model was shown and the one the line takes: a time said in the
  conversation stays) or quotes that wrap it whole, and cut to its whole sentences (a stop, then a space, never after
  an abbreviation such as `Dr.` or an initial) within 40 words. `line` is `head: body`. With no body, `body` is empty, `line` is `head: ` (for
  him to type into) and `reason` says why: `nothing_heard` (under 15 words in the window; no call), `off_record` (the
  session is off the record: a live one by its own flag, any other by its events, so one that ended off is off; no
  call; the CLI the same. A live session's flag is checked again before the call, by the call's retry backoff and
  before the answer: going off the record while the line is written starts no request and returns no body or name), `no_conversation`, `late` (no reply in 30 s), `error`. Errors: 400
  `bad_request`, 404 `unknown_session`, 409 `busy` (one at a time), 429 `ceiling` with `retry_after` (seconds).
  Each call is a row of `$FAMILIAR_HOME/<realm>/leave/requests.jsonl` (a digest row's fields, `trigger` `leave`, and
  `session_id`, `latency_s`, `ok`, `reason`), never of the session's `requests.jsonl`. No word of the line is logged.
- `POST /leave/shown` `{"session_id" (or `latest`, as above), "line" (as shown), "composed" (the server's line, or
  empty), "with", "ref" (optional: one opening of the phone's sheet, 1 to 64 of `[A-Za-z0-9_-]`), "rev" (1 to
  1000000, required with a `ref`: the showing's number in that opening)}` appends `{at, line, composed, edited, with, ref, rev}` to the
  session's `leave.jsonl` and answers `{"ok": true, "at", "duplicate"}`; 400 `bad_request` (no id, an empty line, a bad
  ref, a bad rev, or a ref without one), 404 `unknown_session`, 409 `off_record` (the session is off the record: nothing is kept; on a live
  session the check and the write are one step, so a pause cannot land between them), 409 `stale` (a newer showing of
  that `ref` is kept: a late retry). A showing already kept (same `ref` and `rev`) is not written again (`duplicate`
  true). Rows of one `ref` are one card left: its newest showing stands. The phone sends it only on the record.

*(w13)* `GET /compare?session=<id>` returns the compare page (`familiar.compare`: where the model and Jev differed,
then each one's totals) of that session of this server, open or ended, in either realm, as one self-contained HTML
page made from its folder at each request. 404 with a plain sentence when `<id>` is not a session id of this server or
the session has no `decisions.jsonl`. Like the panel and the photo, it is served on the tailnet only, with no other
check.

## The conversation digest *(w18)*

Seat W18 Conversations, Fri Dec 4 (Atin, Dec 3: "helping me remember who I meet, and what we talk about, and
follow-up items"), in `familiar/conversations.py`, on with FAMILIAR_DIGEST (Process and configuration, above).

- **When.** Every FAMILIAR_DIGEST_EVERY minutes of wall time a session is open (90; from its start, then from when its
  last digest was written), and once when it has ended (his End, or sealed; never one the server closed after the grace period or at a
  shutdown, which reopens), read from its files within 3 hours of its end (a restarted server catches up; older
  sessions are left alone). Each digest reads what was heard after the last one, so nothing is read twice. An
  interval reads only lines heard 3 minutes ago or more by the wall clock, and only up to the first line whose audio
  is less than 132 s behind the newest audio any line was heard to (the review of 09a42f18): a label makes a line his
  to the app up to 120 s after it on the said clock (a feedback item's lines before it), and is transcribed within
  12 s more audio, however late its audio comes in (the phone's backlog after a dropout); audio arrives in order, so
  the label is in before the line is read. The rest is the next digest's. The End reads through the end.
- **Off the live loop.** The server's digest clock looks every 15 s and makes one request at a time on a thread of its
  own, which also writes the rows and `digest.md`; a card's `shown` row is written on a thread too, so the live loop
  never waits on `digest.jsonl`'s lock (the Merge Captain's review of 5c5b350d); the server's own shutdown waits up
  to 2 s for such a row still waiting on the lock, so a card shown is not offered again after a restart (its review
  of 61ecde94). It never touches a stop: an End is read from the session folder
  once it is written, so no stop, End or finalize waits for a digest. No request is made while any session of the
  realm is off the record. Every attempt is a `requests.jsonl` row (`ok` false for a failed one, its usage and price
  when the reply was paid for), and an interval's failed attempts add to its live session's spend. A failed request
  is logged and tried again after 5 minutes, at most 3 times at one cursor (a reply cut off at its token limit is
  given up at once: the same request would be cut off again); then a row says it was given up (`attempts`, `moved`).
  An End's moves past its end. An interval's keeps its cursor, and the next interval tries once more with what has
  been heard since; if that fails too, it moves past the stretch it read (`moved` true, logged `given_up`), so a
  stretch that cannot be written never costs more than 4 requests. A give-up whose row cannot be written is never
  tried again by that server. A digest written by hand beside the clock takes the next number under the file's lock,
  and the cursor (the latest `upto` of any row) never moves back.
- **What it reads.** The session's final transcript lines since the last digest, with the times of the no-AIs gaps and
  cards he left (nothing said off the record or in a gap was ever stored), and never his words to the app, the
  agent's own cards or his typed lines to the agent (`digest.session_entries`, as the day's digest reads them). Under
  40 words heard: no request, a row `skipped` `few_words` (an interval's keeps its `upto` where it was, so the next
  digest reads those words). A line heard under the Chatham House rule (`attended.nameless`, as `digest.told` reads
  it) reaches the model marked `[chatham]`, and every line does when that cannot be known; in a stretch that holds
  one, a person is kept only when their name was heard outside such lines, and a follow-up whose words were said
  only in them, or whose person was named only in them, is kept with no person. Not yet done (the Merge Captain's
  item 1 on 09a42f18, downgraded Dec 4 while no head marks a real Chatham House span): a name inside such a line's
  words reaches the model, and `about`, `what` and `quote` are not checked for it.
- **The request.** One Messages request (FAMILIAR_DIGEST_MODEL, Opus 5.5, at FAMILIAR_DIGEST_EFFORT, medium): the
  session's canon verbatim as the system prompt, one user turn with the frame `<familiar_conversations>`, the people
  file's speakers and organisers (a short line each) and attendees (names only), the session's last four
  conversations already written for continuity (`<earlier>`: their times and people only, as they read now; never
  what one was about, since the model's words may rest on a line that is his to the app now), and the lines with
  their local times. It answers JSON: the conversations in order,
  each `kind` (`conversation` or `talk`), `from`, `to`, `people` (`name` as heard, `said`, `listed`), `unnamed`,
  `about`, and `follow_ups` (`owner`: `atin`, `them`, `both` or `other`; `person`, `what`, `quote`). It is a
  `requests.jsonl` row (`trigger` and `step` `digest`; `card_id` its card), with the hour cache on its system prompt
  alone (the canon, which the ledger's Opus reads cache too; the user turn is never sent twice, so it has none).
  An interval digest's spend is added to its live session's (`status` `spend_usd`); an End's is only in the ended
  session's `requests.jsonl` (its `session.json` `spend` was written at the stop).
- **What is kept.** Each person is matched to the people file (`file`, `slug`, the file's name), `unsure` when the
  name was only inferred or matched loosely (a first name, a letter off, a `sounds_like`, another's listed name);
  Atin himself (FAMILIAR_SELF) is never a person. Each follow-up is `heard` when its quote is in the lines read, and
  shown `(unsure)` when not, or when whose it is could not be told (`unsure`: a first name two of its conversation's
  people share, which then has no `slug`). Written to `digest.jsonl` and `digest.md` (The session folder, above),
  with the lines it read (`read`).
- **Read back.** The rows stay as written; every reader takes each digest as it reads now (`conversations.views`):
  its stretch read again (since its `since`, through its `upto`) with today's Chatham House spans and today's claims
  of his words to the app. A line it read that is no longer read (his to the app since: a label or a feedback item
  that came in late, the phone's backlog after an End) takes out a conversation whose lines are all such, and from one
  holding some its `about`, the people no longer named in what is read, and the follow-ups whose words are no longer
  heard; a follow-up whose words were heard and are not now goes wherever it stood. The card's text and MORE are
  written again from what stands (none: no card, and digest.md says it was taken out). MORE, the next request's
  `<earlier>`, digest.md, `familiar conversations`, `familiar promises` and `familiar met` all read it so. A card
  already on the phone cannot be taken back.
- **The card.** One card of kind `remember`, id `digest-<session>-<n>`, text under 40 words (how many conversations
  and talks, their span, with whom (never a talk's speaker), then the follow-ups by first name: as many names and
  follow-ups as fit, a name first when they tie), and
  `conversations` `{session_id, n, reason, from, to, count, follow_ups}`, written from the digest as it reads at its
  first send to a session. *(Dec 5)* When its span ended on an earlier local day than that send and at least 4 hours
  before it, the text opens with when (a time before 4 AM counts as the evening before: the day of a time is its date
  4 hours back; `Last night: ` when the span ended after 6 PM or before 4 AM of the day before, else `Yesterday: `, else
  the weekday, `Thursday: `), those words counted in the 40; MORE's first line opens `Last night, ` etc. the same way
  at each tap (a highlights-only one reads `Last night's highlights.`); a card sent the same day, or minutes after the
  span ended, reads as before. Its MORE is the whole digest, a paragraph a conversation with each follow-up, written from
  the digest's rows as they read at each tap (Read back, above), with no model asked; nothing is kept in
  `more.jsonl`. A rating on it never reaches the room's listener. It shows in the newest live session of its realm
  once that session has been on the record with its phone attached for 5 s: an interval's mostly in its own session
  (in the newest one of the realm, which during another session's grace period can be that one), an End's at the
  next Start. Either is offered only within 24 hours of its writing, on a server that stays up as after a restart;
  then it stays in the files only. It is held for the phone and sent again on each attach, under the same id, until
  the phone reports it `rendered`, as a night card is, and never while he is off the record. The clock lets go of a
  session as it ends.
- **By hand.** `familiar conversations [<session>|latest]` prints `digest.md` (`--json`: the rows as they read now);
  `--write` writes one digest now of what was heard since the last (`reason` `hand`, a model request with
  FAMILIAR_DIGEST_*).

## Night cards *(w14)*

Seat W14 Night, Wed Dec 2 (Atin, 10:38 PM, on Phosphor's ideas: "Ten, totally agree, love it"; "15. Yes"). Two cards
Phosphor writes from what GregorOvich heard, each at most once a day, personal sessions only (a company session is
never read and never shown one), in `familiar/night.py`:

- **The Undertow** (idea 15), card kind `undertow`: at dinner, the idea several separate people circled that day
  without naming it, and the word the room keeps reaching for. Its card also carries `undertow` `{day, written_at,
  idea, word}`.
- **The Morning Star** (idea 10), card kind `morning_star`: each night, three vectors for the next day: a door from
  yesterday still open (`door`), the talk that answers something he asked (`talk`), the person nobody introduced him
  to (`person`). The day's first Threshold card carries it (seat W14 Day: its `day.morning_star`, the record as read);
  only when no card has carried it 120 s after his morning does it show on its own, its card carrying `morning_star`
  `{for, from, written_at, vectors}`. His morning is the first Start or resume from 04:00 local on the day it is for,
  so a session left open (or paused) overnight gets it when he picks the phone up; in a session on the record all
  night with its socket never dropped (no resume), it is the first line heard from 04:00 (he is up and talking). A
  Threshold counts a `morning_star` card that day as carried.
- Both are Phosphor's cards, never the room listener's: a react on one is recorded but never reaches the listener's
  next request, and the digest never lists one as the agent's own card (`protocol.NIGHT_KINDS`).

Settings (each unset in code; the deploy's defaults turn both on):

| Variable | Default | Meaning |
|---|---|---|
| `FAMILIAR_UNDERTOW_AT` | unset (off) | `HH:MM`, local: from then on that day the server writes the day's Undertow, once the day's personal sessions hold at least 1,500 words heard (looked at once a minute until they do). `off` or unset: never by itself. The deploy's default is `18:00` |
| `FAMILIAR_MORNING_STAR_AT` | unset (off) | `HH:MM`, local: from then on that day the server writes that day's Morning Star from the day before's personal sessions (at least 300 words heard). `off` or unset: never by itself. The deploy's default is `03:00` |
| `FAMILIAR_NIGHT_MODEL`, `FAMILIAR_NIGHT_EFFORT` | `claude-opus-5-5`, `high` | The model that writes both |
| `FAMILIAR_CLOCK` | unset (the real clock) | The server's clock for timed cards, read as the app's key is: ISO 8601 with its offset, or unix seconds, the clock at the process's start, moving on in real time (`familiar/clock.py`, shared with W14 Day and W14 Talks). It decides when timed cards fall due and which day it is for them; every time written stays the real one. A value that cannot be read stops `serve` at start, as does a night setting that is not `HH:MM` or `off` |

- **The request.** One Messages request per card: the system prompt is Phosphor's canon (FAMILIAR_CANON_PHOSPHOR)
  verbatim (GregorOvich's, logged `night.canon_fallback`, when that file is missing); the user turn is the card's frame
  (`<familiar_undertow>` or `<familiar_morning_star>`) and what was heard that day as the digest renders sessions
  (`digest.sessions_block`). A day is read by when each line was heard (`emitted_at`; a typed line's `at`), from every
  personal session with anything on that day: that day's folders and earlier ones still running into it (up to 7
  days back), since a session left open overnight keeps the folder of its start. The words counted, the lines sent and
  the people carded are that day's only. His words to the app are never sent: `digest.session_rows` (which the
  digest shares) leaves out every line W14 Leave's `leave.app_lines` finds his (W12's desk replayed on the session's
  clock): a keyed line ("App question: ...", "Feedback item ...") and a line a label after it claimed ("How do I
  change the voice?", then "App question."), and every line a feedback item or a mark kept, but never a line "My day."
  gave back (session.json `given_back`); a typed line goes the same way (`to` `app`, or one a later typed label
  claimed). Nothing inside a no-AIs gap (W15 Rules' `familiar.rules`, when here) reaches
  either card: its lines are left out of what is sent, counted and carded; both frames say a `[chatham]` line is used
  without naming anyone from it. The Morning Star's turn adds, after the sessions, what he kept of the day before's
  conversations (`<kept_afterglows>`, from `familiar.afterglow.kept` when seat W14 Afterglow's module is here), who
  was carded that day (`<carded_yesterday>`), everyone in FAMILIAR_PEOPLE with their `one_line` (an attendee with
  their profile's line) (`<people>`), and the day's schedule (`<schedule>`: the programme with his picks marked, from
  `familiar.myday` when seat W14 Day's module is here, else the people file's talks that day). The reply is one JSON
  object, read leniently: the Undertow's `{idea, word, text}` or NOTHING (written as `nothing: true`, never shown, never
  asked again that day); the Morning Star's `{door, talk, person, text}`, a vector with nothing honest to say null
  (left out), none at all being a failed write. Each request is a row of `$FAMILIAR_HOME/personal/night/requests.jsonl`
  in a digest row's shape, with `trigger` (`undertow` or `morning_star`), `day`, `ok` and `latency_s`.
- **The files**, written whole (aside, then renamed): `$FAMILIAR_HOME/personal/undertow/<day>.json` `{day, written_at,
  agent: "phosphor", model, usd, idea, word, text}` (or `nothing: true` and `text` null), and
  `$FAMILIAR_HOME/personal/morning-star/<for>.json` `{for, from, written_at, agent, model, usd, text, vectors: [{kind:
  door|talk|person, text}]}`, `for` the local date it is for. A card's `text` is under 40 words (a longer one keeps its
  whole sentences that fit); a vector at most 60. Read through `night.undertow(day)` and `night.morning_star(day)`.
- **The night clock.** `serve` (not `--stub`) looks every 5 s. Writing: no request while he is off the record (SPEC:
  none is made while out): in any live personal session, or in one the server closed because its phone stayed away
  past the grace while he was out (`stopped` `producer never returned`, its last `ai_out`/`ai_in` an `ai_out`), which
  a resume brings back still out, unless a personal session begun after it is live; it waits, uncounted, and is made
  at the first look once he is back. At most one request at a time, each on a daemon thread (a stopping server never waits for it); one that fails (the request, its reply, or writing the file)
  is tried again after 10 minutes, three times a day at most (a restart forgets the count); too little heard is looked
  at again a minute later for the Undertow and 10 minutes later for the Morning Star, and logged once until it
  changes. A reply that comes after one was written by hand that day is not written (`superseded`).
  Showing: a written card for the clock's today shows only in the newest live personal session (the one on his
  phone; an older one still open, such as an ended engine uploading what it recorded offline, is never chosen), once
  it is on the record with its producer attached: the Undertow once it has been so for 10 s, the Morning Star 120 s
  into his morning (above). It goes to the producer (the phone) first, then the viewers, and each send is looked at
  again under the session's publishing lock right before it, so a card never goes out to the phone after Off the
  record (one queued behind a slow send, or behind a slow web panel). A card's id is the record's
  (`<kind>-<day>-<hash of written_at>`), the same on every try, in every session and after a restart; the app shows
  an id once. A card counts as shown only once the producer reports it `rendered` (a viewer's render never counts):
  a row `{kind, written_at, card_id, session, at}` of `$FAMILIAR_HOME/personal/night/shown.jsonl`. Until then it is
  pending: a send not taken (Off the record meanwhile, a newer session, a failed socket), or taken and never drawn (a
  socket that died unseen; an engine he Ended offline, uploading, whose messages never reach his screen), goes again
  with the same id, never twice to the producer attached: held for the producer as every card is (W14 Talks'
  `held_cards`), so a resume of the same session sends it again at once (never while he is off the record: it waits
  for `ai_in`), and the clock sends it in a newer session (a Start), after a restart, or once the hold has lapsed;
  stored in cards.jsonl once per session. His morning's 04:00 is `clock.morning(day)`, shared with W14 Day's
  Threshold. A record shows once: a row of shown.jsonl, or (the Morning Star) a Threshold card that day whose
  `day.morning_star` carries it, by `written_at`, whichever session folder holds it. Off the record nothing shows;
  it waits for `ai_in`. Logs are JSON lines `night.*` on the server's stderr (`clock`, `held`, `writing`, `written`,
  `superseded`, `not_enough`, `failed`, `empty`, `not_taken`, `sent`, `shown`, `error`).
- **By hand:** `familiar night undertow [--day D]` (default today) and `familiar night morning-star [--day D]`
  (default the next morning: today before noon, else tomorrow) write one now from whatever was heard (any amount),
  print it as one JSON line with `written` (its path), and exit 0; the running server shows it at its next look (or at
  the next Start that day). One already written is refused (exit 2) unless `--again`, which writes it anew, and the new
  one shows once more. `--print` makes the request and prints the card without writing it. `familiar night status
  [--day D]` prints the settings, the model, the canon, and the day's Undertow and that day's and the next day's
  Morning Star with the ids of the cards that showed them. On the deploy each setting it reads and the shell lacks
  (FAMILIAR_HOME, FAMILIAR_PEOPLE, FAMILIAR_EVENT, the canons, the key file, the night model) is the server's: the
  deploy's deploy.json (`home`, then `env`), else serve.sh's default. A Morning Star with no people file at all is
  refused (exit 2), since it would stand without its people and schedule and the clock would not write a proper one.
  On Atlas: `cd ~/familiar/current && uv run --frozen familiar night undertow`.

## The lens (G2) *(w2)*

- An Even Hub plugin in `g2/`, in the shape of the `minimal` template (Vite, TypeScript): `package.json`,
  `package-lock.json`, `app.json`, `index.html`, `src/main.ts` (the SDK bridge), `src/lens.ts` (the core). Every
  dependency is pinned to an exact version; `@evenrealities/even_hub_sdk` and `@evenrealities/pretext` are
  dependencies. `npm ci && npm run build` type-checks `src/`, builds the plugin into `dist/`, and builds the core into
  `dist/lens.mjs`, an ES module that uses neither the SDK nor the DOM.
- `startLens(bridge, {server, session = "latest", acceptedMs = 2000, retryMs = 2000, log})` returns
  `{stop(), size()}` and uses the global `WebSocket`. *(g2 pager)* The bridge has `show({kind, id, body, footer})` and
  `onInput(fn)`, which returns an unsubscribe; `fn` receives `click`, `double_click`, `swipe_up` (the SDK's
  `SCROLL_TOP_EVENT`) or `swipe_down` (`SCROLL_BOTTOM_EVENT`); a bare `swipe` acts as `swipe_down`. `kind` is `card`,
  `person`, `proposal`, `accepted`, `off` or *(g2 pager)* `idle`, and `id` is null for `off` and `idle`. The core
  calls `show` only when the view changes, and once at start (the idle view); it never clears: the lens is never
  blank. (`cardMs` and `clear()` are gone with the pager.)
- Layout: the body has at most 7 lines. Each line fits 560 px (`measureTextWrap(line, 560).lineCount === 1`). Text
  wraps greedily by words, each paragraph starts a new line, and a word wider than a line is split by code points.
  When the text is longer, the 7th line drops words from its end until it fits with `...` appended. The footer is one
  line.
- Views: a card shows its text, footer its kind in capitals. *(g2 pager)* A card's or person card's footer adds its
  place in the session's feed, numbered oldest first (the session's first card is 1, the newest `n/n`; a number is
  never reused, so a card keeps it as the feed grows), and `KEPT` once kept: `COMMENT · 3/12`, `PERSON · 12/12 ·
  KEPT`. A person card shows the name, *(w6)* the speaking line
  (below, by the clock as the card arrives) when there is one, `one_line`, and `Ask: <openers[0]>`, footer `PERSON`. *(w12)* Both as plain text: a Markdown link `[name](url)` in them shows as its name. A proposal shows its text, footer `CLICK: SPEAK · SWIPE: DISMISS`. Accepted
  shows the same body, footer `ACCEPTED`. Off shows `OFF THE RECORD`, footer `NOTHING IS RECORDED`. *(g2 pager)* Idle shows an empty
  body (the plugin writes a single space, never an empty container), footer `FAMILIAR · LISTENING` while the session
  is known and not stopped, else `FAMILIAR · NO SESSION` (before any `status`, and after `stopped`).
- *(g2 pager)* **The feed.** Every card and person card of the session goes into the lens's feed, in the order it
  arrives, and stays: no dwell, nothing leaves it (no event removes a card; a dismiss closes only a proposal). The feed
  holds the newest `MAX_REMEMBERED` (512) cards; the oldest go first. A card arriving moves the lens to it, the newest.
  A card whose `replaces` names a card in the feed takes that card's place, number and `KEPT` mark, and the lens stays
  where it is (it shows the new card if it was on the old one); a `replaces` naming anything else (a `listener` id) is
  a new card. A `react` event `keep` from any client (this lens's own, the phone's, in a replay too) marks its card
  (either id of a replaced pair) `KEPT`.
- One view at a time, in priority order: idle `NO SESSION` once `stopped`; off; accepted, for `acceptedMs` after the
  `speak` of the shown proposal; the open proposal, until its `proposal_closed` or `expires_at`; the feed's card at the
  lens's place; else idle. A proposal lies over the feed and leaves it as it was: a card that arrives under a proposal
  joins the feed and moves the lens's place to it, and shows when the proposal leaves. `ai_out` (the event, or
  `status.ai_out`) ends the open proposal and the accepted view, nothing else shows while off, and `ai_in` returns to
  the feed where it was; a card that arrived while off (words said on the record, transcribed after the tap) moved the
  lens's place to it, so `ai_in` lands on the newest card. `stopped` ends them too and shows idle `NO SESSION`. A
  `reconnect` event the lens receives after `stopped` (a session the server closed, at a deploy or past its phone's
  grace, reopened by its phone), sent live or in a replay, makes the session live again: the feed returns at the
  newest card. The lens watches `latest`, so the server moves it onto a session its phone reopens (`watch`, viewer
  reattach); a viewer of one session by its id is not moved and is sent nothing of its reopening.
- Input: *(g2 pager)* on a card, `swipe_down` shows the older card and `swipe_up` the newer, holding at either end,
  and sends nothing; a click sends `react` keep via `g2` and the card stays, marked `KEPT` once the react is sent; a
  click on a kept card sends nothing. A click on a proposal sends keep via `g2`; it shows as accepted only when its
  `speak` arrives. Any swipe on a proposal sends dismiss via `g2` and the feed returns; on the accepted view a swipe
  ends it without a react. Off and idle take no gesture. A double-click sends nothing (the plugin calls
  `shutDownPageContainer(1)`). The lens sends only `watch` and `react`, and never voices. The plugin drops a click or
  swipe made while the glasses have not yet acknowledged the view asked for, except a swipe from one feed page (card,
  person card or idle) to another, which only moves the pager.
- Link: on every reconnect the lens re-sends its own `watch` target, retrying at most `retryMs` apart. Everything up
  to the next `status` (and after any `started` event) is a replay: each message is applied once, keyed by type and
  id, then drawn once. A `status.session_id` the lens isn't on starts it fresh.
- Proven by `g2/probe/pager.mjs` (after `npm run build`: `node probe/pager.mjs`), a fake socket and a recording
  bridge. Not checked by machine (the real glasses): the font's `·` and `...`, flicker and Bluetooth update rate, how the
  touchpad and ring map to gestures, the `app.json` whitelist string for `wss` on port 8795 (first guess
  `https://atlas.example.ts.net:8795`), and whether the plugin survives a locked phone.

## The iPhone app *(w2)*

Familiar's own iPhone app, in `ios/` (XcodeGen: `ios/project.yml` is tracked, the `.xcodeproj` is generated and
ignored). It reproduces `prototype/index.html`. It is the session's producer: it captures, keeps the whole recording on
the phone, streams it, shows the session and voices `speak`.

- Bundle id `com.gregorovich.familiar`; display name Familiar; iOS 26.0 and later; Swift 6. Background mode `audio`.
- **Never in iCloud Backup.** The app's whole data folder (`Library/Application Support/Familiar`: sessions, audio, cards, notes) is excluded from iCloud Backup (`isExcludedFromBackup`, set at launch, after `FAMILIAR_RESET` and at a Start): room audio and session data go only to our own nodes.
- Targets: `Familiar` (the app) and `FamiliarChecks` (a UI-testing bundle whose sources are `../checks/ios/`, owned by
  the lead like the rest of `checks/`). Scheme `Familiar` tests `FamiliarChecks`.
- Builds and simulators run on Atlas (Xcode 26.6, iOS 26.5 runtime). `checks/ios.py` holds the lead's harness: copy
  the tree to Atlas, `xcodegen generate`, `build-for-testing` with derived data kept per caller, a fresh simulator per
  run (created, booted, deleted), at most two builds at once. Every A check fails by 270 s, the cold build included;
  derived data is kept per caller in two workspaces. *(w11)* The fresh simulator is a clone of one shut-down template,
  `familiar-template-<key> Slim` (`newsim slim` with `checks/ios-sim-profile.json`, booted once until settled), never
  a first boot; the template never runs the app, and a run makes it, outside the deadline, when its key changes
  (device type, runtime, CoreSimulator, the profile). The probes clone the same template.
- **The phone's recording comes first.** Every sample the input delivers is appended to the app's local file before it
  is sent: `Library/Application Support/Familiar/sessions/<session_id>/audio.pcm` (s16le mono 16 kHz) beside
  `session.json` (`session_id`, `server`, `realm`, `mode`, `started_at`, `samples_written`, `samples_acked`). After a
  dropout the app resumes the session and re-sends from the server's `next_sample` out of that file (the same Start:
  the app never stopped running). *(w12)* **A launch never turns the mic on** (the Captain, Dec 3: "I hear nothing
  until he presses Start"). A session the app was killed in is shown on the next launch, whatever the launch
  environment (`FAMILIAR_AUTOSTART` starts no new session while one is unfinished), on its own screen: SESSION LEFT
  OPEN, NOTHING IS RECORDING, when it began (`leftopen.since`), its seconds on the phone (`leftopen.recorded`) and not
  yet sent (`leftopen.unsent`), and two keys. RESUME (`session.resume`) goes on with the same session as the earlier
  launch did: the input opens, the file is re-sent past the server's `next_sample`, and a file input carries on at its
  real-time position (nothing once that is past its end). END (`session.end`) keeps its End at the samples on the
  phone and finishes it in the background, the input never opened. *(w10)* One whose End was kept before the kill
  finishes in the background (see `session.end`) and holds up neither the start screen nor `FAMILIAR_AUTOSTART`.
- *(w12)* **One recorder at most** (Dec 3: an End and a Start made offline a moment apart left two sessions, and the
  second recorded until the app was ended from Atlas). Every engine still recording is held in one list for the whole
  process, and never two on one session's recording. A Start ends any engine still recording before its own begins.
  End (`session.end`) ends the screen's session and every other engine still recording, and works with no session on
  screen. One the screen does not show is named on the start screen (`session.unseen`, with its own End,
  `session.unseen.end`) and on the live screen (ANOTHER SESSION IS ALSO RECORDING · END ENDS IT TOO), looked for at
  launch and each time the app comes to the foreground. Start is ignored for one second after a session leaves the
  screen (dimmed; `session.start`'s value counts the taps ignored). The live screen's state line says when its
  session began on the phone: SINCE 11:33 PM, or SINCE WED 11:33 PM from the next day (`session.since`). A typed
  `say` is queued after the audio recorded before it (it was queued ahead of all audio, so it went out before the
  minutes recorded offline); while a relaunch holds its audio in memory (after RESUME, until the server's first
  `status` settles the gate, or 30 s), the line waits among that audio as a tap does and is queued after it (review of
  025c6ec, Fable F2). A `stopped` whose `session_id` is not the engine's own is ignored. The `start` carries
  `began_at`, the phone's own Start time (`session.json` `started_at`). *(w13)* In 0.8 the stage's lines show only on
  the listening page, so the warning moved (W12 Settings' spec 94c09bd): the start screen's strip, white, pinned at the
  stage's foot over the feed, above the CHAT band and under any ask or UNDO, ANOTHER SESSION IS RECORDING, its END
  ending the other session only; ALSO ENDS THE OTHER SESSION in the Menu under END SESSION (that room kept empty
  otherwise); `2 SESSIONS · CLOSE` in the accent in a card's page bar, before every other reading. SINCE stays among
  the listening page's lines and stands in the Menu's header (`MENU · SINCE 11:33 PM`). A typed question (0.8's
  `say` with its `ref`) follows the same order: after the audio before it, and among held audio until the gate
  settles; sent again on a new link, it goes at the barrier it was first queued at, after the audio before it (a
  new link may resend from an earlier sample: `resumed`'s `next_sample`, `need`), so at once when the server already
  has that audio; the server never asks a ref twice.
- *(w16)* **On a slow link.** Every hello asks for `codec` `opus` where the phone has an Opus encoder (AudioToolbox,
  24 kbit/s, 20 ms packets). A link answered `opus` sends each frame encoded as it goes, up to 1 s a frame (a
  backlog costs about 5% over the codec's rate, a live frame of 0.1 s about 25%); the file stays PCM, and a frame that
  will not encode ends the link and the engine asks for PCM from then on. So does a frame the server cannot read: its
  `error` (`bad_message`) carries `audio: true` (the server logs `audio_refused`), and resending the same bytes would
  be refused every round. Any other link sends PCM. On a live link,
  while 5 s or more recorded is not yet acked, the state line reads `12 S BEHIND` (`1:17 BEHIND` past a minute,
  `10 M BEHIND` from ten) in the accent in place of RECORDING (HOLDING, CONNECTING, NOT HEARING and PAUSED come
  first), and keeps it until 1 s or less is unacked; `AppModel.behind` holds the whole seconds, and End and Start
  clear them. A start's hello waits for the input to open, at most 3 s, so its `input` names the route as
  recording sees it (on Dec 3 the worn mic was sent as `builtin`, read before the session was set for recording).
- *(w16)* **An input that stops.** On Dec 3 at 10:14:50, on cellular, the phone's input stopped and nothing opened
  it again: the state line still said RECORDING, each reconnect had nothing new to send, and with no audio running iOS
  suspended the app in the background, so the link dropped and stayed down. The audio system stops an input without
  closing it (a call, Siri, another app's audio, a route it loses). Now an interruption reads NOT HEARING at once and
  its end opens the input again, as do a reset of the audio system and the app coming to the front with a silent
  input; and an input that delivers nothing for 3 s while it should (on or off the record; a file input past its end
  is silent by design) is opened again, the wait doubling up to 48 s while reopening brings nothing back. The watch
  stays armed through an interruption (iOS promises no end for every began; a reopen during a call only fails and is
  tried again), a reopen that did not open is tried again the same way, and a chunk captured after the began ends NOT
  HEARING. A reopen that fails is the watch's alone while interrupted, and its wait stops at 12 s then (an input that
  never opened counts from the began); otherwise it gets three quick tries (0.5, 1 and 2 s) first, and an
  interruption's end starts the backoff again, so the input is back within seconds of a call's end even when its
  audio takes a moment to come free. A reopen
  keeps the audio session active (it is deactivated only when the input closes for good), since a session deactivated
  in the background may not record again there. The phone's log names each: `input: interruption began`,
  `input: reopen N (why)`.
- *(T4, the code audit of Dec 3)* **The dead man.** The watch above runs only while the app runs, and iOS suspends an
  app whose audio stopped, so a phone gone deaf in his pocket said nothing until he opened it. Each chunk the screen's
  session captures, on or off the record, sets the local notifications (`DeadMan`, through `AskAlerts`) ahead, at most
  once every 10 s, replacing those pending and taking away any already shown. *(Saturday lost audio)* One rung at 45 s
  (identifier `familiar.dead_man`), then 2, 5, 15, 30 and 60 minutes (`familiar.dead_man.1` to `.5`), one thread: on
  Sat Dec 5 the phone's battery ran out and it was back on 79 s later, but the one notice came due while
  it was off and nothing restarts an app after a restart, so 1 h 51 min went unheard with the phone on. While audio
  arrives none comes; once it stops, iOS shows "Familiar stopped hearing" / "Open it to resume." (later rungs: "Nothing
  heard for 5 minutes. Open it to resume."; the default sound, `.timeSensitive` where allowed) even with the app
  suspended, killed or the phone restarted. A tap only opens the app (its
  return to the front opens a silent input again; after a kill, RESUME). It goes at End, when the session stops, and
  at the start screen; in front it waits in the list, as the state line already reads NOT HEARING. His Focus must
  allow Familiar's notifications. The input also asks `setPrefersNoInterruptionsFromSystemAlerts(true)`, so a ringing
  call does not interrupt it; only one he answers does.
- *(battery warning, the Captain, Dec 11)* **The battery.** Sat Dec 5 the phone's battery ran out 7 min 35 s into a
  session, and the phone went off with the recording. A session that starts with the battery at 10%
  or lower and not charging posts one local notification at once (`BatteryWarning`, identifier `familiar.battery`,
  through `AskAlerts.postBattery`): "Battery 8%" / "Plug in, or recording stops with the phone." (the default sound,
  `.timeSensitive` where allowed). While it records, the battery is read with the dead man's beat (at most once every
  10 s, locked too) and the notice comes when it reaches 10% and again at 5%, each once until the phone charges, or
  reads 6 points or more above a mark (a charge no reading saw; a one-point wobble, 10, 11, 10, or a 5% step, 10, 15,
  10, re-arms nothing); a Start begins anew. In front it shows as a banner with its sound, since no line on the screen
  says it. An unknown level (the simulator) says nothing. Phone only: nothing reaches the server.
- *(w16)* **A link that does not open.** On Dec 3 at 9:54 AM on cellular the phone's Start reached `started` 30.7 s
  later (0.2 and 0.7 s on Wi-Fi that morning; nothing reached the server in between). A link whose WebSocket has not
  opened (TCP, TLS, the upgrade) and has had no answer in 5 s is given up for a fresh one, the wait doubling while
  links do not open, up to 40 s. Every hello carries `link` (an older server ignores it): `since_start_ms` (a `start`:
  the engine's start to this hello), `attempt_ms` (this link's try to this hello) and `tries`, the links given up or
  failed before it opened (at most 8: `why`, `stuck_in` (`dns`, `tcp`, `tls` or `upgrade`), `ms`, `dns_ms`,
  `tcp_ms`, `tls_ms`, `upgrade_ms`). The server logs it as `producer_link`, with `start_after_s` (the start's
  `began_at` to its arrival), and refuses nothing over it.
- Defaults (Atin, 2026-11-18): realm personal, agent GregorOvich, canon "Knows you" (private), mode talk. A company
  session records nothing until the consent tap. *(w5)* (Atin, Nov 30, items 1 to 3) The start screen offers the agent
  and one large Start, nothing else: no realm and no mode choice, and "Knows you" is plain text. A session is personal
  unless FAMILIAR_REALM says `company` (the consent flow stays reachable that way) and **casual** unless FAMILIAR_MODE
  says `talk`; the live screen has no mode keys either.
- *(w5)* **The live screen** (Atin, Nov 30, items 4 to 7), top to bottom, every band of fixed height so nothing moves:
  the state line (`record.state`: quiet with a live square on the record; the whole line in the accent, with how long,
  off the record, when the screen is also framed in the accent; *(w7)* in stripes, below), with the thinking mark and
  the clock (*(w7)* the day's recording time in its place, below); what it hears
  (the last three transcript lines, newest last and largest; before the first line, what to say; *(w6)* while the
  phone's own words hold anything, they take the newest slot and the last two lines sit above them); the stage, where
  proposals surface at the top and cards below them, never overlapping each other or what it hears (a stack too tall
  for its space keeps the newest card whole); the resting strip; typing; the record switch
  (RECORD ON / OFF, showing the state, never the action; *(w6)* the record key, below), Log (the whole transcript), Tech (the technical view) and
  End. The technical view covers the stage only: each listener request from the server's `listener` messages, newest
  first (start, thinking, outcome with its reason or what it made, each model call with latency and cost), the
  session's spend, the link and the session, and the last few messages from the server. A server that sends no
  `listener` leaves it saying so.
- *(w13)* **The live screen of 0.8** (W12 Settings' spec, `docs/research/w12-settings.md` on `w12/settings-spec`, built
  one to one; it supersedes the w5 to w7 bullets where they differ, each marked). Bands, top to bottom: the top line
  (40), what it hears (116), the stage (the feed), CHAT (62). **The top line:** the Menu key at the left (`menu.open`),
  the thinking mark beside it with STOP in its place while a line is said, the recording key centred on the screen (a
  red circle flashing on a 1.2 s cycle, steady under Reduce Motion and FAMILIAR_STILL; off the record the pause mark on
  black; `record.toggle`, its touch area 72 x 40 and free of any guard), and at the right one word (`record.state`: RECORDING; in the accent NOT HEARING, HOLDING,
  CONNECTING, ENDING; PAUSED on a black plate) and the day's time (`record.time`; *(w16, F65)* this session's, below).
  *(w16, F64)* Between STOP's place (56 pt since, the thinking mark its squares alone) and the recording key, the round
  trip (`link.trip`, below). ON THE RECORD and its square, the
  strip of tiles, REST, the swipe, the typing row and the key row (RECORD, LOG, TECH, END) are gone. **The Menu**
  (since Dec 3, 8:35 AM a sheet over the whole screen; before, a drawer over the stage) holds four settings kept on the
  phone (`UserDefaults`; Cards VERTICAL or SIDEWAYS, Words as
  you speak ON or OFF, Screen AUTO-LOCK or STAYS ON, Spoken lines ASK FIRST or NEVER, the last the session's mode,
  sent with `mode`; *(w20)* now the conversation's lever, sent as `prefs` `spoken` and never as a mode: the Mixer,
  below), rows that open Transcript (0.6's Log) and Tech in its place (with `← MENU`), END
  SESSION (one tap, no confirm), and a last line (`FAMILIAR 0.8 (1) · GREGOROVICH`, `ATLAS :8795 · LINK LIVE`).
  **The Menu's sheet** (Atin, Dec 3, 8:35 AM: "The menu should be full screen ... it should slide down quickly and
  elegantly. it shouldn't have the text showing up on top"; spec 731fcb0): opaque, it covers the top line, what it
  hears, the feed and CHAT, all out of the tree and untouchable while it rests; it comes down from the top in 0.25 s
  on a spring with no bounce and goes up in 0.2 s (a 0.15 s fade under Reduce Motion, at once under FAMILIAR_STILL);
  ✕ CLOSE or a drag up closes it (past 80 pt or a flick; anywhere on the Menu, on the bar only over Transcript and
  Tech). Its bar is a card page's, 56 pt: ✕ CLOSE (`drawer.close`, 118 x 40) where the menu key was, deaf for 0.3 s
  after the sheet opens or the Menu comes back; `← MENU` (`menu.back`) in the same place over Transcript and Tech; the
  recording key centred (`record.toggle`, 72 x 56: one tap goes off the record and the sheet stays); at the right
  `SINCE 11:33 PM` (`menu.since`), or in the page's order `2 SESSIONS · CLOSE` (`full.sessions`), PAUSED
  (`full.kind`), `ASK WAITING · CLOSE` (`full.asks`), the two that end `· CLOSE` drawn as a card page's tag *(w16)*
  whose tap does what ✕ CLOSE does, its guard too; `TRANSCRIPT · 212` (`drawer.title`) and `TECH · $0.412`
  (`tech.spend`) over those views; STOP in the label's place while a line is said. END SESSION takes no tap until the
  sheet rests. Under it a card that arrives does not move the feed and is counted by LATEST; closed on the listening
  page, the newest comes into view. The sheet is `menu.view`, `transcript.view` or `tech.view`. *(w16)* **The words
  open the Transcript** (Atin, Dec 3, 10:09 AM: "Tap the words at the top that are appearing to have it slide down
  and show me a transcript"; W12 Settings' spec, "The words open the Transcript"): a tap on what it hears, at its full
  width from 16 pt under its top to its foot (100 pt; the top 16 take nothing, so a double tap's second never lands on
  the bar), in every state of the band, on and off the record (*(w15)* but its no-AIs face: The hearing band, below),
  brings the sheet down at the Transcript, at its
  newest line, as the Menu comes; nothing is drawn on the band for it. Its bar leads with ✕ CLOSE, not `← MENU`, and
  its label reads as the Menu's (`full.sessions`, PAUSED, `full.asks`) before `TRANSCRIPT · 212`; from the Menu's row
  the Transcript keeps `← MENU`. The tap never starts or stops the recording, and closing returns the live screen as
  it was, but as the Menu's close does: closed on the listening page after a card arrived, the newest comes into view. In the Transcript, from wherever it opened, the list follows the newest line only while its end is in
  view: moved back by hand, a line that arrives is added at the end and nothing on screen moves. Where a touch comes
  to rest is judged against the end as it was when the touch began, so a finger held still at the end while lines
  arrive leaves it following; it follows any growth at its end, a name over a line too. The
  start screen has the same key and the four settings and the last line in the same sheet, over START; the agent picked there is remembered, and a Start
  opens in the stored Spoken lines unless FAMILIAR_MODE says otherwise (*(w20)* in casual mode unless FAMILIAR_MODE
  says otherwise, whatever Spoken lines holds). Words OFF stops the phone's recognizer at once
  (`tech.words` `off`, "turned off in the Menu"); STAYS ON keeps the screen awake only while the live screen shows and
  the session records. A setting the Listener seat adds (W13 Jev) is a fifth row, later.
- *(w18)* **A talk, marked; a buzz for a card; how many cards** (Atin, Dec 3, night: "I should be able to mark when a
  talk starts and ends"; "Whenever there's a card, I want to get a vibration on the phone, optionally. I want a button
  to turn that on and off"; "I want to be able to turn up the amount of cards I get").
  **The talk key** (`talk.toggle`, value `casual` or `talk`): at the right end of the hearing band's agent line on the
  live screen, a plate of 132 x 24 level with it (taps from the band's top to 34 pt down, over the words' tap layer),
  whenever a session is live and not ending, on or off the record (not on the no-AIs face). In casual mode it reads
  START TALK, outlined: a tap sends `mode` `talk` with no `talk` (the Menu's Spoken lines NEVER on the wire). In talk
  mode, from it, the Menu's NEVER or a card's START, it reads TALK MODE · END in the accent, so the screen says plainly
  that he is in talk mode: a tap sends `casual`, naming the talk a card's START started when there is one (as that
  card's END does). Each tap has one time, its `at` (as a card's START and END: `LocalSession.modeTime`), kept and sent
  again until confirmed like any mode tap. Nothing for 1 s after his last tap on it, nor for the sheet's close guard
  (0.3 s) after the Menu or a card's page closed over it. A scheduled talk's card keeps its own START and END. The
  agent line gives up the key's width and 8 pt. *(w22 T2)* A mode the room set (`status` `mode_by` `room`, or a `mode`
  event's `by` `room`; T1: talk detection) shows on the key as any other, with no tap and no `mode` sent, and its END
  sends `casual` naming the room's talk (`status` `talk`); a tap on the key within 0.8 s of the room changing the mode
  does nothing, in either direction. While the newest `status` has `mode_by` (the room's switch `offer` or `on`; T1,
  "One END"), an END shows casual at once, never the unnamed talk mode a START was made from, offline and after a
  relaunch too.
  **NEW CARDS** (`newcards.open`, a link row of the Menu after Schedule, its value `VIBRATE · NORMAL`, *(w19)*
  `VIBRATE · NORMAL · DEEP NORMAL`; END SESSION moves 48 pt down with it) opens in the Menu's place (`newcards.view`,
  `← MENU`, bar label NEW CARDS) settings kept on the phone, drawn as the Menu's: **Vibrate** ON (the default) or OFF
  (`setting.buzz.<value>`, key `familiar.buzz`) and **How many** FEWER, NORMAL (the default) or MORE
  (`setting.volume.<value>`, cells of 72, key `familiar.volume`), then a line that says what they do
  (`newcards.note`). FAMILIAR_RESET clears them. How many goes to the session's server as `prefs` (client messages,
  above). *(w19)* **Deeper cards** OFF, FEWER, NORMAL (the default) or MORE (`setting.deep.<value>`, key
  `familiar.deep`; Atin, Fri Dec 4, 9:15 AM: "some mechanism for dialing up or down the stronger cards would be
  useful"), a third row under How many: a row of 106 with its four cells in one strip under its name and line, each
  an equal share of the row (four cells of 72 beside a name leave it under 50 pt at 375 pt). It goes beside How many in
  the same `prefs`, as `deep`, at connect and on a change of either; a server before w19 takes `cards` and ignores it.
  **The buzz**: a new card buzzes the phone once with the system's vibrate (`AudioServicesPlaySystemSound` with
  `kSystemSoundID_Vibrate`), in front, behind or locked: the app runs in the background while it records (background
  mode `audio`), and the input asks its audio session to allow haptics and system sounds while recording
  (`setAllowHapticsAndSystemSoundsDuringRecording`, set once the category is set and again once the input runs), which
  iOS otherwise mutes for a recording app; a feedback generator or Core Haptics would play only in front. No
  notification. A card buzzes when it is one the phone did not have (a card sent again is dropped by its id) and comes
  into the feed (not an answer filed in a page's conversation, a spoken line, an ask for no AIs, which has its own
  haptic and notification, nor Jev's waiting card; the card that takes a waiting card's place is the moment's first
  and buzzes, one that takes a shown card's place does not), with Vibrate on, the session live, on the record and not
  ending, and outside a reattach's catch-up (the cards between `started` or `resumed` and the `status` after them).
  At most one buzz every 10 s on the phone's uptime clock: a card inside that is shown and not buzzed. The phone's log
  says each (`buzz: card c12, the app in the background`). Proven on the simulator: the call and the session's
  allowance; the motor with the phone locked is proven only on Hoplite 17.
- *(w20)* **The Mixer** (Atin, Fri Dec 4, 9:16 AM: "during a boring part of the talk, I wanted to dial up the amount
  of conversation that I had from the agents. And during a conversation, I want to dial it down"; 1:01 PM, of the
  levers prototype's three directions: "Mixer, definitely mixer"). A link row of the Menu under NEW CARDS
  (`mixer.open`, its value the live set's preset and cost, `NORMAL · $2.95/H`; END SESSION moves 48 pt down with it)
  opens it in the Menu's place (`mixer.view`, `← MENU`, bar `MIXER · $2.95/H`, the cost of the set shown).
  **Two lever sets**, one per mode, kept on the phone whole (`familiar.levers.conversation`, `familiar.levers.talk`):
  Quick cards (`prefs` `cards`, How many), Deeper cards (`deep`), Card spacing (`spacing`, 240, 90 or 40 s; until he
  moves it, it follows Quick cards, and moving Quick cards makes it follow again), the gate (ON or OFF, `decide` `both`
  or `model`), the writer (OPUS or HAIKU, `writer`), Angle in talks (`angle`, a bar of Facts, Insight and Disagree in
  steps of 10 with two dividers to drag; talk's set only, and sent only once he has set one: before that the talk
  guidance is the server's as it is) and Spoken lines (`spoken`; the talk set's is NEVER and takes no tap; *(D2)* not
  drawn while the server's `status` says `speaker` false, and drawn when it does not say). A phone
  with no set kept starts both from its How many, Deeper cards and Spoken lines (the talk's NEVER), every other lever
  as the server has it today, so nothing changes until he moves one, and keeps both at that launch (a change to one
  never reseeds the other); the conversation's three are written to their keys from before w20 as well. **The live
  set**: the session's mode's. The phone sends it whole as one `prefs` (`cards`, `deep`, `spacing`, `spoken`, `angle`
  once set, and `writer` once he has set a writer in either set) followed by a `decide` (once he has set a gate in
  either set, by the lever or a preset: until then the server's FAMILIAR_COMPOSE_MODEL and FAMILIAR_DECIDE_BY stay in
  force, and the Mixer shows OPUS and ON; after, a set that never set one sends OPUS or ON), at each link after
  its first `status` (as `prefs` went since w18), at every change of mode whatever made it (START TALK, END, a card's
  START or END, a `status` naming another mode), and at once on every change to the live set from the Mixer, NEW
  CARDS or the Menu's Spoken lines *(w21)* and on the first writer or gate he sets in the other mode's set (which
  changes what the live set sends); the same set again sends nothing. NEW CARDS' How many and Deeper cards are the
  live set's Quick cards and Deeper cards. The Menu's Spoken lines is the conversation's (in talk mode its line reads
  "In a talk: never, until END" and a tap sets what comes after END); it no longer switches the mode, and a Start opens
  in casual mode whatever it holds. A server before w20, or with FAMILIAR_MIXER off, takes `cards` and `deep` and
  ignores the rest (`tests/test_w20_phone_prefs.py`). **The screen**, top to bottom: the two modes' cells
  (`mixer.mode.casual` CONVERSATION and `mixer.mode.talk` TALK, each its preset and cost an hour; the live one marked
  `● LIVE`, the one edited filled, value `on`); a line that says which is edited and whether it is live (`mixer.editing`,
  `EDITING TALK · NOT LIVE · USED AT START TALK`); a tap on the other mode's cell edits that set ahead of time and sends
  nothing until that mode goes live (the Mixer opens, and a mode change returns it, at the live set). The presets
  HUSH, QUIET, NORMAL and MORE (`mixer.level.<name>`, each with its cost; the prototype's `LEVELS`: How many, Deeper
  cards and the gate together, Card spacing back to following); a lever moved off them is CUSTOM (none on). Then each
  lever's row with what it is or its state and its dollars an hour (`mixer.<lever>.cost`), its stops
  `mixer.<lever>.<value>` (value `on` for the chosen; the faders also take a touch or a drag on their track), and
  `Always on: digest, MORE, energy meter $0.21/H`. The foot: the mode's estimated cost an hour (`mixer.cost`, value two
  decimals), against NORMAL (`mixer.delta`, `+$0.67 VS NORMAL` in the accent, `= NORMAL`), cards an hour
  (`mixer.rate`), `ACTUAL $2.50/H` (`mixer.actual`, `status` `spend` `usd_per_hour`; `—` without it) and `SESSION
  $1.23 · 12:04` (`mixer.session`, `spend` `usd`, else `spend_usd`, and the time since this phone's Start). The
  estimates are the levers prototype's `rates()` (a guess to steer by; the session's
  own spend is the server's). A server whose `status` carries no `spend` (no FAMILIAR_MIXER) is named on the rows it
  does not take (`Needs server update`); with the gate ON and `status` `decide_by` `model`, the gate's line says Jev is
  off on the server. Every number is in a monospaced face in a fixed width: no preset or lever moves anything on the
  screen (`W20MixerProbes`, at 402 and 375 pt).
- *(w13)* **The feed.** The stage is one scroll of the day's cards the phone holds, newest on top, over the mark: the
  listening page first (one stage high), then each card in full, 12 pt from the sides and 8 apart, resting only with
  a card's top 8 pt under the stage's top (sideways: one card to a page). *(Dec 3, Atin: "they should be on the page
  and they should bounce")* The feed ends with the day's first card at its rest (room under it for that and no more),
  so a flick or a pull past either end runs into it and springs back, and the day's first card never leaves the page
  by more than that give. A move let go while the feed still moves never comes to rest behind where the finger let go,
  against the way it was moving; let go still, it rests at the nearer place (the built-in `.viewAligned` rests;
  `checks/w13_scroll.py` rule 5). The card in view is `feed`'s value. A card
  that arrives while the newest card or the listening page is in view comes into view at the top (the others move
  down in 0.2 s); one that arrives while he has moved back, while a side waits for its reason on the card in view, or
  while a card's page is open, moves nothing and is counted on `↑ LATEST` (`↑ 2 NEW`). *(w15, review of 49b7993)*
  While an ask for no AIs he has not answered lies above the card in view (moved back when it came, cards after it
  included), LATEST reads `↑ LEAVE?` in the accent instead, and one tap lands on the ask (the cards after it still
  counted); nothing moves by itself. A spoken line always comes
  into view. For 0.8 s after the feed moved a card into view by itself a tap on the stage's cards does nothing (no
  ✕, rating or page, a reason for a side waiting included); *(w13)* only a card the move left where it was takes the
  tap: a card replaced by one of another height (`replaces`) at or under the card in view moves only the cards under
  it, and every other move (an arrival, a spoken line, a replacement over the card in view) moves them all; a move
  while the guard runs keeps only the cards both moves left where they were; a tap on a line being said still stops
  it, and STOP always works; after his own ✕ there is no wait. Each card has a head of 32 pt: ✕ (out of the feed,
  nothing sent, not a rating; UNDO for 5 s puts it back in
  view), then its kind and time (`FACT · 14:28`, `PERSON · 14:02 · NOT COMING`, `GREGOROVICH · SPEAKING · TAP TO
  STOP` filled with the accent). *(D2)* A card's words stop at 8 lines (his own words at 6): one that runs past is
  exactly as high as one whose words fill them, and `READ ALL · <n> WORDS` lies over the end of its last line and
  opens its page, as a tap on the card does; a card never grows in place. A card with `would_say` adds `· TO SAY` to
  its head, in the accent. Proposals are pinned at the stage's foot. People introduced together are full cards,
  one under another (the spec's rule 20, the first thing to cut, is cut). A card is read once it has been whole on
  screen and is no longer the card in view, or its page opens, or it is rated.
- *(w13, F60)* **A card that waits.** A `listener` `thinking` that carries `jev` (Jev's gate opened) puts a pending
  card in the feed under that request's id at once, as any card comes: head `JEV · FLAGGED · <time>` in the accent
  with the thinking mark in the ✕ cell, `Which of these just happened?`, Jev's three likeliest choices with their
  percentages, and `WORTH A GLANCE <n>%`, in exactly a one-line card's height. The card naming that id in `replaces`
  takes its place in place; that request's `done`, or 30 s with neither (a gate request with no typed line ends
  within the writer's bound: the research deadline, 20 s, and a 3 s stall), takes it away as a closed card goes, with
  no UNDO; one that leaves by itself never takes a drag or a fling from him. It is not a card of the day: no ✕, rating
  or page (a tap does nothing; CHAT over it opens a page of its own, whose card still goes in under a card that comes
  later), never reported `rendered`, kept on the phone or counted. Talk mode (Spoken lines NEVER) has one; off the
  record has none, and going off the record takes every one away at once. A `thinking` again for its id (a reconnect)
  adds none once a card has taken its place. *(w13)* A `quick` card's MORE waits until the writer's card takes its
  place (whose page asks for its own) or 23 s after the quick card (a writer that looks things up runs to the
  research deadline, 20 s, and a 3 s stall), so it is not paid for twice.
- *(w13)* **A card's page.** A tap on a card (CHAT for the card in view) opens it over the whole screen, growing out
  of the card in about 0.26 s (at once under Reduce Motion and FAMILIAR_STILL); nothing under it is in the
  accessibility tree. Its bar: ✕ CLOSE (`full.close`, top left), the recording key centred (`record.toggle`, 72 x 56 to tap; *(Dec 3)* one
  tap goes off the record from the page, which stays open: the keyboard down, the box off with a typed line kept), and
  at the right the kind and time, `PAUSED` off the record, or `ASK WAITING · CLOSE` (`full.asks`), STOP in that place
  while a line is said. Then 0.7's full card (a person's photo 96 pt beside the name; a card of words in
  28 pt, *(D2)* 21 pt past 60 words, with MORE and the lines said just before) and its conversation, which scroll;
  *(D2)* its feedback keys pinned under them (not while he types); and a box of three lines. *(D2)* A card's page
  tapped open (or by READ ALL) is read first; *(w22)* the band's CHAT key opens a page to type, the card's or CHAT's
  empty one, with the keyboard up (on the record). A card with `would_say` says TO SAY over its words. SEND is a `say` with the phone's `ref` and `about` (the card's `id`, `kind` and
  text); the card or notice that settles it carries the `ref` and goes in the conversation, never in the feed, and the
  card's line in the feed says so (`GREGOROVICH · 1 REPLY`, in the accent while unseen). *(w16)* A proposal that
  settles it is drawn there too, where his line was (Atin, Dec 3: "when you say say it, I don't see tap say it"): its
  head `GREGOROVICH · 10:07 · ASKS TO SAY ALOUD`, its words in 22 pt, *(F61)* SAY OUT LOUD (the stage's key, below)
  full width and 64 pt tall, and `EXPIRES 1:58` under it at the right, edged in the accent while it waits; SAY OUT
  LOUD is the stage's accept (`react` keep) and the stage's speech path, and from the press until the line ends its
  place is STOP. Afterwards the key's place, at the same height, says SAID ALOUD, STOPPED or NOT SAID (closed unsaid),
  and the head says ASKED. The stage under the page offers it as ever, and `ASK
  WAITING · CLOSE` shows in the bar only for a proposal not on the page. It waits the server's 2 minutes
  (`--typed-proposal-ttl`); closing the page does not close it. *(w16, CO1, CO4, CO5)* Speech in the room cannot be
  taken back: the app's hello says `keep_wait: 20`; a keep still unsent 20 s after the press is taken back and the
  key reads SAY IT again (*(F61)* SAY OUT LOUD, with any STOP pressed before the sound); and a `speak` for a line
  whose key was pressed more than 25 s before is not voiced (it reads NOT SAID); the press time is kept with the
  feed (`feed.json`, `pressed`), so this holds after a relaunch, and is forgotten when the server offers that line
  again (its keep never arrived), or counts as too long ago when the clock has stepped back past it.
  *(w16)* Every bar label that ends `· CLOSE` (`ASK
  WAITING · CLOSE`, `2 SESSIONS · CLOSE`, here and in the Menu's bar) is a tag (the design keeper, Dec 3: he did
  not see it at 11 pt): the
  accent's ground, the accent keys' dark ink, mono 11 bold capitals, 28 pt high with 8 pt of ground each side, its
  right edge where the label's was; a tap on it (its width, the bar's whole height) does what ✕ CLOSE does, so he lands
  on the stage. *(w13)* A reply, or why none
  will come, with the page closed marks the card unread; a card he closed while its question waited comes back into
  the feed where it was (UNDO gone, the feed not moved, counted on `↑ LATEST` when above the card in view). End's
  notice leaves a closed card closed. CHAT on the listening page
  opens an empty page; what he sends becomes his own card in the feed (`CHAT · 14:33 · YOURS`, the phone's id `y<n>`).
  MORE: the first time the page of a `fact`, `question`, `comment`, `remember` or `help` card of this session opens,
  the phone sends `more` with the card's `id`; the answer is kept with the card. A `more` not yet answered goes again
  on each new link, once per link (a link that drops takes its answer with it), until its `more` comes back with text
  or an error, its 45 s run out, or End. A line typed and not sent stays with its card until it is sent or the
  session ends. ASK FAMILIAR on a named work asks on the page, which stays open.
- *(w13)* **The day on the phone.** Each session's cards are kept beside its lines (`feed.json` in its folder: each
  card as it came, and what he did to it: closed, read, the feedback sent, a line said or stopped, its conversation,
  its MORE; *(w16, CO5)* `pressed`: when SAY IT was pressed, by proposal id). A relaunch draws the feed as he left it (the stored cards go into `cards` and `rendered` before the link
  comes up, so a card sent again is dropped by its id). A Start shows every stored session of the phone's local day,
  oldest first, under this session's cards; the line `SESSION ENDED 14:31 · NEW SESSION 14:35` (`session.mark`) sits
  over each ended session's newest card, and that card is in view at the Start. An earlier session's card is
  `earlier.<session>.<id>`: its feedback shows what was sent, locked; no `rendered` goes for it; he may close it, open
  its page and ask about it (the question goes to this session). `session.json` gains `ended_at`, when End was tapped.
  A rating still on its way at End belongs to its session: that session's engine sends it until answered (an ended
  session finishing after a relaunch takes it from `feed.json`), keeps the answer in `feed.json` (`sendState`,
  `sendWhy`) and its card shows it; no other session ever sends it.
- *(w5)* **Feedback and stop** (Atin's items 29 and 30). Under every card, person card, proposal and spoken line, six
  keys send `react` with a rating (`wrong_time` `decent` `not_great` `miss` `too_technical` `too_basic`); a tap on
  another replaces it, the chosen key is latched, and nothing changes size. Cards show no Keep or Dismiss and proposals
  no Not now; Say it stays the accept (`keep`). *(F61)* **SAY OUT LOUD** (Atin, Dec 3: "a very clear button that has
  a speaker icon that says say out loud ... Only whenever that's pressed does that happen"; the design keeper's spec,
  Dec 3, 11:22 AM): the one key that starts speech, on the stage's offer card and on a page's offer
  (`SayOutLoudKey`): the speaker mark (`speaker.wave.2.fill`, 20 pt), 10 pt, `SAY OUT LOUD` in mono 20 bold, dark on
  white, the card's full inner width and 64 pt high (`proposal.<id>.accept`, label `Say out loud`). At the press it
  turns to STOP in its place at its size: the accent's ground, the accent keys' ink, END SESSION's 14 pt square
  (`proposal.<id>.stop`, label `Stop`), and `EXPIRES` goes. STOP there stops the line as STOP always does; pressed
  before the `speak` comes, it keeps the line from starting (when the `speak` comes it is not voiced, shows stopped,
  and `react` stop goes). The stage keeps an accepted offer at its foot while its line waits for the voice or is said
  (through its `proposal_closed`), its key reading STOP and its feedback keys under it, and lets it go when the line
  ends or is stopped. The server speaks only on a `keep`. A line the phone voices shows on the stage as `said.<id>` while it is
  said, kept on the stage (and above an open drawer; *(w13)* no longer: with a drawer open, STOP is the way) until it ends; a tap on it stops the speech at once and sends
  `react` `stop` (no `spoken` follows, and FAMILIAR_SPEECH=silent logs no utterance), as does STOP in the state line
  (`speech.stop`), which stays in one place whatever the stage shows; afterwards it rests like a card. A second tap
  within 0.8 s of a stop lets nothing rest. *(w13)* Nothing rests: a said line stays in the feed as a card.
  Off the record, talk mode, an end and a system interruption stop it too, without a `react`. A tap that misses a
  feedback key by a few points does nothing.
- *(w6)* **Like, then why.** The six keys become LIKE and DON'T LIKE (with a thumb each) across the top and, in a
  row kept for them below, the chosen side's five reasons: EXCELLENT, RIGHT TIME, NEW TO ME, RIGHT LEVEL, USEFUL; or
  NOT GREAT, WRONG TIME, TOO BASIC, TOO TECH, MISS (each above where its opposite would be). Before a side is chosen
  that row is a quiet line. A side sends `like` or `dislike`; a reason sends its verdict; a tap on the side already
  chosen sends nothing (a reason given stands). The last tap counts; the chosen side and reason are latched, and nothing
  changes size. A person among several shows one row: the two thumbs, then the reasons. The phone no longer offers
  `decent`. A card with only a side chosen still counts as waiting for an answer: a new card arriving shows below it,
  as below an unrated one, so a reason tap never lands on the newcomer. *(w13)* In the feed the card waiting for its
  reason stays in view and the newcomer is counted on LATEST.
- *(w6)* **The record key.** One key in place of the switch: on the record it reads RECORDING with a red dot at its
  right that breathes gently (steady under Reduce Motion, and with FAMILIAR_STILL); off the record, PAUSED in white
  with a still pause mark at its left, edged in the accent. Narrow (Atin: the switch "takes up too much room"): one
  fixed width, just enough for RECORDING and its dot, the same in both states; Log, Tech and End share the rest of the
  row. A tap toggles. The accent frame and the state line stay the screen-wide signal. *(w13)* Gone: the recording key
  in the top line takes its place.
- *(w7)* **Paused in stripes** (Atin, Nov 30, 11:42 PM, on 0.5: "instead of by a red outline, to be by a white and
  black striped outline and have the stripes run at a 45-degree angle ... both visually striking and less jarring").
  Off the record, everything the accent marked is black and white stripes rising at 45 degrees, laid on one lattice
  for the whole screen so the pieces meet without a seam, static: the screen's frame (6 pt), the whole state line
  (PAUSED with its pause mark and how long, and the day's recording time, each on a black plate of fixed width) and,
  as the accent did, everything above it to the top of the screen, where a black plate sits behind the status bar and
  the frame runs on around it; the edge of the notice over what it hears ("OFF THE RECORD · NOTHING IS HEARD", white
  on black) and the record key's edge (3 pt). The words under the mark are white; how long off reads as the day's
  time does (`MM:SS`, then `H:MM:SS`). On the record nothing else changes. Everything is opaque; under Increase
  Contrast the white is pure, the stripes and frame (8 pt) wider and the two plates outlined in white.
- *(w7)* **The day's recording time** (Atin: "don't show the time in the top right corner, show how long you've been
  recording so far that day ... that's the convention"). The state line's right end shows, in place of the clock, how
  long has been recorded on the phone's local day across every session: `MM:SS` under an hour, then `H:MM:SS`, in
  one fixed place in both states (`record.time`). It is counted from the recordings the phone keeps
  (`audio.pcm` with the session's clock): every sample whose wall time falls in the day, less any span a pending
  removal is taking out. Off the record takes nothing and a span said off the record elsewhere leaves the file, so
  only time on the record counts; it counts while recording, stands still while paused or while the input is down,
  carries across End and a new Start and across a relaunch (the sessions stay on the phone; the first frame already
  shows it), and starts again at nothing at local midnight. It is counted again, paused or not, at midnight, when the
  clock or the time zone changes, and when the app comes to the front; in another zone, the day is that zone's.
  After a relaunch the audio held in memory until the server settles the gate counts once it is written, so offline
  the time can stand still for up to 30 s and then catch up: audio that may yet be dropped is never counted.
  FAMILIAR_RESET forgets acked finished sessions, and their time with them.
  *(w16, F65)* Since Atin's cellular test (Dec 3, 1:53 PM: "I don't know what that time indicates") the right end
  shows **this session's** time on the record instead: `00:00` at Start, the same counting (its own recording alone,
  every day of it, never turned at midnight), going on from where it stood in a session resumed. The day's total is
  named in the Menu, in the line under END SESSION kept for what else End ends: `RECORDED TODAY 1:12:48`
  (`record.today`), following the count while the Menu is open; when another session records, `ALSO ENDS THE OTHER
  SESSION` has the line, as before. Not on the start screen's Menu.
- *(w16, F64)* **The round trip** (Atin, Dec 3, 1:55 PM, on cellular: "can we show in the UI a live update of what the
  total round trip time is?"). In the top line at 122 to 172 pt, taking no tap: a two-way arrow and the latest round
  trip, from when a line was said (a final `transcript`'s `audio_end`, placed on the phone's own clock of its
  recording) to when it reached the phone, new at each arrival: `1.2 S`, `12 S`, `1:17`, `10 M`. A line no later in
  the audio than one already measured, or not final, is not measured; cards carry no audio time and are not. `—`
  before the session's first line and whenever the link is not live, and on a new link until its first line; faded
  once 30 s old; in the accent from 5 s (changing at most once a second) and whenever the word reads `12 S BEHIND`.
  Not drawn off the record (its place stays empty). Nothing in the line moves for any of it.
- *(w6)* **The phone's own words.** Every chunk the input delivers on the record goes, after the local file, to an
  on-device recognizer (`ios/Familiar/LiveWords.swift`: iOS 26 SpeechAnalyzer with SpeechTranscriber, preset
  `timeIndexedProgressiveTranscription`, the phone's locale or else US English), with its sample index in the session,
  so its words carry seconds of stored session audio, as `transcript` lines do. A run starts with the first chunk on
  the record and stops the moment recording does (off the record, by this phone or a viewer; an end; a company
  session before consent) and when a span said off the record leaves the recording (`paused_spans`): its words leave
  the screen at once and the next chunk on the record starts a new run. *(w15, review)* It no longer stops when the
  app goes to the background: it hears for the conference's rule with the screen locked too. A run keeps the newest 10 s of audio that arrive before its model is ready and gives them to it
  first; nothing reaches the recognizer off the record. While a run
  has words that no `transcript` line covers, they show in the newest slot of what it hears (`hearing.live`), final
  words in the text color and volatile ones dimmer, the newest always shown, with a thin accent rule in the margin. A
  `transcript` line takes their place: a word whose middle is at most 0.3 s past the newest line's `audio_end` leaves,
  and a volatile result that began before that end is cut through the line's last word when it is among the next 4
  (or, when that word has under 3 letters, through the one of the two before it that has 3, and as many words after
  it as the line has; small numbers and ordinals spelled out). A final result replaces the volatile words before it.
  Words that no line covers leave 10 s after the run's last result. At most 120 final words are kept. *(w16)* Each
  final result goes to the server as a `words` line (The phone's lines, under Rules the server enforces), from an app
  that sends them; volatile words are never sent. Nothing else of the phone's words is stored or sent anywhere, and
  the transcript and the record stay Atlas's lines.
- *(w6)* **When the phone has no words.** No speech model on the device (SpeechTranscriber unavailable, as on the
  simulator), no model for the locale, a model that does not install, a refusal, or an error: the screen shows Atlas's
  lines as before and says nothing of it; `tech.words` says why. At launch the app fetches the model if it is missing
  (once per device; the system keeps it). A run that fails starts again after 5 s, then 10 s: three failures in a row
  with no result between them end it until the next run *(w16: which now starts on its own; The phone's lines,
  sent)*. Speech recognition permission is asked only if the analyzer
  itself refuses while it was never asked (`NSSpeechRecognitionUsageDescription` is in the Info.plist for that case),
  never for a model that did not download.
- *(w16)* **The phone's lines, sent.** Each final result of the run hearing now goes to the server as one `words`
  line (WebSocket, above): its text with spaces collapsed (at most 2,000 characters; a result with no letter or digit
  is not sent), `audio_start` and `audio_end` (the result's span in seconds of the session's stored audio), a `ref`
  of its own (`w<8 letters of this launch>-<n>`, so a relaunch never repeats one) and `said_at` (when the sample at
  its end was recorded, from the recording's clock). It goes ahead of everything still to send (audio, taps, typed
  lines): it waits for no audio, so the server can decide on it while the audio runs behind, as it did on cellular.
  Volatile results are never sent; a run stopped (off the record, an end, a span cut) sends nothing after. Lines wait
  for a link (at most the newest 400), nothing goes before the link's first `status`, none goes while a removal is
  pending or a consent is still to be confirmed, and a result whose span is not finite, runs backwards or is over
  120 s is not sent. Those sent in the last 60 s (from when they went, not when they were heard) go again first on
  every new link, with their refs (the server takes a ref once). A span said off the record that leaves the
  recording drops every line not yet sent: their times are the file's before the cut, and Atlas's lines decide on
  what they said. A run no longer stops when the app goes to the
  background (this replaces w6's "when the app goes to the background"): the screen locked, its lines still go. A run
  that fails starts again after 30 s (doubled each time in a row, at most 5 min) or when the app comes back to the
  foreground, and one fed audio with nothing from it for 5 min starts again. Words as you speak: Off (the Menu) stops
  the run and starts none while off, as in w13: no lines go, and the cards come from the audio as before w16. It is
  the battery's escape in a day-long session (the Captain, Dec 3; the Menu says "saves battery"); On, the next chunk
  on the record starts a run.
  A server with FAMILIAR_PHONE_WORDS off, or one before w16, drops or refuses them and the app goes on as before.
- Speech: `speak` text is voiced with the system synthesizer through the live output, in its `agent`'s own voice (the
  two agents' voices differ), then `spoken` is sent.
- *(w7)* **Mini cards, led by their subject** (Atin, Nov 30, 11:42 PM, on 0.5: "the card name shouldn't be who ...
  It's who? Ronan Varga. That's more important to me, and then maybe the time underneath that ... those cards should
  be bigger"). A card's header is its subject: a person's name, any other card's text. A resting card is a tile of
  200 x 64 pt (from 74 x 44): the subject in up to two lines (a person's photo beside it once drawn), the time under
  it, then the kind, small (a person's `status` in its place, in the accent), and a thumb once its feedback is sent. On
  the stage, a person's name has the time under it, with their `status` and "Heard as" in the same row of fixed height
  (so a `heard_as` card is no longer taller; on a smaller card, among several people, the time is beside the name and
  the status before the speaking line); any other card leads with its text, with its kind and time small under it.
  Only a spoken line keeps a heading (who speaks, and tap to stop).
- *(w7)* **The card in full** ("I want to be able to tap that and get way more details and more context"). A tap on a
  stage card or a tile opens it over everything below the state line, which stays in view; CLOSE returns to the screen
  as it was. A person: the photo large (loaded again, for up to 20 s, if it had not drawn; its place is kept, and says
  so if the photo does not load), the name, `status` with
  `status_note`, `listed_as`, the speaking line, track and handles; then who they are, every opener, every talk (when
  in Pacific time, stage, title, description), their own words (`site_profile`), `lately`, the dossier's opening
  (fetched as the card opens; left out when there is none or it cannot be had, and tried again at the next open),
  links (web addresses only: theirs, their page, their talks' pages), and the line that named them. Any other card: its
  text, and the last four lines before it. A part with nothing to show is left out. Its feedback keys stay at the
  bottom. Opening counts as showing a card (`rendered`, as on the stage). While it is open the stage under it is not
  drawn and the rest is hidden from VoiceOver; a card or proposal that arrives meanwhile is `rendered` once it is on
  screen, and its top line says when a proposal waits. A tap within
  0.8 s of a stop opens nothing.
- *(w12)* **The full card Atin asked for while testing 0.6** (Wed Dec 2, about 8:08 PM Pacific: "clear links to their
  Twitter and maybe core website or core pages should be both at the top of the page, just quick buttons ... move asks
  down and move lately up and click clickable links for everything ... make icons for the people and schedules link and
  have those be first class"). A person in full, top to bottom: the photo; the name, `status` with `status_note`,
  `listed_as`, the speaking line with its countdown (below), the track; **a row of keys**, one per link, an icon and its
  kind (PROFILE and TALK first, in the accent, then X, SITE, then the rest; at most ten, every key the same size;
  *(w13)* one row, never two, his own key pinned at its right end: one key width per page by the number of links,
  67.6 for up to four (five places), 55 for five, 46 for six, and from seven 50 with the links moving sideways in the
  room left of his key, cut at a 1 pt edge (Atin, Dec 3, 8:33 AM; W12 Settings, "A person's link keys: one row"));
  Who (`one_line`); Lately; Talks (each: its day and times on the phone's clock with its countdown beside
  them, the stage under them, the title, which opens the talk's page, and the description); In their own words
  (`site_profile`, and `x_bio` under "On X"); the dossier's opening; Ask (every opener); Links (every link written out
  with its label, in the keys' order; the `handles` line as written follows when the server sent no `links`); and the
  line that named them, with "Heard as <words>" small under it. The keys come from `person.links` (`{kind, url,
  label}`), with the profile (`site_profile.url`) and each talk's `url` added when `links` has no link of that kind;
  with no `links` at all, from the profile, the talks' pages, `site_profile.links` and the `handles` line, read for X,
  GitHub, LessWrong, Hugging Face, LinkedIn, Substack, Bluesky and YouTube accounts. An address shows once (x.com and
  twitter.com, `www.`, a trailing `/` and case aside).
- *(w12)* **Everything clickable.** A Markdown link `[name](url)` in Who, Lately, a talk's description, their own
  words, the dossier's opening or an opener shows as its name, underlined, never as brackets (brackets inside its name
  go too); a bare web address is a link too; citation marks (`[r5, r6]`, `(Source 2)`) never show. A tap opens the
  page in a Safari view over the card, whose DONE returns to the card in one tap; only http and https addresses ever
  open. A link's name of two words or more (from a capital or a digit), and a talk's title with a page, are links
  again wherever they appear later in the person's texts (in any case from three words; a two-word name only in its
  own case). **Named works**, as the app finds them: a span in straight or curly double quotes, 2 to 12 words,
  starting with a capital or a digit, that is not already a link (a quoted name of a link or a talk is that link), less
  a comma or full stop inside its closing quote. A quote is words someone said, never a work, when it starts in lower
  case, asks or exclaims, holds a second sentence, speaks in the first or second person or with speech's
  contractions (`it's`, `that's`), or is the whole text (an opener written in quotes). Unquoted titles are not looked
  for (too many false finds). On the people file of Dec 2 this takes 62 of the 118 quotes the bare rule would. A named
  work is underlined with dots; a tap opens its panel (a sheet): SEARCH (a web search for the work and the person, in
  the Safari view), ASK FAMILIAR (sends `say` "Tell me about <work>, from <person>'s card" as a typed line and closes
  the card, so the answer shows on the stage; off the record it sends nothing and says so) and CANCEL. A talk's link
  reads as its title (the file's label for it is written in the conference's time).
- *(w7)* **Resting** a stage card is its REST key, or a swipe sideways (a tap opens it). *(w13)* Gone, with the strip: ✕
  takes a card out of the feed.

- *(w14)* **Leaving his card** (Atin, Dec 2, idea 13). LEAVE in the bottom row (its first key, at the far end from END,
  at least 44 pt wide, so a one-handed tap at a goodbye never ends the session (the Captain, Dec 3; 0.7 only: in 0.8
  End moves to the Menu); END keeps its 0.7 width, a third of what the record key leaves; LEAVE, LOG and TECH share
  the rest) and MY CARD, last among a
  person's link keys in full (aimed at that person), open a sheet over everything below the state band, under the
  paused state's stripes; the keyboard goes away. *(w13)* In 0.8 the key is at the right of the CHAT band under the
  feed, 8 pt after CHAT (W12 Settings' spec ca404a8). Since Dec 3, 8:33 AM (Atin, of 0.8's MY CARD: "I'm not sure
  what that is"; W12 Settings, row 57) it reads SHARE MY CONTACT (the `qrcode` symbol and the words in mono 12 bold,
  one line, 176 x 42, CHAT 194; `leave.open`, label `Share my contact`), the sheet's top line reads MY CONTACT (`MY
  CONTACT · FOR <NAME>` from a person's page; it read LEAVE MY CARD), and a person's page has his key pinned at the
  right end of its link keys, the same symbol with MY QR under it (label `Share my contact with <name>`): it works off
  the record, when CHAT beside it is dim; the Menu's sheet (the Transcript and Tech in its place) covers it, as it
  covers the whole screen (Atin, Dec 3, 8:35 AM); there is no bottom row and no link for it in the Menu. The sheet covers the whole screen, a
  card's page and the top line included, since he hands the phone over; the paused stripes still frame it, and what it
  covers is out of VoiceOver's tree. A person's page keeps its own key (MY QR), aimed at that person.
  *(w13 My Card)* Since Dec 3, 9:55 AM the sheet is My Card, and what follows in this item, from "Each open fetches",
  is replaced: the phone fetches `GET /leave` in the background (at launch, each time the app comes to the front, each
  time the link comes up; 6 s) and keeps the last good card (UserDefaults `familiar.leave.card`; a card kept by 0.8
  still reads). An open shows it at once and waits on no request. The sheet (`leave.sheet`, label `My contact`, value
  `card`, or `unavailable` with no card ever kept), from the top: a bar of 56 as a card's page has it (`✕ CLOSE`
  118 x 40, `leave.close`; the recording key centred, `record.toggle`, which leaves the sheet open; MY CONTACT at the
  right, for whom no longer said); the code, a white band the full width at full brightness (its modules the largest whole number of pixels that
  keeps the code 22 pt from each edge with four modules of white inside the band; `leave.code` the square 12 in, label
  `Contact code`, `Signal code`, `X code` or `Email code`, its Debug value what it holds); his name, 46 pt
  (`leave.name`); one line of 24 saying what the code does (`leave.note`: SCAN TO SAVE MY CONTACT, ... TO MESSAGE ME ON
  SIGNAL, ... TO FIND ME ON X, ... TO EMAIL ME); three places of 56 for the rows Signal, X and Email, each drawn only
  when set and from the top (`leave.kind.signal`, `.x`, `.email`; label `<Way>, <handle>`, value `on` or `off`): the
  way's name, SHOW CODE → (SHOWING · TAP FOR CONTACT, white, when chosen) and the handle (sans 19 medium) to read and
  type. Signal shows when `signal` or `signal_link` is set (the username, else the link without its scheme; its code
  the link, none without one); X, the first address on x.com or twitter.com (`@<handle>`; its code
  `https://x.com/<handle>`); Email, the first address (its code `mailto:<address>`). A row's tap puts its code in the
  square; the chosen row's tap, the contact card again; every open starts on the card. DONE at the foot, 52 high, 14
  above the safe area's end, clear of the paused stripes (`leave.done`). With no card kept, the band is white and empty, the name's place reads NO
  CONTACT ON THIS PHONE YET and the line why; no rows. On the record each open (not after End) records the card he
  left, `with` the person when opened from their page: a `leave` on the session's link, kept in the local session
  (`cards_left`, with the recording's length as its place, as his taps are) and sent behind the audio before it, with
  its place, again on every new link and after a relaunch, until the server answers its ref; his own tap off the
  record drops what waits in this session, and so does a pause it learns of later (`paused_spans`) that the card was
  left inside. In Debug builds `leave.open`'s value is how many wait. *(w14, until
  My Card)* Each open fetches `GET /leave` (6 s); the last good card is kept on the phone (UserDefaults
  `familiar.leave.card`), so the code shows offline. On the record it asks `POST /leave` (`session_id`, `latest` before
  the session has an id; `with` only when aimed at a person, never the name a line came back with; `tz`, the phone's zone; 42 s): "Writing the line…" under the head the phone writes
  (the card's `event`, then `EEE h:mm a` on the phone's clock, en_US_POSIX), then the server's line in a field he
  edits (2 to 5 lines, the head included), with AGAIN (open only on the record with no line being written) and SHOW CODE; AGAIN forgets the line it replaces,
  and the person a line names replaces the last line's unless the sheet was aimed at someone, who stays.
  A 200 with `reason` `off_record` is taken as off the record (below). A 200 with another `reason`, a 404, 409, 429 or 400, or
  no answer leaves the server's head (else the phone's) for him to type after, and says why in plain words. SHOW
  CODE (also while the line is still being written: the head alone) shows the code of the line as shown (trimmed,
  less a colon at its end, at most 400 characters) and sends `POST /leave/shown` (`session_id` as the server named it,
  `line`, `composed`: the server's line or empty, `with`: the card's person, else the server's, `ref`, one per
  opening of the sheet, and `rev`, its SHOW CODEs counted from 1), on the record only, tried again 3 times 5 s apart, in
  memory, on no answer or a 5xx; going off the record stops every report still trying, the sheet open or closed. EDIT returns to the field with the text kept; DONE and CLOSE close. Off the record nothing is posted: the code
  shows at once with no NOTE and the sheet says "Off the record: no line written"; going off the record while a line
  waits drops it the same way. With no card ever fetched: "No contact card" and why, CLOSE alone. An End closes it.
- *(w14)* **The vCard**: 3.0, every line ending in CRLF: `BEGIN:VCARD`, `VERSION:3.0`, `N:<last>;<first>;;;`,
  `FN:<name>`, `ORG:` and `TITLE:` when set, `TEL;TYPE=CELL:` per phone, `EMAIL;TYPE=INTERNET:` per email, `URL:` per
  url, `NOTE:<line>` when there is a line, `END:VCARD`; every text value (N, FN, ORG, TITLE, NOTE) escaped (`\\`,
  `\,`, `\;`, any line break as `\n`); an address or number as written, less any line break. *(w13 My Card)* No line
  any more: after the urls, `URL:<signal_link>` when set, then `NOTE:Signal: <signal>` when a username is set (a vCard
  has no Signal field).
- *(w14)* **A code to share** (`ShareCode`; Atin, Dec 2, 10:49 PM: every share a direct link shown as a QR, no
  generic share page): any string (a web address, a vCard) as a QR code (Core Image, level M, its UTF-8 bytes, scaled
  by a whole number without smoothing, with four modules of white around it in the image itself) on white edge to
  edge; under it a title, an optional line, a
  status line, an optional key and DONE, every band of fixed height. The screen is at full brightness while it shows,
  and goes back when it leaves or the app leaves the front.
- *(w7)* **Resting** a stage card is its REST key, or a swipe sideways (a tap opens it).
- *(w7)* **Feedback is sent once** ("whenever I tap like and excellent, that should mark the card as sent ... a
  one-time thing"). This replaces w6's "the last tap counts". A reason sends at once, as one `react` with the reason's
  verdict (its side is implied). Like or Don't like alone waits 6 s for its reason, counting down in the line under
  the keys, then goes; a second tap on it sends it now, the other side replaces it and starts the wait afresh, and End
  sends it (*(w10)* by the ended session's engine, before its `stop`). From then on the keys are locked, the ones not chosen dimmed; a proposal and its spoken line share one id,
  and so one feedback. The line says "Sent: Like · Excellent" only once the server's `react` event with this react's
  `ref` has come (from a server that echoes no `ref`: the same card and verdict, via phone). Until then it says
  "Sending", or that it is not sent yet (no link, or no answer 5 s after it first went out on this link); after an
  `error` with its `ref`, "Not sent" and why. Until it is answered it goes again, with the same `ref`: on every new
  link, ahead of everything else (so ahead of `stop`), and every 5 s on a live one. It is kept in memory only: feedback not yet acknowledged when the app is killed is lost. A side alone counts as waiting
  for an answer (w6, above) until it goes. On a person among several, the line takes the reasons' place once it goes.
- *(w4)* A person card shows the person's photo beside the name (accessibility id `person.<slug>.photo`), loaded from
  `photo_url` on the origin of the server the app is connected to (`ws` becomes `http`, `wss` becomes `https`). The
  app sends `rendered` for the card once the photo has drawn, or once the card is shown without a photo: no
  `photo_url`, a load that failed, or no photo 3 s after the card first showed. A photo that arrives after those
  3 s is not drawn on that card, so the card never changes size once shown. Never a broken image. Every person card
  the server sends is shown, including another of the same person.
- *(w6)* **The person card** (Atin, Nov 30, on 0.4: "and then looks for, drop that. The photo is just as good as
  that ... I'd rather have more text that takes up more vertical room about ... who he is and what he's famous for
  ... and interesting topics you might want to ask them"). No look-for (`look_for` stays in the message, unshown)
  and no heading row (the photo and name say what it is).
  Beside the photo: the name, then the speaking line (below). Shown alone, under them: `one_line`, who the person is
  and what they are known for, in up to three lines (`person.<slug>.one_line`); then the two questions worth asking,
  `openers[0]` led by ASK and `openers[1]` led by OR, up to four lines each (`person.<slug>.opener.0`, `.opener.1`).
  Among several people at once (the smaller cards): the name, the speaking line and `one_line` in up to two lines.
  Every part keeps its space whether it is filled or not, text longer than its space is cut with `…`, never
  wrapped further, so every person card of a size is the same height (one with `heard_as` adds that line) and no card
  changes size once shown. The people file has no separate known-for: its `one_line` is written as who-and-known-for
  (`Co-founder of a ferry line, briefly interim mayor of a harbour town, now CEO of a tide-data startup`).
- *(w6)* **When and where a person speaks.** A person card whose `person` has `talks` or `speaking` shows one quiet
  line under the name (`person.<slug>.speaking`), in a space of fixed height kept for it on every person card, cut
  with `…` rather than wrapped, so the card never changes size as the line changes. The talk is the first in `talks`
  not yet over on the phone's clock (over: `ends_at` passed, or `starts_at` when `ends_at` is null), else the last.
  Before it, `Speaks <day> <time>, <stage> · <title>`; while it runs, `Speaking now, <stage> · <title>`; after it,
  `Spoke <day> <time>, <stage> · <title>`. `<day> <time>` is its start in Pacific time (the conference's), whatever
  the phone's own zone, as `Sat 12:00 PM` (`EEE h:mm a`); `, <stage>` and ` · <title>` are left out when empty. With
  no talk, the `speaking` line as written. The line changes at a talk's start and end with nothing tapped. A person
  with neither shows the space empty. The lens shows the same line (above), by its own clock.
  *(w12)* On the phone's own clock and in its own zone (Atin, Dec 2: "instead of saying Saturday 5 p.m., it should say
  today at 5 p.m."): `<day>` is `today`, `tomorrow` or `yesterday` (capitalised on the full card), else the weekday
  (`Sat`) within six days, else `Sat Dec 12`; `<time>` as `5:00 PM`. At the line's end, in a space as wide as the
  widest (`in 1 h 59 min`), its countdown (`person.<slug>.countdown`, `full.countdown`): `in 2 d` from 48 h, `in 21 h`
  from 2 h, `in 1 h 25 min` under 2 h, `in 25 min` under 1 h (whole minutes, rounded up), `now` while it runs, `ended`
  after; none for a `speaking` line as written. It changes with nothing tapped at each minute it changes, and neither
  it nor the line moves. The lens keeps w6's line.
- *(w21)* **Notes on people** (Atin, Dec 4: a note about anyone, met or not, typed or spoken, on their record and their
  card, in People, and fed to the agents; 0.9). Every person card (a file person, a stranger met, someone only
  noted; in the feed, on a page, from the Schedule or People) has NOTE: in the feed at the right end of the name, in
  the name's height (the head's right end is `↑ LATEST`'s); on its page at the head of NOTES. It opens the NOTE field over everything: CANCEL and SAVE in its
  bar (above the keyboard), whose note it is, the field in large text, at most 1,000 characters (the keyboard's own
  dictation is the spoken path). SAVE trims the words (none: nothing is saved and the field stays) and keeps the note
  at once in `Application Support/Familiar/notes.json` (atomically, excluded from iCloud Backup: the server holds his
  notes; a write that fails, a full disk, keeps nothing, and the field stays open with his words and says "Not saved:
  the phone could not write it"; FAMILIAR_RESET deletes the file), shows it on every card of that person (`SENDING`),
  and sends `note` `{slug, name, text, at, ref}` (`at` his save, ISO 8601 with its offset; `ref` `note-` and 16
  hex) on a WebSocket link of its own with no `start` or `resume`, so it goes the same with a session or none, on the
  record or off (no model hears it). What waits goes at the save, at launch and each front, and on each session link
  that comes up, one link at a time; a link that fails, or whose notes get no answer in 10 s (FAMILIAR_NOTES off: the
  server answers nothing), closes, and they go again after 30 s, doubling to 5 minutes. The answer is the person's
  `card` with the note's `ref` (`person.notes`, `person.notes_count`): the note is kept, and the card's notes are the
  server's from then on. A note on the phone leaves it only by that receipt, never because a card holds a note with
  the same words (two notes may say the same); an `error` with its ref refuses it (`NOT KEPT`, with the server's words; never sent again).
  **Safe on an older server:** an `error` `bad_message` with no ref about `note` ("unknown message type 'note'", the
  link left open) leaves every note it sent on the phone, marked `SAVED ON THE PHONE` with the line "Saved on the
  phone; reaches Familiar after the next update"; nothing sends it again by itself, but the next save, launch, front
  or session link does. A person card shows `person.notes` (read beside the `person` too, while servers differ): in
  the feed the newest, `NOTE · 14:41` and its words (with `· 3 NOTES` when more), in the first opener place left empty
  (else the second's), that place's fixed height kept, so a note coming changes no card's size; on the page NOTES, the
  newest five large, each its time (`THU 14:41` on another day) and its state, his own still on the phone first
  by time; MORE (`MORE · ALL 12`) shows them all from `GET /people/<slug>/notes` (none from the server: the phone's
  own). A card offered for a note he typed in CHAT (`note_pick` `{text}`, no ref) has NOTE in the accent, and it
  opens the field with his words in it; a person card carrying his CHAT line's ref is that person in its
  conversation, with their newest notes and NOTE. *(w21)* **People** (the Menu's row under the Schedule's, on the
  start screen too; value `3 MET · 2 NOTED`) is a view in the Menu's sheet (`PEOPLE · 5`): everyone met and everyone
  noted, newest first, each their name, `MET · FRI 15:42` or `NOTED` (noted, never met) in the accent, their line and
  their newest three notes; a tap opens their page over it, with NOTE. It reads `GET /people`; a 404 (FAMILIAR_NOTES
  off, an older server) or no answer leaves the phone's own list, quietly: people whose cards came as met
  (`person.kind` `met`, a `remember` card's `met`) or with notes, and those he noted on the phone. *(Dec 6)* **All
  research:** the People row asks `GET /people/all` once a process as it appears (asked again until it answers; the
  last answer is kept beside the notes as `notes.research.json` and shown with no network), and once it has an answer
  the row's value is `418 RESEARCHED · 4 MET` and the view opens with two cells at the top, `MET · N` (the list above;
  first when anyone is met or noted) and `ALL RESEARCH · N`: a search field by name over everyone in the people file,
  speakers first then attendees then agents, each their name, a tag (`MET`, `SPEAKER`, `ATTENDEE`, `AGENT`) and their
  line; a tap opens their page, the full person card, as any row's does. A server without the route (404): no cells,
  the people met alone, as before (`people.tab.met`, `people.tab.all`, `people.search`, `people.research.<slug>`).
- The app sends `rendered` like a viewer: for a card, person card or proposal once it is on screen (*(w13)* a card of
  this session the first time it is whole on screen in the feed with no drawer or page over it, or when its page opens;
  a person card once its photo has drawn or its 3 s are out); for a transcript
  line once it is in the app's transcript (on screen or in its closed drawer). `say`, `react` and `rendered` are
  accepted from the producer and from viewers alike.
- Off the record takes nothing: neither the phone's file nor the server stores audio while off. A file input plays on
  in real time while off (it stands in for the room), plays once, and the session stays open until `session.end`.
  *(w2)* A pause made elsewhere (a viewer, the lens) while the phone cannot hear of it: the phone keeps writing (never
  lose audio), and when it learns of that off-the-record span it removes exactly the span from its own file at once
  and persists the result, so no relaunch or timeout restores it. Off the record wins, retroactively; audio outside
  the span is never removed. *(w2)* **How it learns:** `resumed` carries `paused_spans`, a list of `{from, to}` (local
  times with offset; `to` null while still off) for every off-the-record span that began after the producer's last
  acked sample, in order. The phone keeps the wall time of every chunk it records, maps each span onto its own
  samples by that clock, widened by 0.25 s at each end, removes those samples, and sends only what remains. A file
  rewrite is atomic (write aside, then rename): a failure leaves the previous file and the pending cut, never a
  half-cut file.
- `session.end` sends whatever is unsent and waits for the ack of the last sample, then sends `stop`. Offline, the
  phone keeps the session and finishes the end when it reconnects. *(w10)* The End is in the local `session.json`
  (`end_sample`) before the tap returns to the screen, and nothing on the phone waits for the audio system (inputs
  open and close off the session's queue): a kill a moment after End never loses it. *(w10)* The start screen shows
  at once: the ended session finishes unseen on its own engine and recording (the rest of its audio, then `stop`),
  however long its server takes, so a new Start never waits for it (Familiar Captain, Dec 1). While any ended session
  is finishing, the start screen says so (`session.finishing`), and the app holds a background task so the end goes
  through when the phone locks at once. A launch finishes every session ended but not confirmed the same way, never
  shows one and never records into one. Sessions not yet named by their server send their first `start` in the order
  they began on the phone, each once every earlier one to the same server is named or finished, so the server's newest
  session is the newest (its `latest` viewers follow the live one, not one ended offline); a `start` with no `started`
  in 10 s while a later session waits goes again on a new link. An ended session whose `start` is refused for good
  (`realm_required`, `realm_invalid`, `canon_refused`, `agent_invalid`, `mode_invalid`) gives up: it is marked
  finished and its recording stays on the phone. Any other error is tried again. The UI checks' End (`FamiliarCheck.endSession`) waits for `session.start`
  and then `session.finishing` 0, at most `CHECK_END_TIMEOUT` s (default 20).
- *(w12)* **The server's End** (review of 025c6ec, repair 1: `familiar stop` finalized at once, and the audio the phone
  had not sent stayed on it for good). The app's `start` and `resume` carry `accepts_end: true`. An `end` naming the
  engine's own session ends it as `session.end` does: the End is kept in the local `session.json` at the samples
  written, the input closes at once, the rest is sent, and `stop` goes once its last sample is acked; the server then
  answers `stopped`. If it is the session on screen, the screen goes to the start screen as at End (Start held a
  second); no other recorder ends. An `end` naming another session, or none, is ignored, and an engine already ending
  does nothing more. An ended engine never opens the input again, so a session reopened for its tail takes nothing
  new: RESUME on a session the server was asked to end is answered `resumed`, then `end`, and ends at once; what the
  input took between RESUME and `end` (held in memory until the gate settles) is written inside the End, and nothing
  after it. *(w12)* A `stopped` for its session while the server holds less than the phone recorded (no `stop` of the
  app's asked for it: `stop` goes only once End's last sample is acked; review of 3ab36e0, a server finalizing as the
  phone came back) ends the session as `end` does and tries once more on a new link (`resume`), where a server that
  reopens the session (closed after the grace period, or asked to end) takes the rest. A second such `stopped` finishes
  it: what was not sent stays in the local file (`samples_acked` below `samples_written`), which FAMILIAR_RESET never
  forgets, and nothing tries again, in this launch or the next.
- A proposal leaves the screen at its `expires_at` or on its `proposal_closed`, whichever comes first.
- Under UI tests (`FAMILIAR_STILL=1`) the app runs no endless animation, so XCTest's idle wait never stalls.
- *(w16)* **The Schedule** (the design keeper's layout, Dec 3, 10:22 AM, changed in six places at 10:46 AM). The app
  keeps the last good programme (`GET /schedule`, "The programme") in
  `Library/Application Support/Familiar/schedule.json`, the body as the server sent it, written atomically, and reads
  it at launch before any network, off the main thread (about 200 KB: the launch keeps its frames); a fetch asked for
  before that read lands waits for it, so it names the version held. A fetched body is decoded off the main thread too
  (`Programme.decodes` counts the decodes and those on the main thread: none but a probe's own `load`). It asks with
  `If-None-Match: "<version>"` at launch and at each return to the
  front, on each link that comes up (5 s apart at least, so a flapping link drives no fetch after fetch: links that
  come up inside the 5 s fetch once, at their end; the front, an opening and `status` are not held by it), when the
  Schedule opens with no programme held, and on a `status` whose `schedule` is a version other than the one held (`status`
  comes every second: at most one such fetch in 20 s, and after a fetch that failed the wait doubles, to 5 minutes,
  until one ends well). One fetch is out at a time: the front or a link that comes up while one is out asks again
  as soon as it is done, whether it failed or not, so a phone with no copy is never left empty on a link that works;
  a 304, a 404 (none, or `FAMILIAR_SCHEDULE_PHONE` off), a null `status.schedule`, 10 s of silence, a body not whole in
  a minute, an error or a body that does not read as a programme keep the copy. Decoding is lenient: an unknown key, a null or a value of the wrong
  type costs nothing, and a session with no start (`starts_at`, else `date` and `start` on the programme's clock), a
  day with no date or a speaker with no slug costs only itself; a session whose `ends_at` is null runs 30 minutes. The
  Menu's first link row, `Schedule` (the start screen's Menu has it too, its one link; its value read again by the
  clock while the row is on screen, at each start, end and midnight on the conference's clock; a `tba` slot is never on
  or next in it, as in the server's `on` and `next`, and the list still draws it in its place), opens it in the Menu's sheet
  over the whole screen, in the Menu's place (`MenuSheet`, as the Transcript and Tech; dragged up by its bar): the
  sheet's bar (`← MENU`, the recording key in a live session, `SCHEDULE · SAT`; in a live session that place says,
  first, STOP while a line is said, then `LEAVE? · CLOSE` while an ask for no AIs waits and `2 SESSIONS · CLOSE`
  while another records, as the Transcript's and Tech's bars do, then `↑ UPDATED`: the design keeper, Dec 3, 3:12 PM;
  the start screen's has neither), the days (`FRI 4`, today's with
  the accent square, a fact about the clock: left open across midnight on the conference's clock it moves to the new
  day's cell while the day shown, the bar's label and the list stay as drawn; it opens on today, else the first day
  before the conference and the last after it), and one
  list in zones. Today: `EARLIER · 9` (ended, dim), `A · NOW · 2` (latest start first), `B · NEXT · IN 12 MIN` (every
  session at the earliest start to come, by stage), `C · LATER · 9` (by start, then stage); it rests with A at the
  top (B when nothing is on), EARLIER one drag above, room under the last line so A can rest at the top. Another day,
  or today all ended: `A · SATURDAY · 31`, from the top. A row is 76 pt: the time on the conference's clock (the programme's `zone`, as
  the Menu row's value and the last line are, whatever zone the phone is set to) in a space of 154, the stage at one
  x (166 pt in), the countdown in a space of 100 (`NOW` accent and bold, `ENDED` dim, others the second
  colour); the topic (else the title; a title that is only the one speaker's name carries `›` and line 3 is then
  empty); whole names, `›` on each that opens a page, and `+2` at the right end for those that do not fit: a tap on it
  shows those names in the same line (the row keeps its height and place); on the last of them the count reads `←`,
  and a tap there shows the first names again. Every draw of the list starts each row from its first names. The zones
  are made on open, on a day's cell, at the front after the background (not back from inactive alone: Control
  Center, an alert) and on `↑ UPDATED`, never in between: the countdowns tick on the
  minute in place, and a programme that arrives while it is open is held, not drawn, until `↑ UPDATED` is tapped. The
  key takes the bar's right label's place (the design keeper, Dec 3, 2:03 PM): its right end at the label's, 12 pt from
  the edge, centred on the bar, the bar's height (56) to touch, so it lies over no row however far the list is
  scrolled; the label's slot keeps its width and the recording key does not move; STOP keeps that place while a line
  is said and the key waits for it; after the tap the label is back. A name opens that person's page from the programme alone (a speaker's `person` and
  `photo_url`, read as a `person` card's, of the programme drawn: one that arrives without them leaves the open
  page as it is, and the page closes when the list is next drawn), over the Schedule: label `PERSON`, no rating
  keys, the keyboard down; in a
  live session SHARE MY CONTACT and the box (`Ask about June Abernathy-Qi`, one line), whose line goes with no card
  (CHAT's path: a `say` with no `about`) as `About June Abernathy-Qi: <his words>`, shown that way in CHAT, the newest
  card, and opens that conversation's page in the feed's place with the keyboard down (its `✕ CLOSE` goes to the feed,
  where its card is); ASK FAMILIAR on a named work there goes the same way, its question as written; on the start
  screen neither, and no recording key. `✕ CLOSE` comes back to the Schedule where it
  was. A row with one person opens their page from anywhere on it, with several only from a name, with nobody not at
  all. The last line: `AS OF WED 10:57 PM · 57 SESSIONS` (the programme's `read`, else when the phone stored it). No
  programme: `NO SCHEDULE ON THIS PHONE YET` and `It arrives the next time the phone reaches Atlas.`, with no days;
  the link being down changes nothing. Under the probes no fetch goes unless one asks (`ScheduleStore.fetching`): the
  probes' WebSocket servers answer no HTTP.
- *(w16)* **My day on the Schedule** (the design keeper, Dec 3, 2:08 PM). Each row has a box in its right 44 pt,
  the row's whole height to touch and over the row's own key: a 24 pt square centred on lines 2 and 3, a 1 pt line in
  the second colour, filled white with a check when the session is one of his picks (`GET /myday`'s `picks`, "The
  programme"; one no row shows, his own items, is kept and shown nowhere). Line 1 is as it was (the countdown's right
  end at the row's); the title and the names end 8 pt before the column, the count's key too. A To be announced row
  (no item of his day's programme, as an umbrella is not; `MyDayStore.notItems`) has the column empty; an ended row
  shows its box as it stands, dim, and takes no tap. A tap turns the box at once and never waits: the change is kept in
  `Library/Application Support/Familiar/myday.json` (written atomically; read at launch off the main thread, before
  any request) and goes as `POST /myday` (`Content-Type: application/json`, `{"pick": [...], "drop": [...]}`; one
  request at a time, one change per id, the last, in the order made, at most 50) until the server has it: at the
  tap, on each link that comes up, at the front, when the Schedule opens, and on a `status` while something waits (at
  most once in 20 s, the wait doubling to 5 minutes after a failure). The same moments read his day (`GET`) when
  nothing waits. A pick empties at once, in place, every other pick of the programme held whose time overlaps it (a
  session with no end runs 30 minutes), on the screen only: the phone sends the pick alone (a `drop` is only a box he
  emptied himself), the server's pick drops what it overlaps, and the phone shows those empty while the pick waits
  (kept with it in `myday.json` as its `empties`: the picks shown and those the server holds that an earlier waiting
  pick already hid); a pick refused goes with them, so their boxes fill again in place (Merge's verifier on
  6a66d1b0). A pick he taps is always sent, one the server already holds too (a request still out, or one whose
  answer was lost, may have reached the server; a pick of one it holds changes nothing there). The answer is the
  truth: after a 200 his picks are
  its `picks` with what still waits on top; a 400 for a request of one change drops it (the box goes back) and reads
  again; a 400 for a request of several (a pick the server's programme no longer holds) drops nothing yet: each of
  its changes goes again alone, in the order made, and only one refused alone is dropped, its box emptying in place
  with no row moved and no new words, then his day is read (the design keeper, Dec 3, 3:48 PM); a 404
  (`FAMILIAR_MYDAY_PHONE` off, or an older server) takes every box away and drops what waits, remembered
  until a read answers 200 (and then the row is laid out exactly as before the box). Whether the column is drawn is
  read at each draw of the list and held while it is open (the design keeper, Dec 3, 3:12 PM: no title changes width
  under his eye): a 404 while open leaves the boxes as drawn, taking no tap, and a 200 while open brings none; the
  next draw follows the route. Any other answer (a 415, a 5xx,
  a 200 with no `picks` list) or none keeps what waits for the next try. Before any answer the boxes are drawn, so a first tap offline counts. His
  picks come first among rows of one start and lead NOW, decided only when the list is drawn: a tap moves no row.
  Under the probes no request goes unless one asks (`MyDayStore.fetching`), and no box is drawn before an answer
  unless one asks (`MyDayStore.drawsBeforeAnswer`), so the Schedule's probes see the row as it was.

Launch environment (read by Debug builds; UI tests set it):

| Key | Meaning |
|---|---|
| `FAMILIAR_SERVER` | The server's WebSocket URL (`ws://127.0.0.1:<port>/ws` in checks) |
| `FAMILIAR_INPUT_FILE` | An audio file to use as the live input instead of a microphone, played in real time through the same audio engine and pipeline (input name `file:<basename>`) |
| `FAMILIAR_AUTOSTART` | `1`: start a session at launch with the defaults, or with `FAMILIAR_REALM` and `FAMILIAR_MODE` when set. A company autostart opens on the consent screen and records nothing until `consent.confirm` |
| `FAMILIAR_REALM` | `personal` or `company`, for autostart; *(w5)* also the realm a Start tap opens, since the start screen has no realm choice |
| `FAMILIAR_MODE` | `talk` or `casual`, for autostart; *(w5)* also the mode a Start tap opens (default `casual`), since the start screen has no mode choice. *(w13)* Wins over the Menu's stored Spoken lines (NEVER is `talk`) |
| `FAMILIAR_RESET` | `1`: forget stored sessions and settings at launch. Debug builds only, and never a session whose audio the server has not acked |
| `FAMILIAR_CARDS` *(w13)* | `vertical` or `sideways`: the feed's direction, over the Menu's stored Cards |
| `FAMILIAR_STILL` | `1`: no endless animations (checks always set it) |
| `FAMILIAR_SEND_PAUSE` *(w7)* | Seconds that Like or Don't like alone waits for its reason before it is sent (default 6; above 0, at most 600) |
| `FAMILIAR_CLOCK` *(w12)* | The talk clock at launch (ISO 8601 with its offset, or unix seconds), moving on in real time from there: talk times and countdowns read it, nothing else does. Debug builds only |
| `FAMILIAR_WORDS` *(w6)* | Unset: the phone's own recognizer. `off`: no words on the phone (`tech.words` `off`). `relay:<host>:<port>`: the words check's seam on Atlas, whose simulator has no speech model: each recorded chunk goes to `ios/words-relay` (the same `SpeechWords`, compiled for macOS) as its 8-byte big-endian sample index, 4-byte big-endian byte count and PCM, and one JSON event comes back per line. Debug builds only, like every key here |
| `FAMILIAR_SPEECH` | `silent`: render speech to a buffer instead of the speaker (same timing; nothing audible; checks always set it), and append one JSON row per utterance to `Library/Application Support/Familiar/speech.jsonl`: `id` (the `speak`'s), `text` (as voiced), `voice` *(w2)* (the identifier of the synthesizer voice the utterance was rendered with, `AVSpeechSynthesisVoice.identifier`), `sample_rate`, `samples` (rendered), `started_at`, `ended_at`; its `spoken` carries the same `started_at` and `ended_at`. The app voices only a `speak` it has received, never on its own tap |

Accessibility identifiers (the UI checks find elements only by these):

| Identifier | Element |
|---|---|
| `agent.gregorovich`, `agent.phosphor` *(w2)* | Agent choice on the start screen (GregorOvich the default) |
| `realm.personal`, `realm.company` | Realm choice on the start screen. *(w5)* Gone: no realm choice |
| `mode.talk`, `mode.casual` | Mode choice (start screen, and during a session). *(w5)* Gone: no mode choice |
| `canon.knows` *(w5)* | "Knows you" on the start screen: a text, never a button |
| `session.start`, `session.end` | Start listening; end the session *(w13)* `session.end` is END SESSION in the Menu, present only while the Menu shows (and the consent screen's CANCEL SESSION) |
| `session.start` *(w12)* | Value `armed` or `waiting` (the second after a session leaves the screen, when a tap does nothing), then `, <n> ignored`: the taps the guard ignored in this process |
| `session.end` *(w12)* | On the live screen (*(w13)* END SESSION in the Menu), value the recorders End ends (this session's, unless it is already ending, and any the screen does not show). On the left-open screen, END |
| `session.since` *(w12)* | The live screen's SINCE line (*(w13)* among the listening page's lines); value the session's Start time on the phone (ISO 8601 with its offset), empty before it is known |
| `session.unseen`, `session.unseen.end` *(w12)* | The start screen's band for a recorder the screen does not show: value the count (`0`: none, the band empty and of the same height); its End ends them all. *(w13)* On the live screen, the white strip at the stage's foot, there only while one records (label `Another session is recording`); its End ends the others only |
| `menu.since`, `menu.also`, `full.sessions` *(w13)* | The Menu's bar, `SINCE 11:33 PM` (value the Start time, ISO 8601; `MENU · SINCE 11:33 PM` before Dec 3, 8:35 AM; in the page's order `full.sessions`, `full.kind` and `full.asks` take its place); the line under END SESSION, `ALSO ENDS THE OTHER SESSION` (blank and hidden with none); a card's page bar, `2 SESSIONS · CLOSE` (value the sessions recording) |
| `session.resume` *(w12)* | RESUME on the left-open screen |
| `leftopen.since`, `leftopen.recorded`, `leftopen.unsent` *(w12)* | The left-open screen's rows: value the Start time (ISO 8601), whole seconds on the phone, whole seconds the server has not acknowledged |
| `session.finishing` *(w10)* | The start screen's line on ended sessions still sending their end; value the count (`0`: none) |
| `consent.confirm` | "They agreed · start recording" (company sessions) |
| `status.connection` | Accessibility value: `live`, `reconnecting` or `offline` |
| `input.live` | Accessibility value: the live input's name (`file:<basename>` for a file input) |
| `record.toggle` | Off the record / Back on the record; its visible text follows the prototype, its accessibility value is `on` (on the record) or `off`. *(w5)* Drawn as a switch, RECORD ON / OFF, the current state filled. *(w6)* One key: RECORDING (label `Recording`) or PAUSED (label `Paused`) *(w13)* The recording key in the top line, centred: label `Recording` or `Paused` |
| `record.time` *(w7)* | The day's recording time in the state line: label `Recorded today <as shown>` (`MM:SS`, or `H:MM:SS` from an hour), value the whole seconds recorded on the phone's local day across every session. *(w16, F65)* This session's: label `Recorded this session <as shown>`, value its whole seconds on the record |
| `link.trip` *(w16, F64)* | The round trip in the top line: label `Round trip, 1.2 seconds` (or `Round trip, none yet` for `—`), value the milliseconds (empty for none), updates frequently. Absent off the record |
| `record.today` *(w16, F65)* | In the Menu under END SESSION while no other session records: `RECORDED TODAY <as shown>`, label `Recorded today <as shown>`, value the whole seconds recorded on the phone's local day across every session |
| `record.state` *(w5)* | The state line at the top of the live screen; label `On the record` (`On the record, not hearing` while the input is down: the line then reads NOT HEARING) or `Off the record`, value `on` or `off`, always as `record.toggle` *(w13)* The word at the top line's right |
| `listener.thinking` *(w5)* | The thinking mark in the state line; value `thinking` while a listener request is in flight (its `thinking` came and its `done` has not, started under 120 s ago), else `idle`. Present on the record; off the record it is gone, whatever the server says; *(w13)* out of the tree with the top line while the Menu's sheet (the Menu, the Transcript or Tech) or a card's page is over it |
| `speech.stop` *(w5)* | STOP, in the state line on the record, always in one place: value `speaking` while a line is said or waits to be, else `idle` (then empty and inert). A tap stops the voice at once, drops what waits, and sends `react` `stop` for each such line *(w13)* Beside the Menu key, and in a card's page bar while one is open: one of the two exists at a time |
| `hearing.open` *(w16)* | The words' touch: the band of what it hears, its full width from 16 pt under its top to its foot, label `Transcript`; a tap opens the Transcript in the Menu's sheet. Absent under the sheet, a card's page and his contact sheet; *(w15)* absent while the band's face is the no-AIs notice or its question (`rules.noais`, `rules.ask`) |
| `hearing.hint` *(w5)* | What to say, on the live screen until the first transcript line arrives |
| `hearing.line` *(w5)* | The last transcript lines on the live screen (up to 3; *(w6)* 2 while `hearing.live` shows), oldest first, the newest last and largest; label the line's text, value its `id` |
| `hearing.live` *(w6)* | The phone's own words, in the newest slot of what it hears, while it has any that no line covers and the session is on the record; label the words, value `volatile` while any are, else `final` |
| `tech.open` *(w5)* | Opens and closes the technical view; value `open` or `closed`. *(w13)* The Menu's Tech row (label `Tech`, value the link and spend): a tap opens it; no `open` or `closed` |
| `tech.view` *(w5)* | The technical view, present only while open |
| `tech.none` *(w5)* | In the technical view while no `listener` message has come in this session |
| `tech.request.<id>` *(w5)* | One listener request, newest first (a `thinking` for an id already shown starts that row afresh, on top); value `thinking` or its `outcome` (a `thinking` with no `done` after 120 s shows NO REPORT); label `<id> · <HH:mm:ss of its thinking at> · <outcome>`, then ` <held reason>` and ` <card_id or proposal_id>` when present, then ` · <model> <latency_s, 2 decimals> s $<usd, 4 decimals>` per call; *(w6)* each call followed by its tool uses, ` search "<query>"` (with its error code when it failed) or ` dossier <slug>` (` missing` when not found), which also show under the call |
| `tech.spend` *(w5)* | Value: the session's spend in USD, 4 decimals (the newest of `listener` and `status` `spend_usd`) |
| `tech.connection` *(w5)* | Value: the link (`live`, `reconnecting`, `offline`) |
| `tech.words` *(w6)* | The phone's own words in the technical view: value `starting`, `preparing` (the model is coming onto the phone, or permission is asked), `listening`, `paused` (off the record, an end), `unavailable` or `off`; label why (`on device · en_US`, `no speech model on this device (SpeechTranscriber)`, ...) |
| `energy.reading` *(w14)* | The room's energy, in one 28 pt line (`EnergyLine`; at the top of Tech, *(w13)* in 0.8 too: Settings Design's spec put it between the hearing band and the stage, which 0.8 does not build): label as shown (`ENERGY 7 · LIVELY`; `ENERGY · —` before a reading, when `status.energy` is not `on`, and off the record), value the level (empty with none). The newest reading by `emitted_at`; the dim colour once 10 minutes old. Never a sound, haptic or motion |
| `energy.less`, `energy.more` *(w14)* | His answer to the reading shown: one `energy_feedback` with a `ref`, sent until answered as card feedback is (w7). Value `on` for the one chosen, else `off`; neither is enabled once one is answered (until the next reading), with no reading, or when not `on` |
| `setting.energy.on`, `setting.energy.off` *(w14)* | The energy switch (under the line in Tech, *(w13)* in 0.8 too: its Menu has four rows and no `Energy` row): value `on` for the chosen. Kept on the phone (on by default, cleared by `FAMILIAR_RESET`), sent as `start.energy` and, in a session, as `energy_switch` |
| `tech.energy` *(w14)* | Under them in Tech: label `by <reader> · raw <n> · offset <+n.n> · $<spend>`, `no reading yet` or `not on this server`; value `status.energy` (`on`, `off`, `unavailable`) |
| `tech.event` *(w5)* | The last messages from the server (up to 8), newest first; label `<type> <its JSON>` (its first 360 characters, then `…`); a run of `status` is one row |
| `say.field`, `say.send` | Typing to the agent. *(w13)* Gone: `chat.field` and `chat.send` on a card's page |
| `transcript.open` | Opens and closes the transcript drawer (absent when the transcript is always on screen). *(w5)* Kept: the live screen shows only the last lines (`hearing.line`); the drawer, Log, holds them all. Value `open` or `closed` *(w13)* The Menu's Transcript row (label `Transcript`, value `<n> lines`): a tap opens it in the Menu's place; no `open` or `closed` |
| `transcript.line` | Every transcript line (label: its text; *(w13)* value: the name its voice shows under, empty when it has none; over the first line of each stretch of one voice stands who spoke, his own enrolled voice (`atin`) reading `YOU`, and it follows `speakers` events; a line with no voice that comes after a line with one stands under `UNSURE`, so it is not read as the voice above) |
| `card.<id>`, `card.<id>.keep`, `card.<id>.dismiss` | A card and its two reactions (`via` `phone`). *(w5)* Keep and Dismiss are gone; `card.<id>` stays |
| `feedback.<id>.<verdict>` *(w5)* | The six rating keys under card, person card, proposal or spoken line `<id>` (`wrong_time` `decent` `not_great` `miss` `too_technical` `too_basic`); a tap sends `react` with that verdict `via` `phone`; value `on` for the chosen one, else `off`; label Atin's words. *(w6)* `like` and `dislike` always, value `on` while that side is chosen (by it or one of its reasons); a side's reasons (`excellent` `right_time` `new_to_me` `right_level` `useful`; `not_great` `wrong_time` `too_basic` `too_technical` `miss`) present only while their side is chosen, value `on` for the chosen one; no `decent` |
| `said.<id>`, `said.<id>.stop` *(w5)* | A line the phone voices (`<id>` the `speak`'s); value `waiting` (behind another), `speaking` (from when it actually starts), `said` or `stopped`, label its text. A tap on `said.<id>.stop` (its text) while waiting or speaking does what `speech.stop` does. Lines being said are drawn first on the stage. A line still speaking after 60 s, or one iOS pauses (a call), counts as stopped |
| `card.<id>.say`, `card.<id>.stop`, `full.say`, `full.stop` *(F61, the second step)* | SAY OUT LOUD on a card of this session with text (`fact`, `question`, `comment`, `remember`, `answer`), drawn while the server's `status.say_cards` is true, whatever Spoken lines is (a press is an ask; F63): in the feed under the text, 44 pt, the rating keys' look (`card.<id>.say`); on the card's page under its text, the offer's key, 64 pt and white (`full.say`); label `Say out loud`. The press sends `say_aloud` (taken back unsent after `keep_wait`, as SAY IT's keep) and the key is STOP in its place at its size until the card's line ends or is stopped (`card.<id>.stop`, `full.stop`, label `Stop`); then SAY OUT LOUD again. No second card comes: the card is the line. A `speak` with `card` is voiced only for the press that waits for it (its `ref`) and within `keep_wait` and 5 s of the press. Off the record the key is dimmed and takes no press, nor lets the tap through to the card. *(SA1-SA5, the Merge Captain's review of 42381db2)* STOP in the key's place takes no tap for 0.3 s after the press (the Menu's `closeGuard`; the design keeper), and SAY OUT LOUD none for 0.8 s after a stop (on an offer too, and none on the stage for 0.8 s after an offer left it while another stayed: the older one drops into its place) (the state line's STOP stays live); no press on a card the feed just moved or a page whose card was just replaced (Rule 8), and the key's arrival or going with `say_cards` counts as such a move; a tap on the card or its ✕ stops its line (or takes back its press); a card replaced while its line is pressed or said keeps STOP under its new words; an `error` naming the press's `ref` frees the key. *(SA4)* An answer to his CHAT that is such a card (on a card's page or his own) has the same key under it in the conversation, 44 pt: `reply.<id>.say`, `reply.<id>.stop`, `<id>` the answer's card id |
| `person.<slug>.heard_as` *(w5)* | On a person card whose name was matched loosely (`heard_as` not null): "Heard as <the words heard>" |
| `person.<slug>.speaking` *(w6)* | On a person card with `talks` or `speaking`: label the line it shows, value `upcoming`, `now`, `past` or `listed` (the `speaking` line as written, with no talk) |
| `person.<slug>.one_line`, `person.<slug>.opener.<n>` *(w6)* | On a person card: `one_line` and, on a card shown alone, `openers[n]` (n 0 and 1); label the whole text, however much of it shows; absent when empty |
| `person.<slug>` | A person card (instead of `card.<id>`; it needs no keep or dismiss) |
| `person.<slug>.note`, `person.<slug>.notes` *(w21)* | On a person card in the feed (an earlier session's: `earlier.<session>.<id>.note`): NOTE, label `Note on <name>`, value `offered` on a card offered for a CHAT note, else empty; its newest note, label the words, value `kept`, `waiting`, `old_server` or `refused` |
| `full.notes`, `full.note`, `full.note.<n>`, `full.notes.more` *(w21)* | On a person's page: NOTES (value how many in all), NOTE, each note shown (label its words, value its state), MORE |
| `note.view`, `note.name`, `note.field`, `note.save`, `note.cancel`, `note.count`, `note.hint` *(w21)* | The NOTE field; `note.hint` the line under it (value `failed` when a save could not be written) |
| `people.open`, `people.view`, `people.row.<slug>`, `people.empty` *(w21)* | The Menu's People row (value as shown), the view, a row (a key: its name, tag and notes read as one; value `met` or `noted`), the empty view |
| `chat.message.<n>.note` *(w21)* | NOTE on a person answered in a conversation (the message's value `person`) |
| `<card>.rest` *(w7)* | *(w13)* Gone. REST on a stage card, `<card>` its own identifier (`card.<id>`, `person.<slug>`, `said.<id>`; off while that line is said): label `Rest` |
| `person.<slug>.time`, `person.<slug>.status` *(w7)* | On a person card: when it came (`HH:mm`); its `status` as written, absent when null |
| `tile.<id>` *(w7)* | *(w13)* Gone, with the strip. A card in the strip: label its subject, value its time (`HH:mm`); a tap opens it in full. Inside it `tile.<id>.subject`, `.time` and, for a person with a status, `.status` |
| `feedback.<id>.state` *(w7)* | The line under the feedback keys: label as shown, value `open`, `choosing` (a side alone, waiting), `sending` (gone or waiting to go, not acknowledged), `sent` or `failed`. On a person among several, present only once the feedback goes. From `sending` on, the keys are disabled and keep their values |
| `full.card`, `full.close` *(w7)* | The card open in full, present only while open (label its subject, value its id); CLOSE. While open, nothing it covers is in the accessibility tree. Every identifier in it starts with `full.`, but for its `feedback.<id>` keys *(w13)* The card's page over the whole screen (value its id, `new` for CHAT on the listening page); CLOSE at its top left |
| `full.photo`, `full.name`, `full.status`, `full.status_note`, `full.listed_as`, `full.speaking`, `full.one_line`, `full.opener.<n>`, `full.talk.<n>`, `full.site_profile`, `full.lately`, `full.link.<n>`, `full.heard` *(w7)* | A person in full: each part, absent when there is nothing to show; label its text (`full.heard` the line that named them, in quotes) |
| `full.dossier` *(w7)* | The dossier's opening: value `loading` or `shown`, label its text; absent when there is none |
| `full.text`, `full.before` *(w7)* | Any other card in full: its text, and each of up to 4 lines before it, oldest first |
| `full.asks` *(w7)* | In the full card's top line, while a proposal waits under it; *(w16)* on a card's page, only one not drawn in its conversation, as a tag that closes the page (label `ASK WAITING · CLOSE`); `full.sessions` is the same tag |
| `chat.offer.<n>` *(w16)* | On a card's page, under message `n` when it is a proposal: the key's place; value `waiting` (*(F61)* SAY OUT LOUD, `proposal.<id>.accept`, inside it), `saying` (STOP, `proposal.<id>.stop`, inside it, from the press), `said`, `stopped` or `over` |
| `person.<slug>.countdown`, `full.countdown` *(w12)* | The countdown at the end of the speaking line, on the stage and in full: label as shown (`in 1 h 25 min`, `now`, `ended`), value the line's state; absent for a `speaking` line as written |
| `full.button.<n>` *(w12)* | The link keys at the top of a person in full, in order (n from 0; its icon inside, `full.icon.<kind>`): label the key's kind (`Profile`, `Talk`, or `Talk 1`, `Talk 2` when there are several, `X`, `Site`, `GitHub` ...), value the address it opens |
| `full.link.<n>` *(w12)* | Every link written out, in the keys' order: label its label as the server wrote it (else its address), value the address it opens |
| `full.handles` *(w12)* | The `handles` line as written, under the links, when the server sent no `links` |
| `full.talk.<n>` *(w12)* | One talk in full: label `<DAY TIMES · STAGE> · <COUNTDOWN>, <title>, <description>` (as in `Today 8:00 PM to 8:30 PM · Stage 2 · in 1 h 25 min`, in capitals); inside it `full.talk.<n>.countdown` (label the countdown) and `full.talk.<n>.title` (the title, when the talk has a page: value its address, a tap opens it) |
| `full.x_bio` *(w12)* | Their bio on X, inside `full.site_profile` (whose label now ends with it) |
| `full.heard_as` *(w12)* | "Heard as <words>", small, under the line that named them |
| `full.work`, `full.work.name`, `full.work.search`, `full.work.ask`, `full.work.notice`, `full.work.cancel` *(w12)* | A named work's panel (label its name): the name; SEARCH; ASK FAMILIAR; why an ask was not sent (label empty until then); CANCEL |
| `full.web` *(w12)* | Debug builds only: the address the Safari view was last given (value), as it draws out of the app's reach |
| `menu.open` *(w13)* | The Menu key (top line, and the start screen): value `open` while the Menu, Transcript or Tech shows, else `closed`; a tap opens the Menu, or closes what is open. Since Dec 3, 8:35 AM the Menu's sheet covers it: absent while the sheet rests |
| `menu.view`, `menu.back`, `drawer.close` *(w13)* | The Menu's sheet over the whole screen, its bar included (the start screen's too); `← MENU` over Transcript and Tech; the Menu's ✕ CLOSE (Transcript and Tech have `← MENU` in its place; *(w16)* the Transcript a tap on the words brought down has ✕ CLOSE) |
| `setting.cards.vertical`, `.sideways`, `setting.words.on`, `.off`, `setting.screen.auto`, `.on`, `setting.spoken.ask`, `.never` *(w13)* | The Menu's cells: value `on` for the chosen one. `setting.<row>.help`: the line under the row's name |
| `menu.version`, `menu.server` *(w13)* | The Menu's last line: label as shown (`FAMILIAR 0.8 (1) · GREGOROVICH`; `ATLAS :8795 · LINK LIVE`) |
| `feed` *(w13)* | The feed: value the card in view (`<id>`, an earlier session's `<session>/<id>`), `listening` on the listening page |
| `feed.latest`, `feed.undo`, `session.mark` *(w13)* | `↑ LATEST` (label `Latest` or `<n> new`, *(w15)* `Leave?` while an ask he has not answered lies above the card in view; value the count); `↩ CLOSED · UNDO`; the line between two sessions (label as shown) |
| `<card>.close`, `<card>.head`, `<card>.text`, `<card>.thread` *(w13)* | On a feed card (`<card>` its identifier): ✕; its head (label its kind and time); a card of words' text; its conversation's line (label as shown: the agent, then `thinking`, `waiting for the link`, `no answer` or the replies; value `fresh` or `seen`) |
| `<card>.read_all`, `<card>.to_say`, `full.rating`, `full.to_say` *(D2)* | READ ALL on a feed card whose words run past its lines (label `Read all · <n> words`; `<card>.text`'s value `clamped`, else `whole`); TO SAY in a feed card's head; on a card's page, the pinned row of rating keys, and TO SAY over the words (`full.text`'s value the size, `28` or `21`) |
| `earlier.<session>.<id>` *(w13)* | An earlier session's card in the feed (its parts and feedback keys take the same stem: `feedback.earlier.<session>.<id>.<verdict>`) |
| `chat.open` *(w13)* | CHAT under the feed (off the record: off) |
| `highlight.keep` *(w22)* | HIGHLIGHT, between CHAT and `leave.open` (CHAT · HIGHLIGHT · MY CARD, one row; `leave.open` 112 x 42 and reading MY CARD, the other two 125 on a 402-pt phone; `leave.open`'s label stays `Share my contact`). Value `ready`, `kept` or `off` (off the record, or ending: off). A press sends `highlight` {`id`: `h` and 16 hex digits, `at`, `sample`, `via`: `phone`} after the audio before it; for 3 s the key reads KEPT and the time on a 12-hour clock (label `Kept 2:14`) and takes no second press. The phone keeps the press on disk and sends it on every link until a `card` carries its `id` as `highlight`, or an `error` names it as `ref`. The `mark` card that carries it does not buzz; another card that carries it goes right under that `mark` card in the feed, `↳` before its kind |
| `chat.field`, `chat.send`, `chat.message.<n>`, `chat.status`, `chat.again` *(w13)* | On a card's page: the box; SEND; each message (n from 0; label its text, value `you`, `listener` or `notice`); while an answer is on its way, `GREGOROVICH · THINKING · 0:02` (the agent the question was asked of; `waiting for the link`, `sending` or `paused` while the clock is stopped, with no time); ASK AGAIN after a notice. A question unanswered 45 s on a live link on the record, refused by an `error` with its `ref`, or left when the session ends is settled on the phone by a notice of its own (id `phone/<ref>`): "No answer: it took too long", "No answer: the session ended", or the `error`'s words |
| `full.kind`, `full.more` *(w13)* | On a card's page: its kind and time; MORE (value `coming` only while one is asked, `here`, `failed`, `off`, or `none` when none is asked on the record, label its text when here) |
| `transcript.view`, `transcript.chat`, `tech.cards`, `tech.screen` *(w13)* | The Transcript; a typed or answered message in it (value its tag); Tech's rows for the Menu's Cards and Screen |
| `proposal.<id>`, `proposal.<id>.accept`, `proposal.<id>.dismiss` | A line the agent asks to say aloud; `proposal.<id>`'s label is the proposal's text, exactly as the server sent it. *(w5)* `.dismiss` is gone (the six ratings sit under it); a proposal also leaves when its `speak` arrives, as `said.<id>`. *(w16)* On a card's page (the stage out of the tree) `proposal.<id>.accept` is the SAY IT in `chat.offer.<n>`. *(F61)* `.accept` is SAY OUT LOUD (label `Say out loud`); from the press until its line ends `.stop` (label `Stop`) is in its place, and an accepted proposal stays on the stage while its line is said, leaving when it ends or is stopped. *(A3; SA1)* It stays, STOP in its key (on its page too), even when its `proposal_closed` comes before its `speak` (held on the way, or owed until a resume); with no line within `keep_wait` and 5 s of the press it leaves (the page reads NOT SAID). The stage draws its offers oldest first, each in its own slot, so one whose line comes never moves another's key; `.stop` takes no tap for 0.3 s after the press |
| `leave.open` *(w14)* | LEAVE, the bottom row's first key, at the far end from END, at least 44 pt wide (label `Leave my card`); *(w13)* in 0.8 SHARE MY CONTACT at the right of the CHAT band (label `Share my contact`) |
| `full.leave` *(w14)* | MY CARD, last among a person's link keys in full (label `My card`); *(w13)* MY QR, pinned at the right end of the one row of link keys (label `Share my contact with <name>`) |
| `leave.sheet` *(w14)* | The leave sheet, present only while open; value `composing`, `ready`, `failed`, `code`, `off_record` or `unavailable` |
| `leave.line` *(w14)* | The line's field; value its text (while composing, the head) |
| `leave.status` *(w14)* | What is happening, or why there is no line or no card (label) |
| `leave.again`, `leave.show`, `leave.edit`, `leave.done`, `leave.close` *(w14)* | AGAIN, SHOW CODE, EDIT, DONE, CLOSE |
| `leave.code`, `leave.name`, `leave.note` *(w14)* | The code (label `Contact code`; Debug builds: value the vCard it holds); his name under it; the line under that (absent with no line) |
| `share.code`, `share.title`, `share.caption`, `share.status`, `share.done` *(w14)* | `ShareCode` for other callers (Debug builds: `share.code`'s value is the string it holds) |
| `schedule.open` *(w16)* | The Menu's Schedule row (and the start screen's panel's): label `Schedule`, value as shown (`2 ON NOW`, `NEXT 4:00 PM`, `NEXT FRI 2:45 PM`, `ENDED`, `NOT ON THIS PHONE`) |
| `schedule.view`, `schedule.label`, `schedule.empty`, `schedule.asof` *(w16)* | The Schedule, present while it shows and no page covers it (value the day shown, `2026-12-05`); the bar's right label (`SCHEDULE · SAT`); the empty state; the last line (label as shown). `menu.back` is its `← MENU` |
| `schedule.day.<yyyy-mm-dd>` *(w16)* | A day's cell: label the day's name, value `on` for the day shown, else `off` |
| `schedule.days` *(w16)* | The days' band: value the day whose cell carries today's square on the conference's clock (`2026-12-05`), empty when today is none of the programme's days. It follows the clock (at midnight) while the Schedule is open; the cells' `on` does not |
| `schedule.zone.<kind>` *(w16)* | A zone's caption (`earlier`, `now`, `next`, `later`, or `day` for another day's one zone): label as shown with its letter (`A · NOW · 2`), value its row count |
| `schedule.row.<id>` *(w16)* | A session's row: label its title, value what it was when the list was drawn (`now`, `next`, `later`, `ended`; it holds while the Schedule is open). The captions, rows and last line lie in the list's scroll view: XCUITest reaches them; a hostless probe does not (SwiftUI's scroll view vends no children there) and reads `ScheduleListBody`, the list's content, hosted alone on the same model |
| `schedule.row.<id>.countdown`, `schedule.row.<id>.more` *(w16)* | The row's countdown: label as shown (`IN 12 MIN`, `NOW`, `ENDED`), value `upcoming`, `now` or `ended`; the count of names that do not fit, a key that shows them (label `2 more`; `first names` where it reads `←`) |
| `schedule.row.<id>.person.<slug>` *(w16)* | What opens that person's page from the row: their name, or the whole row when exactly one person is on it (but the My day box's column) |
| `schedule.row.<id>.pick` *(w16)* | The row's My day box, a button: label `My day, <title>`, value `picked` or `not picked`; the row's right 44 pt at its whole height. Absent on a To be announced row and on every row while the server's route is off (a 404 heard); not enabled on an ended row |
| `schedule.updated` *(w16)* | `↑ UPDATED`, present only while a newer programme is held than the one drawn: in the sheet's bar, in `schedule.label`'s place (absent while it shows), 56 pt high |
| `talk.signal` *(w16, talk signals)* | The row under a card of the current session that carries `signal` (`FAMILIAR_TALK_SIGNAL`), 44 pt, full width, 12 under the card's text in the feed and on the card's page, in the same frame whatever it reads. Value `start` (label `Start the talk`; a button: sends `mode` `talk` with `talk`, in talk mode too), `end` (label `End the talk`; a button on the card of the talk he started while the mode is `talk`: sends `mode` `casual` with `talk`) or `over` (label `Talk over`; the words TALK OVER in the second ink, not a button). A tap does nothing for 0.8 s after the feed moved the card by itself, or after a card took the place of the page's (Rule 8), nor when the row reads otherwise than as it was drawn. Absent on a card of an earlier session and with no live session. The phone keeps the talk started in its session file (`started_talk`, beside `mode_now`; each kept `mode` tap carries its `talk`), so a relaunch offline still reads END on that card; it follows `status` `talk` while none of his mode taps wait |
| `menu.converse` *(w22 C2)* | Conversation mode, the phone's side (the server's: "Day 2 (w22)", C). The Menu's last row, 44 pt, right under END SESSION's line (16 pt from END SESSION, the line's words between, a hairline on the row's top; the line is 16 pt, was 20 with 8 under it, and the last line 20 pt, was 24, so the Menu fits a 402 x 874 phone with FEEDBACK's row and no scroll), not a link row (it opens no view in the Menu's place, so not `.open`): label `Talk with GregorOvich`, the session's agent; value `For a guest`, or why it cannot open: `Off the record`, `No session`. A tap closes the Menu, sends `converse` {`id`: `v` and 16 hex digits, `on`: true, `agent`, `at`} and puts the guest screen over every screen. Turns wait for the server's `converse` {`id`, `state`: `open`}. A turn is a `say` {`text`, `ref`, `converse`: the id, `heard`, `at`}, kept and sent on every link until a card or `error` with its `ref` settles it: the words the phone's own recognizer heard since the last turn, once 1.5 s pass with no new word (`heard` true; read from the results the screen is given, so neither the audio session nor the recognizer changes; words that are all in the turn just sent, re-heard within 4 s, are dropped; word times are the session's, so they start again at each Start), or SEND (what was typed, `heard` false; with nothing typed, the words heard). While the box is being typed in, a pause sends nothing. A card with `converse`, or with the `ref` of one of its turns, goes to the guest screen and never to the feed (one naming another conversation is dropped; `who` `guest` is not drawn), is sent `rendered` at once either way, and settles every turn its `ref` and `refs` name. It ends on END (`converse` `on` false; the screen goes at once), the app leaving the front (the same: a guest reads the answers, so a pocketed phone's room is never turns), the server's `converse` `closed` (the screen reads ENDED with its `reason` in words for 8 s, then goes; no `on` false is sent), going off the record (`on` false; ENDED), an `error` `converse_closed` on a turn, an `error` naming `converse` while it opens (a server without it), no `open` within 20 s, 100 s with no turn, answer or word (`on` false), and the session's end. Recording never stops for it |
| `converse.view`, `converse.end`, `converse.state`, `converse.notice`, `converse.answer`, `converse.earlier`, `converse.guest`, `converse.notice.line`, `converse.heard`, `converse.field`, `converse.send` *(w22 C2)* | The guest screen (present while it shows); END, 132 x 56 in the accent at the top right (label `End the conversation`; `Close` on ENDED); its state line (value `opening`, `open` or `ended`; label as shown); the one-line notice ("You're talking with GregorOvich, an AI, through Atin's phone. This is recorded."); the newest answer, in 28 pt (label its time and text); an earlier answer; a turn (its time, `not sent` once refused, and text); a notice card; the words heard since the last turn (two lines of 20 pt, always); the box (two lines, never up by itself); SEND |

### The conference's rules on the phone *(w15)*

*(the Familiar Captain, Dec 3, 8:29 AM, relaying Atin: "keep it as a normal recording for everything prior to that")*
Nothing before a leave is sealed, struck or purged. *(Atin, Dec 3, 9:16 AM: "I'd rather those sorts of state change
actions require user interface on a card")* A speaker's request, heard or on the schedule, puts one card in the feed
with LEAVE and STAY; the phone never leaves on its own.

- **The watch.** The phone's own words (w6's recognizer, on the device: it needs no connection) are read, each
  *final* result after the last 12 words of the final results before it, against `no_ais.json` (bundled); a volatile
  result (words that may still change) never acts *(review)*. *(review of 5f848f6)* If the bundled list cannot be read,
  six strict patterns in `Rules.swift` stand in, each an AI word and a request about its presence in one clause, never
  a bare "no agents" or "no recording" (`scripts/no_ais/fallback.py` reads them against the server's corpora: no
  ordinary line leaves, most requests do). The recognizer runs with the recording, not with the
  screen: locked or in the background it goes on, and the session's engine reads it there *(review)*. *(w15)* A
  request heard on the record, the session not ending, raises the ask card (`by` `phone`, its `heard`, `at` when the
  phone heard it), offline too, and does nothing else: still on the record, still recording. The words stay display
  only, but for `heard`.
- *(w15)* **The ask card** (`kind` `no_ais_ask`, the phone's own card: never rated, never reported `rendered`, kept in
  the feed's file with its answer). It comes from the watch and from a `no_ais_ask` event (`by` `server` or `schedule`;
  `requested_at`, else the event's `at`, is the ask's `at`). *(review of 49b7993)* One request, one card, by when it was
  made, never when it arrived: an ask that is the same request as one this session already raised (open, answered or
  closed) raises no card, haptic or notification. An ask with the `id` of one already raised is that ask: the server
  holds an unanswered ask and replays it, the same event with the same `id`, to a phone that resumes. A speech ask
  (`phone` or `server`) is also the same request as a speech ask made within 60 s of it (their `at`s; with one that
  cannot be read, the same `heard`): the phone's own ask and the server's of one request have different ids, and the
  backlog's own reading of a request he already answered is quiet too. A schedule ask with a new `id` is a new ask, the
  same talk's included (the server raises it again once his own pause closed its card unanswered); with no `id` (an
  older server), one for the same talk (`title` and `starts_at`) is the same. An ask the phone never saw is shown as
  any. None comes while off the record or ending; an unanswered card is closed, nothing sent, when the session goes off
  another way, ends, or resumes off the record, and an earlier session's unanswered card is closed when the feed is read
  back. It arrives as any card does (rules 6, 7, 10 and 8's guard) with a strong haptic (`.warning`) in the foreground
  only. Its seams, `rules.card.<id>` (ids `ask1`, `ask2`…; `rules.ask*` is the back key's question), value `open`,
  `left` or `stayed`:
  - `.head` "No AIs · leave? · 14:33" (24-hour, as every head), "No AIs · 14:33" once answered; no head colour.
  - `.text` in the card's own type: the words heard, in quotes ("ai"/"ais" shown as AI/AIs), or the talk's title.
  - `.line`, one mono line: HEARD BY THE PHONE, HEARD IN THE TRANSCRIPT or NO AIS ON THE SCHEDULE, then the talk's
    stage and `UNTIL HH:MM` when known.
  - `.leave` (LEAVE, white, first) and `.stay` (STAY), 40 pt high, in the rating keys' place (no rating keys); ✕
    (`.close`) is STAY while unanswered, and closes an answered card as any card. Answered, the card keeps its size
    and `.answer` stands in the keys' place: "LEFT · 14:33 · OFF THE RECORD" or "STAYED · 14:33".
  - No page: a tap on the card outside its keys does nothing; CHAT with it in view opens a new conversation.
  - While one waits, `full.leave_ask` "Leave? · close" in the accent leads a card page's bar (before every other
    reading), and `menu.leave_ask` the same at the right of the Menu sheet's bar, for the Menu, Transcript and Tech
    (before every other label there too). *(review of 49b7993)* In the feed, moved back above it, `feed.latest` reads
    `↑ LEAVE?` (The feed, above).
  - LEAVE goes off the record as his one tap does, with the reason: `ai_out` `{reason: "no_ais", by, heard, at}`, `at`
    the ask's `at` (when the request was made). STAY sends `no_ais_stay` `{by, heard, at, samples}` in the outbox with
    his other taps (as `badge` is), and nothing else changes. *(R7 offline)* It goes at once, ahead of any audio not
    yet sent, and `samples` is what the phone had recorded at his tap, so the server never asks that backlog's own
    reading of the request again (held behind the backlog, a request early in it could be asked first). *(w15 head B,
    the Merge Captain's verification of bb30816d)* Until the server's `no_ais_stay` event says it has it, the STAY is
    kept with his other taps (an intent of type `no_ais_stay`, its boundary its `samples`): a relaunch sends it again,
    and a span removed from the recording before it lowers its `samples` by what was removed. Each is asked once: the
    answer is kept with the card. *(the Captain's fix 3)* LEAVE and STAY keep rule 8 as ✕ does, per card: inside the
    0.8 s after the feed moved, they act on an ask card the move left where it was, and on no other.
  - *(the Captain's fix 2)* An answer whose request time (`at`) lies inside an off-the-record span the phone knows when
    it goes (the `paused_spans` of any link's `resumed` or `started`, or an `ai_out` to its `ai_in` it was sent live as
    events), widened as the server widens it (1 s before, 10 s after), goes without `heard`; the answer is kept on the
    phone as he gave it.
- *(w15, the Familiar Captain, Dec 3, 9:52 AM)* **The ask's notification.** Each ask card also posts one local
  notification (`AskNotifications`, behind the `AskAlerts` protocol): title "No AIs · leave?", body the card's words,
  the default sound, `interruptionLevel` `.timeSensitive` (no entitlement is added, so iOS delivers it as active),
  category `familiar.no_ais_ask` with one action, LEAVE (`familiar.no_ais_ask.leave`), which runs without opening the
  app or unlocking the phone; no dismiss action (ignoring it is staying). LEAVE there is the card's LEAVE (the same
  `ai_out`, no feed guard); a tap on the notification opens the app with the card in view (any page and the Menu
  closed). In front, the card and its haptic are the alert: the notification waits in the list only. It is removed
  when the card is answered or closed (and at every Start or resume, which also gives the session a new scope: an
  earlier session's notification does nothing). At a Start while notifications were never asked about, after the
  badges' gate and in its place, `notify.gate` shows one line of why (`notify.why`) and one key, `notify.ask`
  (CONTINUE), which brings the system's question once; recording goes on under it. Denied, the card alone, never asked
  again. `FAMILIAR_NOTIFY` (`on`, `off`) sets it for a launch; the UI checks' launches have it off unless they say on.
- **The reason** comes from his LEAVE, `status.ai_out_reason` and an `ai_out` event's `reason` (with its
  `requested_at` and `talk.until`); it is kept in the local session, so a relaunch shows it, and any `ai_in` clears it.
  *(review of 49b7993)* The session's engine alone reads the server's side of it, as it reads the gate, since only it
  knows which of his taps the server has not answered: an `ai_out` event's reason is kept only with the leave it
  echoes (its `requested_at` is the `at` that leave's `ai_out` carried, to the second in any offset; with none, the
  same `by` and `heard`; a leave not yet known takes any), so an earlier LEAVE's echo, come late after his return and
  his own pause, never reasons that pause, and of two leaves only the second's reason, words and talk stay. With no
  leave of his kept, a reason is taken only for a pause no tap of his made (a viewer's). His own plain pause, a plain
  `ai_out` event with no tap of his waiting, and a `status` out with `ai_out_reason` null and no tap waiting clear it.
  *(the verification of 09eea77a, item 3)* A plain report (an `ai_out` event with no reason, a `status` out with
  `ai_out_reason` null) never confirms his LEAVE still waiting, so it neither clears its reason nor lets a viewer's
  `ai_in` after it bring him back on: only an `ai_out` with the reason (or a `status` out for `no_ais`, or one from a
  server that names no reason) confirms it.
  The screen takes what the engine reports only while it still shows what the engine had kept: a tap of his since
  then wins.
  *(w15)* `rules.left_at` is when he left (his LEAVE, or the event's `at`); the request's time stays with it for the
  `ai_out`. *(review)* A reconnect that finds the session out for `no_ais` with no leave known shows the reason with
  no time (`rules.left_at` "Left —") until the leave's own `ai_out` brings its time and the talk: no time is made up.
- **Everything before stays.** The phone keeps the session as recorded: the lines, cards, conversations, MOREs and
  TECH's messages from before the leave, its own recording, and a line said before it that arrives after the leave
  (a backlog) are shown and kept as any other. Nothing is recorded while out. Fields it does not know are ignored.
- **The band's seams** (from the phone's build): `rules.agent` takes the hearing band's oldest line slot (the band holds
  two heard lines); in his own pause it reads "<agent> not listening", dimmed under the plate. A card's page names
  its line `full.noais`. `FAMILIAR_RESET` also clears the day's badge confirmation.
- **The hearing band** (116 pt; W12 Settings' spec, "Places held for other seats"). On the record its first line is
  `rules.agent`, "<agent> listening" (GregorOvich, or Phosphor in her sessions), sans 20 bold in a 24 pt line, in place
  of the oldest heard line. Off the record for `no_ais`, the band's whole face, in place of the plate "OFF THE RECORD ·
  NOTHING IS HEARD" (his own pause keeps the plate): `rules.noais`, "Off the record: a speaker asked for no AIs", sans
  21 bold on two lines (52 pt); under it a 40 pt row, `rules.left_at` at the left ("Left 10:42 AM", mono 12) and, at
  the right, the one key back, `rules.back`, BACK ON THE RECORD, 196 x 40 in the accent, always there. *(w15 with
  w16's words tap)* This face is not the words: no `hearing.open` lies over it, its keys (and the question's below)
  take their own taps, and a tap elsewhere on it opens nothing. A card's page
  covers the band; *(0.8)* its bar's label (`full.noais`, in place of `full.kind`'s "Paused") reads "Paused · no AIs".
- **Coming back** (the Familiar Captain, Dec 3, 8:29 AM: THEY ASKED and FALSE ALARM become one key). BACK ON THE
  RECORD, and the record key's tap while out for `no_ais` (the key is never locked), go back on the record at one
  tap, an `ai_in` kept and sent in order with his other taps, unless the talk is still on: before the talk's
  scheduled end (`talk.until` of the leave's `ai_out`, when known, on the conference's clock), or while the leave
  itself is not yet known (a reconnect's reason before its `ai_out`), the tap asks once, in the notice's own place and
  size, `rules.ask` "A speaker asked for no AIs. Back on the record?", with STAY OFF (`rules.ask.stay`, left) and YES
  (`rules.ask.yes`, right, in the accent), 120 x 40 each, in the row under it; YES goes back on, STAY OFF puts the
  notice back. *(review of 49b7993)* A card's page (whose record key is live) or a drawer over the band closes first,
  as a tap on the ask's notification does, so the question is never asked where it cannot be seen. With no talk
  known (`talk` null; offline, the phone's own leave knows none), or after `until`, there is no question. Coming back
  is only ever his tap; the phone sends no other answer to a leave.
- **The badges.** The day's first Start (the phone's local day) shows `badge.gate` over the live screen until one tap:
  "Are GregorOvich's and Phosphor's badges showing?", BADGES SHOWING (`badge.shown`) or NO BADGE NEEDED HERE
  (`badge.none`). Either sends `badge` `{agents: ["gregorovich", "phosphor"], shown}`. Recording starts at Start as
  always. `FAMILIAR_BADGE` (`on`, `off`) sets it for a launch; the UI checks' launches have it off unless they say on.

## Day 2 (w22)

### D1: longer cards

Card length goes by lane (`protocol.card_words`; the server holds a card to it, `held` `invalid`, and `too_long` is a
reply at or over its lane's limit). No new message, field, event or switch; a phone simply gets longer `text`, line
breaks included in an `answer`.

| Lane | A card is under | The reply is asked for |
|---|---|---|
| An `answer` to a typed line, a direct question (wake words), `more` | 300 words (`LONG_MAX_WORDS`) | 30 words or fewer when that answers it; longer when he asks for length or the question needs it, up to 250, the answer first |
| The deeper look; the gate writer's card | 120 words (`ROOM_LONG_WORDS`) | up to 110 when the thought needs it, the point in the first sentence |
| Every other card of the room's (the quick model's, the composer's), a line to say in any lane, an app question's answer, notices and cards the server writes | 40 words (`CARD_MAX_WORDS`), as before | as before |

- A typed or direct reply of 40 words or more is an `answer`, whatever kind it said: read, never offered to be said nor
  put as a question for him. One over 300 is asked for once more (typed lines), then cut to whole sentences.
- At a gate the writer reads its own copy of the turn, which ends with `canon.WRITER_NOTE` (how long its card may
  run); the quick model's request of that moment has none. The conversation keeps the writer's copy whichever reply
  stands (later requests of either model read that turn as history), so the next writer request replays what the writer
  read and its cache holds (w19). With no composer one model is asked and its card is under 40 words, as before.
- A long card of the writer's or the look's that reads as a safety card is screened as any (Safety cards): a deeper
  model wrote it, so outside the quiet time it shows, whole.
- The listening frame's format line says "under 40 words", and that a `text` runs longer only where a note in a turn
  says so. The canon is untouched.
- The marks that say a card's lane (`long`, `room_long`) are the listener's to the server and are not sent; `deep` is
  sent as before.

### D3: feedback

*(w22 D3)* The FEEDBACK key (Atin, day one: he could not find how to send feedback): a row of the Menu (the first that
opens a view), a key on a card's page and a switch on CHAT. His phrases (w12, d1) work as before.

- Client `feedback`: `ref` (1 to 64 of `[A-Za-z0-9_-]`: the phone's own id for this item), `text` (his words,
  trimmed, non-empty), `about` (optional: the card he wrote it on, `{id, kind, text}` as a `say`'s; a longer `text`
  is cut to 2,000 characters), `at` (optional: when he wrote it, ISO 8601 with its offset; else now), `session_id`
  (optional: the session he wrote it in; else the link's).
- Needs no session: taken on any link, as a `note` is (the phone sends its items on one of their own). No model is
  asked, nothing goes to a session's feed or `cards.jsonl`, and it is taken off the record and after a stop.
- Kept in `feedback.jsonl` of the session `session_id` names (any realm), else of the link's, else (no session, or one
  the server does not know) in the realm's own file, `$FAMILIAR_HOME/personal/feedback.jsonl`. One row per `ref` in
  that file: a resend is kept no second time and answered again. A row is as w12's, with `source` `key`, `ref`,
  `about` when given, `lines` empty, and `before`: the session's final lines transcribed in the 120 s before `at`,
  at most 3. Rows from a phrase keep `source` `spoken` or `typed`.
- Answered to the sender alone: a `card` `{id: "fb-<ref>", kind: "feedback", text: "Noted for the Captain: ...",
  emitted_at, ref}`. A message missing `ref` or `text`, or with an `about`, `at` or `session_id` of the wrong shape, is
  `bad_message` (with the `ref` when it was valid) and keeps nothing; one the server could not write is
  `bad_message` with no `ref`, and the phone sends it again. A server before w22 answers `bad_message` ("unknown
  message type 'feedback'", no `ref`): the phone keeps the item and sends it later.
- `familiar feedback` lists items from sessions and from the realm's own file (`(no session)`; `session_id` null in
  `--json`), says where each came from (`FEEDBACK key`, `said`, `typed`) and, under one sent with a card, that card.
- The app: **FEEDBACK** is the Menu's first link row (`feedback.open`, its value what waits on the phone), live and on
  the start screen's Menu; it opens in the Menu's place (`feedback.view`, `← MENU`, bar FEEDBACK) a box
  (`feedback.field`) with the keyboard up, SEND (`feedback.send`) and the last three items, newest first
  (`feedback.item.<n>`, value `waiting`, `old_server`, `refused` or `noted`). A card's page and CHAT's have FEEDBACK in
  the box's row (`chat.feedback`, value `on` or `off`): on, SEND sends the line to the Captain and not the agent, with
  the page's card (CHAT's pages: none), off the record too; the key goes off, and the line beside it (`chat.to`) says
  what became of it. Until SEND, the key stays with the page's unsent line, closed and opened again. Items are written to `Application Support/Familiar/feedback.json` (out of backup) and go on a link
  of their own at SEND, launch, front and each session link, and again after no answer (30 s, doubling to 5 minutes).
  The confirming card comes into the live session's feed with no buzz; it is the phone's from then on (never rated,
  never `rendered`).

### H: HIGHLIGHT

One press keeps "what caught my eye" (`familiar/highlight.py`; the server, H1).

- **Client `highlight`** `{id, at, sample, via}`: `id` the press's own (`h…`, 1 to 64 of A-Z, a-z, 0-9, _ and -),
  `at` the tap by the phone's clock (ISO 8601 with its offset; one that cannot be read, or lies more than a minute
  ahead, is replaced by the server's clock, never refused), `sample` where the phone's recording stood at the tap (a
  JSON number of samples, 0 or more), `via` `phone` (the key, the default) or `shortcut` (H3). The phone sends it
  behind the audio recorded before it, as `mode`, and again on every new link (and after a relaunch) until a card
  carries `highlight` equal to its `id` or an `error` carries `ref` equal to it (the seam with H2, the Captain, Sat
  Dec 5). A malformed one, or one for a session that has stopped, is refused `bad_message` with `ref` its `id`: the
  phone lets it go. One with no session yet is refused without `ref` (it comes again after the resume). One `id` is
  taken once per session, a revived one included (its ids are read from `marks.jsonl` and its `mark` cards): sent
  again, it is kept no second time and is answered, to its sender alone, with the `mark` card it was answered with
  (nothing while that card still waits for the record).
- **What it keeps.** `HIGHLIGHT_S` (60 s) back from the tap on the session's clock (time off the record counts), widened
  back to the start of the line under way then, plus the line under way at the tap; never a line begun after it, nor
  his words to the app. Its place in the audio is the earliest known: `sample`, or where the stored audio stands. The
  server waits for the line under way at the tap to arrive final (the Captain, Sat Dec 5): until the newest final line
  ends past the tap, or, with no voice at the tap, until the audio transcribed is 13 s past it (`CUT_S`: the
  speech-to-text cuts within 12 s), at most 20 s (`WAIT_S`) from when the transcriber reaches the tap (a press sent
  with a backlog after a time offline waits for its audio to be transcribed; at most 10 minutes from the press,
  `CATCH_S`), or until he goes off the record or the session stops; then it reads the stretch. The deeper look takes
  the lines whose middle lies in the stretch (its lines may be the phone's own, cut a little apart from Atlas's).
- **At once, a `mark` card**: `Highlighted 2:14 PM · the last minute`, with `highlight` (the press's id) and `span`
  `{from, to}`, the minute back from `at` (local ISO 8601). It is no card of the room's: the deeper look never lists it.
- **A `marks.jsonl` row** once the stretch is read: `at` (the tap), `said` (seconds on the session's clock), `audio`
  (its place in the stored audio), `source` `tap` ("mark that" rows keep `spoken` or `typed`), `via`, `highlight`,
  `span` `{from, to}` (the stretch kept, local, told from `at`), `lines` (the final lines kept, oldest first, `{id, at,
  text, audio_start, audio_end}`), `text` `""`, `line` null and `before` `[]`. `familiar marks` lists presses beside
  his spoken marks (`· tap ·`, `HIGHLIGHT (via)`, the stretch's times and lines).
- **Then the deeper look**, at once, whatever his `deep` says (`off` included), outside the dial's gap and nudges: one
  request (`requests.jsonl` `trigger` and `step` `highlight`, with `highlight`) whose user turn is a look's (the clock,
  the mode, his notes, the cards shown), then the conversation before the stretch and the stretch itself as
  `<atin_highlighted from=mm:ss to=mm:ss>` (the transcript's own times), and the ask `deep.HIGHLIGHT_ASK`. It takes the
  lines as the look holds them (a claim or a Chatham House span already out), waits for a look already under way,
  never begins while a no-AIs ask waits, and is held `off_record` like a look's. Its card is a deeper card (`deep`,
  `facet`) that also carries `highlight`: the phone threads it under the `mark` card. The `listener` trigger is
  `highlight` (it sends `thinking` and `done`, unlike a look on the clock). Its spend counts toward the hour's ceiling,
  which it does not obey until the hour's looks cost twice it (a stuck key); a revived session counts the last hour's
  press looks as a look's. Turning `deep` off never closes it. With FAMILIAR_DEEP off there is no look: the row and
  the `mark` card alone. A stretch with no lines asks nothing, and owes the dial no gap.
- **Off the record** a press keeps nothing: no row, no look. Once he is back on the record its `mark` card says so:
  `Highlight at 2:14 PM not kept: you were off the record.`, with `highlight` and no `span`. The press's id and time
  are kept in session.json (`highlights_off`, `[{id, at}]`), so a revived session takes its resend as no new press and
  still owes its card: at his return, or at its next resend if he is back on the record already.
- **From the locked phone** (H3): `HighlightIntent`, an AppIntent in the app target offered as an App Shortcut (the
  Action button; Siri: "Highlight in Familiar"), never opens the app and presses the same key (`AppModel.highlight`,
  `via` `shortcut`). It answers with the key's words (`Kept 2:14`), or `Familiar isn't recording` when no session
  records (none, one ending, or off the record), and then sends nothing.

### T1: talk detection

The room decides when a talk begins and ends; the programme only says which talk it is (Atin's day-one notes, Dec 4:
a START lapsed seconds before its talk, a "Still in" came 46 minutes early, one talk's START held through the next,
and talk mode naming no talk held for hours). `familiar/room_talk.py`.

- **Switch.** `FAMILIAR_ROOM_TALK`: `offer` (the deploy's default until Atin rules on Q1), `on`, or `off` (also
  unset): the programme's clock alone, every card and request as before. Any other value stops `serve` at start; the
  start logs `room_talk` with the mode. It rides on `FAMILIAR_TALK_SIGNAL`: with that off, this is off too.
- **What the room says.** One of three states: `talk` (one voice holds the floor), `qa` (a talk's question time),
  `between` (conversation: a break, a meal, the minutes between talks). Its clock is the session's stored audio (a
  line's `audio_end`), as the energy meter's is.
- **Cues** come from Atlas's final lines and the phone's taken `words` (never his words to the app): an introduction
  (`please welcome ...`, `our next speaker ...`, with the capitalised name after it), applause as speech-to-text marks
  it (`[Applause]`), thanks that close a talk (`thank you all so much`), an invitation to questions. A cue alone
  changes nothing.
- **Reads** (listener trigger `room_talk`): Claude Haiku 5.5 reads the last 3 minutes of Atlas's lines (no system
  prompt; at least 20 words, else no request) once a minute of audio while the room is unsure (a cue waits for reads,
  or the reads disagree with the state), every 3 minutes otherwise, and answers `{now, introduced, applause, thanks}`:
  `now` one of `talk` `qa` `conversation` `unclear` for the newest minute; the rest are cues it saw (an introduction
  phrased in words no rule knows still counts). Each read is a `listener` request (`thinking`, then `done` with
  outcome `pass`, `error`, or `held` with `off_record` or `stopped`; one call) and a requests.jsonl row with `trigger`
  `room_talk`, `step` `read`, `now`, `introduced` (true or false: never the name), `applause`, `thanks`, `t`, `words`,
  `usd`: what it said of the room, never the room's words. None off the record (a read that ran across his leave
  changes nothing), and none once a session's reads cost $0.10 in the last hour. With `serve --listener fake`, a fake
  reader (no network); with `off`, no reads, so the room never changes. About $0.0002 a read.
- **Hysteresis.** A start needs an introduction or applause, then 2 reads of `talk` or `qa` whose window ends at least
  30 s after it; 2 reads of `conversation` drop it, and so do 7 minutes with no answer. An end needs applause or thanks,
  then 3 reads of `conversation`; a read of `talk` whose window ends at least 30 s after it drops it. An earlier one
  (the talk's last minutes, or the talk going on after mid-talk applause) keeps it, and the end then needs 5 reads of
  `conversation`, so a few minutes of the room turning to itself mid-talk end nothing. An end cue waits 7 minutes from
  its first read of `conversation` (minutes too quiet to read do not count against it). A talk closed on applause or
  thanks (not its Q&A) is reopened as it was when 2 reads of `talk` come within 7 minutes of the close with no
  introduction heard since, unless its programme slot is over (shifted by as much as it began late, up to 15 minutes)
  or another programme talk's slot has begun since its end cue (a talk the programme does not name: the 7 minutes
  only): mid-talk applause, then the room turned to itself, and the talk went on. A reopened talk of the programme
  (its Q&A too) ends at the start of the first programme talk's slot later than its own, `between` with that start
  as its `at` and the cue that first closed it as its `by`, and the programme's clock takes over (that slot's card,
  the models' note): the next speaker, begun early inside the closed talk's slot with no introduction heard, is named
  as the closed talk at most until then (Astra on 6f109394, item 3), and a talk that truly ran on loses its name
  there, as with the room off. A revived session keeps the bound. Any tap of his drops a reopen, a
  tap that changes no mode included (the same mode again), and makes the room quiet. Or a new introduction that names another talk of the
  programme, or another speaker within 5 minutes of the talk's applause or thanks, with its 2 reads: the old talk ends
  there and the new one begins (an introduction that names nobody new, or a panel's speaker, is part of the talk).
  *(w22 T1-17)* When the old talk's applause or thanks was still waiting at the introduction (no read of the talk
  since outlived it; its 7 minutes may have run out unread, a changeover too quiet to read), the old talk ends at that
  cue instead: a `between` of its own there, just before the new talk's event, and nothing is offered for it (the new
  talk is; the verifier of T1b, K4b). Not when a read of the old talk's question time came after the introduction
  (from its 30 s on): the talk went on, and ends at the new start (Astra on 97821f90, item 1). A
  line's applause and thanks are taken before its introduction, and so are a read's; a read that hears applause or
  thanks also opens the next talk from an introduction in its window that was taken as part of the talk (a first
  name after a bare "Thank you."). An introduction that names a programme talk opens it when the room's own talk
  (not one his tap began) named none. In a talk, the next one is confirmed only by reads of `talk`: a read of `qa`
  is the talk's own question time (someone introduced to ask a question is no new talk), and drops an introduction
  heard while the room said `talk` that named no programme talk; one heard in question time waits for its reads
  (the next speaker may open with a question to the room). 10 reads of `conversation`
  in a row end a talk whose end was never heard (`by`
  `read`). 2 reads of `qa` in a row (1 after an invitation to questions) are its question time.
- **Which talk.** An introduction's words are matched to the programme's talks (those that get a card) starting within
  90 minutes of it, or on then: the speaker's full name, or a name the people file says sounds like it, or the surname
  of 4 letters or more; the nearest start wins a tie. The schedule says which talk, never when. *(w22 T1-28)* With
  none of those, the introduced name alone (never the rest of the line) names the talk on then that has a speaker of
  that first name, or of that one-word `sounds_like` entry, when no other talk within the 90 minutes has one ("next
  up we have Wren"): the name said picks the talk and its stage, never the stage he was last found at (Dec 5, 11:30).
  Only for an introduction heard while the room says no talk is on, or at the start of the next talk a close let
  through; one heard in a talk ("thrilled to have Wren here") opens nothing by a first name. *(-28b)* Only when the
  introduced name, to the end of its sentence, is that one word alone (`Wren Bell` names no talk of Wren Ito's;
  `Wren. It`, a name run on into the next sentence, is Wren), and only at the time it was
  said: an introduction a read reports is matched, and its talk begins, at the line that holds the name, never at
  the read's time. *(-28c)* For a rule's introduction, only a name in its own sentence counts (`please welcome our
  panel. Will you take your seats?` gives no first name). A read's is placed at the newest line in its window that
  holds the name, never an older one: chat that named the speaker before the introduction stays out of the talk.
  *(-31)* A first name speech-to-text wrote in lowercase counts too (`our next speaker wren will be up`), unless that
  word is a verb or a common word as well as a name (`will`, `grace`): those name no talk.
- **One END** (Captain's ruling, Dec 5, 1:16 AM: "Never two ENDs"). With the switch `offer` or `on`, an END always
  leaves talk mode for `casual`, whoever started talk mode (his tap or the room) and whether or not a talk was named
  since: NEVER, then a START (his on a card, or the room's switch under `on`), then END is `casual`, never NEVER
  again. No `mode` event carries `never` then. With the switch off, the `mode` message's NEVER return stands.
- **His tap wins.** His START (talk mode, by any key) and END (casual) are the room's word at once (`by` `tap`), and
  for 10 minutes of audio after any tap of his the room offers and switches nothing: a start or end it hears then is
  offered after, if the room still says it.
- **Event `room_talk`** `{state, at, by, speaker?, talk?, decided_at?, bound?, record_only?, until?}`: `at` when its cue was heard (talk clock, ISO
  8601), `by` `intro` `applause` `thanks` `read` `tap` or `resumed`, `speaker` the introduced name as written, `talk`
  the programme talk matched. `resumed`: the talk the `between` just above closed goes on (the same talk, its `at` the
  same as when it began): read the two as one talk. Only within 7 minutes of the close, never after someone was
  introduced, and for a programme talk never past its slot (shifted as late as it began) nor once a slot later than
  its own has begun, before its end cue or after. *(w22 T1-15)* `decided_at` (talk clock, ISO 8601), on a `between`
  that closed a talk on applause or thanks which reads of a talk may still reopen: the read that decided the close,
  the 7 minutes' start (*(w22 T1-21)* on a close of its question time as well, which nothing reopens: a revive's
  re-hold weighs his tap against it; Astra on 78dbb77d, item 2). A revived session takes the room's word up from its last one, and with it a talk that last one
  closed while it could still be reopened (under 7 minutes since its `decided_at`), so the talk going on after the
  revive reopens it as it would have live (Astra on 9c4c0baa, item 2). The events are written in the order the room
  moved: a change the room moved past while it waited for the session (his tap, or a read's own change, recorded
  first) is dropped and logged `room_talk` `step` `stale`, never written after the newer one (item 1). *(w22 T1-17)*
  `bound` (`true`), on the `between` the slot bound writes (a reopened talk ended at the next slot's start): it came
  from the programme's clock, nothing was heard; `by` stays the cue that first closed the talk. A reader of the
  record takes it as no word of the room's (T1b); a revived session never holds it again as a heard end (it only
  asks, as live: Astra on 6cd37167, item 1). A `between` by `intro` right after a `between`: someone was introduced
  while the closed talk could still be reopened, which cancels the reopen (never offered; the room's word stays the
  close above it, and no talk begins until the introduction's reads do), so a revived session never reopens that
  talk (item 2). *(w22 T1-19)* `record_only` (`true`) on the two events the session acts on not at all: that
  introduction's `between`, and K4b's (the old talk's end at its waiting cue, just before the new talk's event; with
  no end cue waiting, *(w22 T1b, read end)* where the old talk's reads stopped: `by` `read`, at the window start of
  its first read of conversation since its last read of talk, when that is before the introduction). A
  revived session holds no end from either (a restart between K4b's two events leaves him as he was; Astra on
  97821f90, item 3); for a reader of the record, K4b's is the old talk's end. A close kept for a reopen is dropped
  at a revive only by a tap of his after its `decided_at` (one between its cue and that read, a START of the same
  talk, leaves it, as live: item 2). *(w22 T1-24)* A talk heard with no cue (no introduction, no applause: one
  voice holds the floor) begins for the record only (the Captain, Dec 5, 1:25 PM, option (a)): `state` `talk`, `by`
  `read`, `talk` the programme talk, `record_only`, at the window start of the first of 3 reads of talk in a row
  (about 3 minutes) while the room says no talk, no cue waits for its reads, no closed talk could reopen and no slot
  bound's end stands. Only while a programme talk is on then at his stage (the stage of the newest talk the room or
  his tap named; with none named, only while one talk is on in all), and named as that talk. It ends, also
  `record_only`, as a talk does: applause or thanks then 3 reads of conversation (`by` the cue, at it), 10 reads of
  conversation with no cue (`by` `read`, where they began), or the next talk's start (its `between` just before, at
  the cue or where its talk reads stopped, as K4b); his START begins his talk, and his END writes a `between` by
  `tap`. *(w22 T1-25)* The first applause or thanks stands, as a talk's end cue does (a later one never moves the
  end; a read of talk 30 s or more after it drops it, one sooner holds it for 5 reads of conversation). An
  introduction that names his tapped talk makes its stage his. It ends by its slot's end plus as late as it began
  (at most 15 minutes, as a reopen may run), `by` `read`, unless its end cue or conversation came first (then
  there, as ever); not while a cue of the room's own waits (its start ends it). *(w22 T1-26)* That end comes
  from the slot bound's look too (`Room.bound`: after every read, a failed one included, and on the server's
  clock), dated at its deadline, so sparse speech, failed reads or the spend ceiling never keep the talk on; and
  no end of it is dated after the start that ends it (a cue a read reports carries the read's clock time). The room's own word stays
  `between` throughout: nothing is offered, switched, held or lapsed on either
  event (no START lapses, no held slot is capped, a held end stays held), and a revived session keeps the talk so
  its end is still written, its own word the event before it, and when it began (its event's `at`). *(D3 Talk
  Start)* With several programme talks on and no stage of his known, it begins naming none (no `talk`), only while
  each of them has an end; its event's `until` (talk clock, ISO 8601) is its end by the programme, fixed as it began
  (the latest of their ends plus as late as it began), so a correction to the programme or a revive never moves it.
  A session that stops while reads of conversation wait in one naming none ends it at its end cue, else at its last
  read of talk (`by` `read`). Its lines reach a page only as the page check allows (Pages, the check).
- **Cards** (`offer`; `notice`, on the record only, each looked at again as it goes out):
  - The room hears a talk begin and he is in none: `A talk has started: <talk>. START?` (`<talk>` its title, its
    speakers, or `a talk by <name>` for a name the programme lacks; none: `A talk has started. START?`). With his START
    in force on another talk: `Now in <talk>? Tap START to move to it.` Each carries `signal` `{talk: "room-<n>", title,
    ends_at, by: "room", schedule_id?}`: an id of its own, never a programme id, so the phone draws START from the
    card's own `ends_at` (2 hours on) however late the talk runs; `schedule_id`, the programme talk it named. The server
    takes that START (`mode` `talk`, `talk` `room-<n>`) while it is the newest room card, and his attended record
    follows `schedule_id` as for a programme START. No card when his START already names that talk, and its slot gets
    no `Scheduled now` card after it.
  - The room hears the talk end with his START in force: the `Still in <talk>? Tap END when it's over.` card (once a
    talk), with its `signal`. Talk mode naming no talk is asked about instead after an hour of conversation the room
    heard: `Talk mode has run through an hour of conversation. Still in a talk? If not, tap TALK MODE · END.`, once a
    run of talk mode.
  - None is carried to the listener when rated, as a talk's card is not.
- **The programme's clock waits for the room** while the room is hearing (a read answered in the last 10 minutes of
  audio): a slot that opens while it says `talk` or `qa`, or while an introduction waits for its reads, gets no
  `Scheduled now` card then (it comes later if the room says `between` while the slot is still on, and 10 minutes
  after the slot opened at the latest when the room heard no talk begin since, half the slot for one shorter than 20
  minutes: a changeover it missed costs at most that); the clock's own
  `Still in` waits while it says a talk is on; and a scheduled talk's START past its clock stays good until the room
  hears a talk begin after the one it heard for that slot (none or one since the slot opened, that one not matched to
  another talk). On today's phone a slot's card still reads TALK OVER past its end; the room's own card is the START
  that holds. Not hearing (reads failing, the room silent), the clock decides as before.
- **`on`**: the room switches as well: at a start, the card reads `A talk has started: <talk>. Talk mode is on; END
  undoes it.` and the session goes to talk mode on that card's talk, but only from casual or from talk mode naming no
  talk: with a talk in force (his START or the room's), the next talk it hears begin is offered with the `Now in`
  card, as under `offer`, and never switched to (the Captain, Dec 5, 9:47 AM); at an end with a START in force, casual, and `The
  talk has ended: <talk>. Talk mode is off.` An end heard by reads alone (no applause or thanks: a panel or a
  discussion reads as conversation) only asks `Still in`, as under `offer`; so does the end of a reopened talk at the
  next slot's start (the bound, above: from the programme's clock, heard by no cue; the verifier of 91c567f8, finding
  1). *(w22 T1-18)* That bound's end is also held until the room hears the talk truly end: from the next applause or
  thanks after it (the room still between, his START still on that talk), 7 minutes with no talk switch him as after
  any heard end (the verifier of c2d6ec8a, END1 and END2); a revive holds it again the same way. No event is
  written for that applause. *(w22 T1-20)* A read of talk or question time from 30 s after it drops it (the talk
  went on: Astra on 094a03fc, item 1), as a read of talk drops an end cue in a talk. While kept it is in
  `session.json` as `room_bound_end_at` (talk clock, ISO 8601), so a revive holds the bound's end from it, taken as
  heard at the revive (item 2). The `mode` event carries `by` `room`, and his attended record is not
  touched by it (only his own word writes it). The phone follows the mode only with T2. The room switches only
  after its card has gone out, and only if no tap of his, no leave and no move of the room came meanwhile; a revived
  session keeps the quiet after his last tap (its time from his newest `mode` event, or from `session.json`
  `room_tapped_at` when newer: every tap of his, one that changed no mode too). *(w22 T1-22)* An end the room heard
  before a tap of his (one waiting for the room's worker, or whose event was still going out when he tapped) is
  recorded but never offered, held or owed: his word wins (Astra on dd83abe9). *(w22 T1-23)* A start the room heard
  before such a tap is still owed after his quiet, as one heard after it (a tap that changes nothing, a repeat START
  or END while casual, never moves the room: the verifier of a86d4d4c, R22g). An end heard on applause or thanks
  switches nothing at once: it switches him to casual only once the room has heard no talk for 7 minutes (none since
  the read that closed it, and none in the 7 minutes before the switch: a talk that goes on after mid-talk applause
  keeps his talk mode, whether or not it can be reopened), on the record, while the room still says `between` and
  his mode is still that talk's. A talk the room hears begin meanwhile (the next speaker introduced, or a co-author
  called up after the applause) leaves his talk mode as it is and is offered with the `Now in` card, as any talk
  begun while a talk is in force (the verifier of 83735234); a reopen (`resumed`) or a tap of his drops the held end
  as well. A revived session holds the end again when the room's last `room_talk` event is that close, no `mode`
  event and no tap of his (`room_tapped_at`) came after it (*(w22 T1-20)* after its `decided_at` when it has one: a
  START of the same talk before the read that decided it left it, as live; Astra on 094a03fc, item 3), and he is
  still in talk mode naming a talk: the 7
  minutes count from the revive (Astra on 6f109394, item 2); the talk going on after the revive reopens it and drops
  it, as live (`decided_at`, below). *(w22 T1-21)* One that comes due while his tap's quiet still holds is kept and
  switches at the first look after the quiet, as live offers an end the quiet owed (Astra on 78dbb77d, item 1).
  A switch to talk mode writes its `mode` event before it
  closes the open proposals, so a tap landing meanwhile is written after it (item 1). A reopen sends no card of a talk
  begun, under either switch.
- **`status`** gains `mode_by` (`tap`, or `room` when the room set the mode in force; with the switch on only).
- **The models' clock note** (`programme.clock`) says what the room says beside the programme, after `On now`: `The
  room: a talk under way since Sat Dec 5, 4:18 PM (<talk>), from an introduction. Where the room and the programme
  differ, the room is right.`, `The room: a talk's question time under way since ...`, or `The room: no talk under way
  since ...`; nothing before the room has said anything, and nothing once no live session hears a room. Each
  session's requests carry its own room's word, never another session's (the listener's turns, MORE and the deeper
  look).
- **CLI** `familiar room-talk replay <session-id> [--reads model|fake|off] [--taps]`: the boundaries the room would have
  said over a stored session, one line each, `HH:MM:SS  <state> by <by>  [programme talk: yes|no]`, then the reads'
  count and cost; never a word of the room nor a name. `--reads model` spends (about 30 cents a long day).

### T1b: talks heard

Over "The talks he attended" and "Talk pages" above: his attended records, talk pages and talk cards follow the talks
T1 heard (its `room_talk` events), never his conversation. `familiar.talks`, `familiar.attended`, `familiar.pages`; T1's
boundaries are read, never changed. Before the room has said anything in a session (or with `FAMILIAR_ROOM_TALK` off),
everything is as before.

- **Which talk he is in.** The session's `room_talk` events (live from `room_act`, and from its events file when it is
  revived) are stretches: a talk heard (`talk`, its `qa` included) until the room heard it end or another begin;
  talk mode his own tap began (`tap`); no talk (`between`: a heard end, or his END). A `between` followed by T1's
  `talk` `resumed` of the same talk (his tap's included) is undone: one talk. A `between` `by` `intro` (T1-17: an
  introduction cancelled a closed talk's reopen while no talk was on) changes nothing. A `between` with `bound: true` (T1-14's
  end of a reopened talk at the next slot's start) begins a stretch of the programme's clock (`clock`): it ends the
  talk the room had found, at once (no 8-minute wait: that talk is not reopened again), and after it the room has no
  word until its next event: he is in the talk his day or the names find, its visit runs to its slot's end, and its
  record, talk cards and page are as before T1b, except that the room's next heard talk of it (or of none it named)
  begins its page there. In a heard talk, he is in the programme
  talk it named (`talk`, a schedule id, found though its slot is over), else the one found as before at its heard
  start (the room's word comes minutes later, perhaps after the slot), kept while the room says it is on. Kept, with
  one exception (an introduction the room missed): once its slot has been over 8 minutes and the talk found as before
  is the programme's next on its stage, he is in that one from his kept talk's slot's end; two namings of another
  talk's speaker move him too, though for a talk the room named only once its slot is over. When the room later hears
  the talk he was moved on to begin, it begins there: its visit's arrival moves to that heard start and this session's
  lines before it leave the record (logged `attended_restarted`), for its cards and page alike. His START holds in a heard
  talk until the room hears another talk begin after it (one it names that is not his, or any after a heard end). While
  the room says no talk, he is in the talk found as before (his day, a name), never the one he was in at the room's
  word or his END (one his day moved him to after the word's moment is not that one); his START holds through it
  unless it is his END, and a START newer than his END is his again. Neither the room's word nor his END ends a talk
  he was found in at its moment or after, and the room's word never ends one his day or names found of a slot that
  begins at its moment or after: it ended the talk before (a word dated to a slot's start, as T1-14's bound is). A
  revived session knows the talk it ended again from its events (the talk the stretch before named) and its records (a
  visit of this session open at the word and closed at or after it), and never opens a visit of a talk the word
  already closed here that the word would close at once.
- **The record.** A talk found that way is a visit of its own, `source` `room` (new value), from the room's heard start
  (no line needed; for a talk it did not name, never more than 5 minutes before its slot) to its heard end (`left`
  `ended`) or the next talk heard (`switched`), never cut at its slot's end, and at most its slot's length plus 30
  minutes from its heard start while the room still says it is on. A visit of the same talk opened before the room
  heard it begin (his day, a name) ends at the heard start, `left` `heard` (new value), with no card; one opened while
  the room said no talk goes, with this session's lines in it (the log's `attended_left` says `left` `void`; a record
  left with no visit goes too): dinner before the panel was never the panel. When the room says no talk, the open
  `room` visit ends at its word (`ended`, or `signal` for his END), unless it began at the word or after (it then runs to
  its slot's end); one his START opened holds to its slot's end
  (`ended`), and so do its talk cards and page until his END or the room's next heard talk, unless the word came in
  the last 5 minutes of the slot: applause at a talk's end is its end, and what he says after it stays off the page. A `room` visit the room closed on applause or thanks
  ends there only once the word has stood 8 minutes (T1 may yet say `resumed`, and the visit goes on: one visit, one
  card); when it hears another talk begin, the `room` visit ends there (`switched`, or `ended` when no talk is found
  for it). A talk the room reopened (`resumed`) ends at its slot's end at the latest, or where the programme's next
  talk on its stage begins when that is sooner, record and card content alike: the next session may have begun
  unannounced. A `room` visit closed `quiet` while the room says its talk is on opens again at the next line heard in
  its slot (from that line's start, a minute's quiet before it counting), never before a line and never once its slot
  is over. A visit his START named is never split at a heard start, and runs past its slot's end while the room says
  its talk is on. The room's word comes minutes after the moment it names: when it says a talk ended (or another
  began) before a visit already closed (at its slot's end), that visit's end moves back to it and this session's lines
  after it leave the record, as w16's late END does (never a visit his START opened, nor one the word did not end,
  above); a card already sent stays. One
  talk never has two visits at once. Late and early count from the heard start; the record's slot, gaps and rules
  stretch to a talk heard before or after it. The card says `there from <heard start>`.
- **The talk card.** Its content counts from the heard start, and never a line heard while the room said no talk (but
  the word his START holds against, above); what was found of the talk before the room heard it begin no longer
  counts. Once the room has said anything in the session, a card reads only what a page of the talk could hold so
  far: whole lines inside the stretches the room says it may have been on (as the page judges them, below; so nothing
  from before his START or the heard start, nor past the slot of a talk it never heard end). A talk's card clock
  starts again when the room first hears it begin (or begin where it had moved him on to it): its interval counts
  heard speech from there. A talk the room heard, with no card since it heard it begin, gets one card when the room
  hears it end (or the next talk begin) or its question time begin, if it holds at least 5 minutes of heard speech;
  a revived session counts its cards shown since then, crash or not. A card asked before the room heard its talk
  begin and shown after (written across the word) is shown, but counts neither as such a card nor on the clock, and
  its `heard_from` stays where its content began, so its page leaves it out. A card that read past the end the room
  hears later (asked before its word, which dates the end earlier) leaves the count the same way, so the talk's end
  card still comes. A request's earlier cards (`Ask.earlier`) are only those of the talk the room heard: never one
  asked before the room heard it begin, nor one that read past the end it heard.
  Each talk card in a record says the session it was asked in (`session`, new field) and where the content it read
  began and ended (`heard_from`, `heard_to`, new fields, ISO: its first line's start, from where the talk was found
  and no earlier than his arrival, but for the card above; and its last line's end). The request's source line for
  `room`: "The room
  heard this talk begin (an introduction or applause); the transcript is from then on."
- **The page.** A page spans every visit of every session in its record. Whatever made the record, it reads each
  visit's session's `room_talk` events (`sessions/*/<session>/events.jsonl`) and, for a session whose room said
  anything, takes that session's lines only from the stretches its room said this talk may have been on (a talk it
  heard, its Q&A, talk mode his START on this talk began, and the word of no talk that START holds against, as for
  the talk cards), inside that session's visits: never another session's word, and never before the room's first word (a first word
  of no talk, other than his END, means the talk it heard end was on before it). A talk the room heard but never
  heard end (still on, or ended by his END or a START, not by a cue, a drift or the next talk heard) counts no
  further than its slot's end, or its slot's length from its heard start when it began after the slot: an overrun
  needs the room's later word. A session whose room said nothing
  keeps its visits as before; a line with no session is judged by the visit it falls in, and a talk card by its
  `session` or that visit. Where that session's room spoke, a card stands on what it read: `heard_from` and
  `heard_to` both in a visit of that session and in stretches the room's word left on (a card asked before the
  room's word came may have read what the word then left out; one at a heard talk's end is asked after it); a card
  that does not say, from its visit's arrival to when it was asked. Elsewhere, by where it was asked. A session
  id that is no plain name, or an
  events file that cannot be read (logged
  `room_unread`), gives nothing of that session. The page's span runs from the first stretch kept to the last; a
  stretch left out between them is a gap of `why` `no_talk` (new value; label "No talk", in the request "no talk was
  under way"), and the masthead's "when it was heard" is that span, never "came in late" for a talk the room heard.
  When nothing is left, no line reaches the page. `source.json` gains `heard` (`[[start, end]]`, ISO: the stretches
  kept), and a render reads it back. With `FAMILIAR_ROOM_TALK` on, a page waits 8 minutes past the later of its slot's
  end and its last visit's end, since the room's word may yet move the record.

### D3: a page names the talk it heard

*(D3 Page Names; the day-two review, Sat Dec 5: six of twelve pages carried the programme slot's name over another
talk: one name said in passing, a stale pick, or the room naming the wrong talk.)* With `FAMILIAR_PAGES_CHECK` on, a
page and its record never carry a name their content contradicts, whatever the room or the programme said
(`familiar.pages`, `heard_check`).

- **The check.** Before a page is composed (after `too_little_heard`), one Messages request on the page's model at
  effort `medium` (`pages.CHECK_RULES` as the system prompt) reads the transcript the page would hold against the talk
  its record names (`<named>`: its stage, times, title and speakers) and the programme's other talks whose slot meets
  the page's span or 30 minutes either side of it, on any stage (`<programme>`: each by its schedule id; my day's
  programme, else the people file's). The reply is one JSON object, `{verdict, talk, line, why}`: `named` (for the
  most part the talk named), `other` (a listed talk, by `talk`), `neither` (not the named talk nor any listed: a
  conversation, a meal, a talk not listed) or `unclear`. A name said in passing is not an introduction. `other` and
  `neither` stand only on `line` found word for word in the transcript, else they are `unclear`; `other` naming no
  listed talk is `neither`; `other` whose `line` holds no word of that talk's title (four letters or more, not a plain
  word) nor part of a speaker's name (three or more), whole and folded, is `unclear`: any doubt is unsure, never a move
  (the Captain, Sun Dec 6, 12:24 AM). A call that fails is `unclear`. The log's `pages_checked` says the verdict, the
  talk (its schedule id), the line's length in words (`line_words`) and the cost; *(d3, Strike N5)* never the line,
  since serve.log is no copy a strike reaches. Each call is a row of `requests.jsonl` with `trigger`
  `page_check` (the hourly ceiling does not count them: one a page). Never under the Chatham House rule (no name may
  reach a request) nor with the model `fake`: `unchecked`. `page.json` keeps the answer as `heard_check`
  (`{verdict, talk, line, why, model, usd, at, problems}`, and `changed` *(-3)* when the record changed under it), and
  a retry keeps the first answer *(D3 Talk Start: its verdict and numbers, never `line`, `why` or `problems`: the copy
  of the record it read is not known)*.
- **What it does.** `named`, `unclear`, `unchecked`: the page is composed as before; `unclear` adds
  `{"at": "00:00", "heard": <title>, "why": "could not confirm this was the talk named"}` first to its `check`, so
  `unsure` counts it and SHARE opens his copy there first. `other` in the same slot (same start and end: the other
  stage), with no record of its own yet: the record moves to it, as a refile by hand does: a new record
  `<date>-<start>-<stage>` of the talk heard (`talk` as `familiar.attended` writes one, the same visits, lines, gaps,
  rules and totals, `kept` and `kept_at` null, `card_ids` and `talk_cards` empty (asked of the named talk),
  `refiled_from` and `refiled_note`), and the old one `kept` false, `kept_at` now, with `refiled_to`; the page is `skipped` with `reason` `refiled` and `refiled_to`, and
  the new record's page is owed at once, made and carded under the heard talk's name. Any other `other`, or
  `neither`: `skipped`, `reason` `not_this_talk`, `heard_as` (the schedule id heard, or null). A skipped page is
  never carded or shared. *(D3 Talk Start)* A line the room heard only as a talk naming none (parallel talks on, his
  stage unknown: `room_talk` `talk` by `read`, record only, no `talk`) reaches a page only on `named`, or for a record
  moved (`refiled_from`). On `unclear` (a failed call too), `unchecked`, or with the check off, the page and its
  `source.json` are made from the rest, as if that talk were unsaid; under 120 words left: `skipped`, `reason`
  `unconfirmed`. Until the check confirms the talk, `source.json` holds only that rest, so a skip on the check keeps
  none of those lines; *(d3; the verifier's F7, train 108)* and of that rest only the lines the full source holds
  too: with that talk unsaid, a session whose only room word it was falls back to its whole visit, hallway
  included, which a skip on the check never keeps. After the check the rest is built again (the room's words can change while it is out), and
  the page goes on only while the record on disk is still the copy read (a strike from any process, the server's
  while `familiar pages make` runs included), else nothing is written and the page is `waiting` for the next pass.
  When lines were taken from the record while the check was out, `heard_check` keeps its verdict and numbers, never
  `line`, `why` or `problems`; so too when any were taken before the page's outcome is written (a skip, a failure,
  a page made), whatever its `source.json` holds. A record read again after the check with too little left
  (`too_little_heard`) leaves `source.json` empty. The maker's pass writes a skip again only when `make` may not
  have (none with a check's answer), under the page's lock and never over a page taken down.
- **A refile, the check's or by hand** *(-2)*, holds `.refile.lock` in the attended folder (an exclusive `flock`;
  `pages.refiling()`, or `lockf` on the file), and a refile by hand reads the record's `kept` and `refiled_to` first:
  a record moved once is moved from where it went, never again from where it was. The check's refile creates the new
  record only where none is, and reads the old one again just before it writes it: moved or changed since the check
  read it, nothing moves (the refile by hand stands; the page is `not_this_talk`). *(-3)* A record that is no longer
  what the check judged (a late END trimmed it, a late START added to it, while the check was out) is never moved or
  skipped on that verdict: the check says `changed` true, and the page is made under the record's name, marked as
  `unclear` is. *(-4)* Whatever the verdict, a page whose record changed while its check was out is composed from the
  record as it stands after the check (its `source.json` written again; `too_little_heard` if too little is left),
  never from what the check read: words a late END took away never reach the page. A new record the check's refile created and then gives up is removed only while it is still exactly
  what was written; one another writer added to stays beside the old record (log `pages_refile_left_both`). A record moved once
  (`refiled_from`) is never moved again nor skipped: `other` or `neither` on it is made, marked as `unclear` is. Its
  page counts his START on the talk it was moved from (its `refiled_from` record's schedule id) as on its own.
  A page shared while it is checked stands as it is; the answer is kept in its `page.json` (log `pages_checked_shared`).
- **A page made before the check** (made, never put on the host, no `heard_check`): one a maker pass, after the pages
  owed, read from its `source.json` (what it was made from) against its record's talk. `named` and `unclear` keep it
  (`unclear` marks it as above and makes his copy again); `other` in its slot moves the record as above; either way
  that it is not the talk named, it goes `down` there and then (`down_reason` `refiled` or `not_this_talk`), before
  anyone shares it; so does one holding a line of a talk naming none but on `named` (`down_reason` `unconfirmed`). A page shared, put on the host, or seen by the speaker is never checked. The sweep's reason for a made page whose
  record was moved is `refiled` (else `not_his`, as before).

### C: conversation mode

*(C1, the server; Atin, Sat Dec 5, 1:02 AM: guests read the answers, nothing spoken; the full instance.)* A guest
talks with the session's agent through his phone (`familiar/converse.py`). `FAMILIAR_CONVERSE` (`on` in the deploy; off
when unset) lets a conversation open; `FAMILIAR_CONVERSE_MODEL` (default Claude Opus 5.5, at FAMILIAR_COMPOSE_EFFORT)
answers it.

- **Client `converse`** `{id, on, agent?, at?}`. `id`: the phone's own, 1 to 64 of A-Z, a-z, 0-9, `_` and `-` ("v…").
  `on` true opens it (the same id again is answered with its state; another id while one is open closes that one,
  `replaced`); `on` false is END. `agent`: `gregorovich` or `phosphor` (omitted: the session's agent). `at`: the tap's
  time, kept.
- **A turn** is a `say` with `converse: <id>` and a `ref`, and `heard: true` when the phone's recognizer heard it. It
  never reaches the room's listener and is never a `say` event: the guest's words are kept only in converse.jsonl. A
  turn is taken once per ref (a resend of one answered is sent its card again; of one under way, nothing). Turns that
  come while an answer is being written go together in the next request; the card that answers them carries `ref`
  (the newest) and `refs` (all, when more than one).
- **Server `converse`** `{id, state, reason?, agent?}`, `state` `open` (with `agent`) or `closed` (with `reason`): to
  every client when it opens and when it closes (not kept for a late viewer). A turn's receipt is the same message,
  `open`, with the turn's `ref`, to the sender alone. A `converse` or a turn for an id not open is answered `closed`
  with why, a turn also with an `error` `{code: "converse_closed", ref}`. Reasons: `end` (END), `goodbye` (a short turn that takes
  leave and asks nothing: closed right after its answer), `idle` (90 s with no turn and no answer under way), `off_record`,
  `stopped` (the session's stop), `replaced`; and for one that never opened, `off` (the switch), `unavailable` (no
  model), `unknown` (an id the server does not hold, as after a restart).
- **The answer** is a `card` `{id, kind: "answer", text, converse, who, agent, ref, refs?, emitted_at}`, `who` and
  `agent` the agent, to
  every client and in cards.jsonl, held for the producer until `rendered` like any card. Its text runs to
  `LONG_MAX_WORDS` (300), paragraphs kept as blank lines; nothing is spoken. No answer is a `card` `{kind: "notice",
  text: "No answer this time: <why>. Please say it again.", converse, ref, …}`; the conversation stays open. The phone
  shows both on the guest screen, never in the feed. An answer that comes after it closed, or off the record, is kept
  in converse.jsonl (`unshown`) and never shown.
- **The request** is its own, on the agent's own canon, verbatim as the system prompt, nothing added there. The
  conversation's first user turn holds one frame line (`converse.FRAME`: a guest is speaking through Atin's phone, and
  Atin is present; they read the answer on its screen), where he is and the programme (one cached block, as a direct
  question has them), his day now, the room's last lines before it opened, then the guest's words as
  `<guest_says>…</guest_says>`; each later turn is the guest's words alone, after the conversation so far (answers
  with their thinking). Each call is a requests.jsonl row with trigger and step `converse`, its `converse` id and
  `card_id`; its spend counts in the session's.
- **While one is open** the room's listener, Jev's gate and the deeper look hold their cards and lines to say: the
  request's `listener` `done` says `held: "converse"`, and unshown.jsonl keeps the card with reason `converse`. His
  own typed lines and app questions are answered as ever. A wake word heard asks nothing (the guest's words to the
  agent are the conversation's). The transcript records as always. Every close lets the room's cards show again.
- **converse.jsonl** (the session folder): one row per step, `{at, converse, what, …}`, `what` one of `open` (`agent`,
  `tapped_at`), `turn` (`who: "guest"`, `text`, `ref`, `heard`), `answer` (`who`, `card_id`, `text`, `refs`),
  `unanswered` (`reason`, `refs`), `unshown` (`reason`, `text`, `refs`) and `close` (`reason`, `answered`).
- **The phone's side** (C2): the guest screen's identifiers (`menu.converse`, `converse.view` and its parts) are rows of
  the iPhone app's accessibility identifiers table, under "The iPhone app".

### P1: promises and introductions

*(w22 P1)* No new message, field of a message or switch; the ledger's own (FAMILIAR_MET, FAMILIAR_PROMISES).

- **Every conversation is read at its boundary,** cue or no cue, beside the short windows above. The boundaries are
  the afterglow's, with its FAMILIAR_AFTERGLOW_QUIET and `_SETTLE`, and stand whether or not afterglows are on: that
  many seconds of session audio with no line of the room's (or a line that starts after such a gap), off the record
  (read once he is back, after the words held at the pause are out), and End (read before `stopped`; off the record
  then, its `ledger.jsonl` row says `off_record`). A conversation that runs on is read every 200 lines (`long`), the
  8 lines before going with the next part as `(earlier)`.
- **At most 6 of these reads an hour** per session. A boundary past that closes nothing: its lines stay with the
  conversation under way (short windows go on as ever) and are read, 200 lines a read, at the first boundary or quiet
  look with a read free. End reads all that waits, whatever the hour holds, and so does taking a revived session up.
- **Not read:** a conversation in which under 12 words have not been read for both halves by short windows (as new
  lines, not as `(earlier)` ones), with no cue among those that no open window will read: a short exchange stays its
  short window's. A boundary's read takes the place of a short window still open on its lines. Lines claimed since as
  his words to the app are left out.
- **The request** is a ledger request (`trigger` and `step` `ledger`) with both halves that are on, one line saying
  the stretch is read again whole and that nothing said from a stage is a meeting or a promise, and the promises kept
  already from these lines (`<already_kept>`).
- **Nothing is kept twice:** a promise the same side owes, to no other person, whose words or whose thing owed are
  those of a row kept already, is left out (`dropped` reason `kept_already`): a boundary's read is held against every
  row of its lines, a short window's only against rows of the very lines its quote is on, so a thing said again later
  is still kept. The same is the same quote, or quotes or `what`s that name the very same thing: every word but
  those that only hold a sentence together, the passing verbs, the names and a time one side alone gives (`paper` and
  `slides` on one long topic are two, as are `the deck` and `the deck notes`: a doubt keeps both). A quote that runs
  inside another is also the same where both were said at one place. No quote makes one of two `what`s that each name
  a word the other lacks, times and ways of travel (Signal, X) aside (`I'll send it to you`, said of the paper and
  then of the slides). Two names are one person's only when they are the
  same whole name, or one is the other's first name alone. A person met in this session is noted again only for
  something new in other words; a first name alone beside their whole name brings no second card.
- **No read caches its turn** (only the canon, for an hour): no later request sees it. Every read's instructions for
  promises say that nothing said from a stage to the room is one.
- **Its rows** carry the time and the line ids of their own quote, not the stretch's first line's; the card's time is
  its first item's. Its `ledger.jsonl` row has `boundary` (`quiet`, `off_record`, `end`, `long`).
- `session.json` `ledger_upto`: the audio second boundary reads have reached. A revived session takes up the
  conversation after it from the transcript.
- **Cues, besides w14's:** a greeting by name (`Hi, Juno`, `nice to meet you, Dana`) for a meeting; a handle swapped
  (`add me on Signal`, `I'm on X`, `what's your handle`, `I followed you`) or a photo sent or to send for a promise.
  The request's words for both halves say they count.

### P2: the digest

Over "The conversation digest" above; `familiar.conversations` alone. No message, kind or name on the wire changes.

- **On the phone** (the card's `text` and MORE): a name is the people file's `shown_as`, else its `name`, as written
  (nothing is capitalised here; the request's people list carries a `shown_as` that differs only in writing, so the
  model's prose copies it), and nothing says `unsure`. A person only guessed at (never said) is not named and counts among the unnamed. A loose match claims
  no more than was heard: one word heard shows one word of the file's name; a whole name heard stays as heard unless
  the speech rules read it as that person's. A follow-up whose quote was not found is a "Possible follow-up" in MORE;
  the card counts and lists only those found, or says how many are possible when none was. The model's own words
  (`about`, a follow-up's `what` and `person`) go no further either: a whole name nobody said is cut to the word of it
  that was heard, else `someone`, and so are the unheard words of the name of someone guessed at or loosely matched
  (a conversation's `unheard`: {name as written: what the phone writes}). `digest.md` and
  `digest.jsonl` keep what was unsure.
- **A talk's speakers** are named (card, MORE, `digest.md`, `<earlier>`) only when introduced: the reply gives each
  person of a talk `intro`, the words of one line, kept only when heard outside the Chatham House rule and read as an
  introduction (their own "I'm <name>", or a chair's "please welcome", "our next speaker" and the like; calling on,
  thanking or addressing someone is not one). A row's talk people carry `intro` ("" when none; `intro_earlier` true
  when carried over from a talk the last digest ended in). File people also carry `shown` and `near`.
- **Highlights**: each marks.jsonl row with `source` `tap` whose `at` falls in a digest's stretch is one line of it,
  `Highlight 2:14 PM: "<the last 16 words of its lines>"`, without words when none of its lines may be quoted (his
  words to the app, the Chatham House rule). The digest row carries `highlights` [{at, id, words}]; readers take them
  from the marks as they are now, so a press that arrives late is in MORE and `digest.md`. The card says how many. A
  digest with highlights and no conversation still has its card (`conversations.count` 0), as does an ended session's
  with too few words for a request; an interval's few words and presses wait for the next digest.

### CH: free chat

Atin, Sat Dec 5, 9:50 AM: "the ability for me just to have a chat with Gregorovich unrelated to the cards. This should
be free form text, allow for long input and output, not have any timing constraints."

- **Server.** `POST /chat` (`familiar/chat.py`), behind FAMILIAR_CHAT (serve.sh: on; off or unset, 404), JSON only (in
  JSON_POSTS). Body `{id, agent, messages}`: `id` is `c` and 16 hex digits, the phone's for the conversation; `agent`
  `gregorovich` (default) or `phosphor`; `messages` the whole conversation, `[{role, text}]`, alternating, his
  (`user`) first and last; at most 30,000 characters a message, 200,000 in all, 400 messages. Answer 200 `{text, model,
  usd, stop}`; 400 `{error}` for a bad body; 502 `{error}` when the model gave no answer. No session, no room, no
  cards, no deadline: one call to FAMILIAR_CHAT_MODEL (default Claude Opus 5.5) at FAMILIAR_CHAT_EFFORT (default
  `high`), 32,000 output tokens, Hearth's overload retries; the agent's canon verbatim as the system prompt, a one-line
  frame at the head of the first user turn (where the words come from, no time limit, the local time).
- **Kept.** Each exchange is appended to `$FAMILIAR_HOME/personal/chats/<id>.jsonl`: his newest turn (`role` `user`,
  `text`, `turn`) and the answer (`role` `assistant`, `text`, `model`, `effort`, `usage`, `usd`, `seconds`, `stop`), or
  a `role` `error` row with its `reason`. Private, like `notes.jsonl`: Atlas and the nightly archive only. The log line
  (`chat_answered`, `chat_failed`) has the id, sizes, seconds and spend, never the words.
- **Phone.** CHAT is the right half of the Menu's FEEDBACK row (live and on the start screen; `chat.free.open`, label
  `Chat with <agent>`), so the Menu keeps its fit. It opens in the Menu's place (`chat.view`): the conversation,
  newest at the foot, answers with inline markdown and selectable text; a box of up to eight lines and SEND
  (`chat.free.field`, `chat.free.send`); while an answer is awaited, `<AGENT> · THINKING · 0:12` (`chat.free.thinking`)
  and SEND is off. The conversation is kept in `Application Support/Familiar/chat.json` and sent whole on each turn;
  the request waits up to 30 minutes for the first byte. A turn with no answer stays, says why (`chat.free.failed`)
  and offers TRY AGAIN (`chat.free.retry`); words typed then join that turn. NEW CHAT in the bar (`chat.free.new`)
  starts a fresh conversation with a new id (the server keeps the old one). Probes: `W22FreeChatProbes`.

## Day 3: strike the last minute *(d3)*

A speaker may ask that something just said be cut, and the operator may want the last 60 seconds deleted; Familiar
could not do it. Now, behind FAMILIAR_STRIKE (off when unset; not in the deploy: Atin turns it on), his ask strikes the span from
every copy Familiar keeps, and one line tells him what was struck. Deletion at his word only, of that span only:
nothing else is ever removed. Design and the copy-by-copy table: `docs/research/d3-strike.md`; code
`familiar/strike.py`.

- **The ask.** Spoken: a line that addresses an agent by name (a wake word, `wake.name_of`) with the whole ask after
  it ("Hey Familiar, delete that.", "GregorOvich, strike the last minute.") or before it ("Delete that, Familiar."),
  or a line naming an agent anywhere that asks for an explicit span ("Could you, Phosphor, erase the last 45
  seconds?"). The verbs: delete, strike, cut, erase, remove, scrub, scratch, wipe, forget, drop; the object: that,
  this, it, that story or bit, what someone just said, or the last N seconds or minutes. Reported speech ("I said hey
  Familiar, delete that"), a negation, a question about it ("how do I delete that?"), an object of its own ("delete
  that slide") and a line naming no agent are none. Typed: a `say` whose whole text is the ask ("delete that",
  "strike the last 2 minutes"); a `say` sent again with its `ref` gets the same notice and strikes nothing more. A
  question about it ("Hey Familiar, how do I delete the last minute?") is none.
- **An ask only offers; his tap strikes** (the Captain, Sun Dec 6, 1:26 AM). An ask never strikes by itself, so
  whoever says it, and whatever it was said about ("can Familiar remove the last five minutes?", "forget it"), it
  only ever offers. Its span is fixed when it is heard, and one `notice` card names it, "Strike 1:13:58 PM to
  1:15:01 PM? Nothing goes until you tap STRIKE. A line running past either end goes whole, and so does every card
  shown since 1:13:58 PM." *(Astra on 9ea22921, item 3; Merge's ruling, in its verifier's words: Atin's condition is
  no deletion without a UI confirmation)*
  *(the second verifier, item 5: every card shown since the span began goes, whatever it was drawn from, programme
  cards aside; said on every offer, since cards may come before his tap)*, with
  `strike` `{id, from, to}` (the offer: an id of its own, audio seconds). The phone shows the offer as a
  STRIKE key; his tap sends `strike` `{id}` (client to server, the producer in its open session), and only that
  strikes, the span as offered. An offer waits 10 minutes (`strike.OFFER_S`) and lives in the server's memory: a tap
  on one lapsed, made before a restart or unknown strikes nothing, and one notice says "Nothing was struck: that offer
  has lapsed. Ask again."; a second tap strikes nothing more. *(Astra on 9ea22921, item 1)* An offer is made to the
  device that held the session then (its address, `request.remote`): a tap from any other device (one that watched
  the offer come, then resumed the session) is refused with an `error` to it alone, and the offer stands for his
  phone. A spoken ask the phone and Atlas both heard offers once.
  A spoken ask's own line goes on as any line (the transcript, the desk, the models) and is inside its span; a typed
  one keeps no `say`, and its offer answers its `ref`. With FAMILIAR_STRIKE off, `strike` is an unknown message type,
  as before. The offer card is itself inside the strike, so it goes with the span.
- **The span.** 60 s of stored audio back from the ask's start, through *(5a; the stack verifier)* the ask's own end,
  so nothing said after it is offered however far transcription lags; a typed ask *(5b)* the 60 s before its `say`'s
  `sample` (his place when he typed it), ending there, however much audio the server held when it came (a backlog, a
  resend on a later link); one with no `sample` (an older phone), from and through the audio stored when it came. An
  explicit span is taken up to 5 minutes (more: 5, and the line says so). A line the start or the end cuts goes
  whole. *(Astra on 9ea22921, item 3; Merge's ruling, Sun Dec 6, 9:37 AM)* A line that comes after the offer and
  runs past its end goes whole too, its words not being separable (lines keep no word times), while the audio past
  the end stays; the offer says so ("and the whole line it ends in"), so the text he loses is the text he
  confirmed. *(N2)* An ask the phone heard more than 5 s past the audio stored (`strike.AHEAD_S`: an upload backlog)
  offers nothing (`strike_offer_waits`): its minute is not stored yet, and Atlas's line for the same ask offers once
  the audio has come. In wall time, the span began when its first audio reached the server (the server
  keeps when each chunk came), so a backlog the phone sends in a burst is placed right.
- **What goes.** In the session folder, each JSONL rewritten whole and atomically: the lines and the phone's words in
  the span; the cards drawn from it (a look that read audio past its start, and every card shown since it began but
  his day's) with their MORE answers and the reactions to them, and the decisions rows that read the span (renders and
  deliveries hold ids only and stay); `unshown` and
  `proposals` since it began; his `say` events *(Astra on 9ea22921, item 2)* placed inside it (`sample`, where his
  recording stood as he typed), and, for one with no place or placed at its very end (the recording paused there),
  since it began, never after the offer was made, and *(Astra on 69f400eb, item 4)* before audio past its
  end first came (`strike.ended`: a question typed after the span, before his tap, stays with its ref); the
  web-search queries a request wrote since then (the
  row and its spend stay); energy readings since then lose the model's words (level and numbers stay); marks,
  feedback, met, promises, the ledger; leave rows since it began (a line a model wrote from what was being said); in a
  guest's conversation the model's answers since it began, and *(N1)* the guest's turns within the span only (one
  typed after it, while the offer waited for his tap, stays); a digest that read a struck line
  or held a HIGHLIGHT of the span keeps only what stands without it, its highlights read again (its row stays); a
  FEEDBACK item about a struck card keeps his words and loses the card's text (`about.struck`). *(Astra on 9ea22921,
  item 8)* Outside the folder: a note he typed in CHAT as a `say` struck leaves the realm's `notes.jsonl` (every row of
  its id, the file rewritten atomically under its lock and the store's; an append waiting on the old file's lock goes
  to the new one) and its cards waiting off the record go; a note from the NOTE key or `familiar note add` was no line
  of the session and stays. *(item 9)* The realm's digest of the session's day (`<realm>/digests/<day>.md`, made by
  `familiar digest`) written since the span began is written over with one line saying it was struck and how to make
  it again (never deleted: the nightly copy to Vela takes it over the old one; counted under `digests`); one being
  written across the strike is kept nowhere (its request's row stays; `digest.struck_while_written`, and the command
  fails for that realm): as it writes, under the digests folder's lock, it checks each session's `strikes`, which the
  strike writes before it looks at the digest. `audio.pcm` is zeroed over the span in place (its length, every
  offset and the phone's clock hold), and audio that arrives later for a struck span is zeroed before it is stored.
  An afterglow card struck leaves his keeps of the day (`days/<day>/kept.jsonl`). In memory: the listener's
  conversation begins anew without the span (gate, Jev, deep look, quick looks), the talks, records, afterglow and
  energy forget the lines (as a W12 claim), the room's reads, the desk, the ledger window, `history` replayed to
  phones and viewers, held cards, MORE answers, proposals since then, settled refs, and *(N6)* the web searches of
  the newest `done` a client is sent on attaching. *(Astra on 1a756d96, item 2)* Nothing he typed in the span waits
  for a model or a notice: a line typed in it (its `say` taken, by the rule above) waiting for the next request,
  behind one under way or held off the record, an app or direct question of it, a reaction to a card or proposal it
  took (it may quote one), what the stop would owe a notice, a notice owed at his return (in session.json, in the
  strike's own write), and what his words to the app left waiting off the record (`app_held`; a feedback item keeps
  what stands, as feedback.jsonl does); a line typed after the span is asked as before. A reply under way at the strike
  that read the span is held (`held` `struck`), and a MORE asked of a struck card is answered `error` `unknown_id`.
  A listener request under way leaves nothing of itself in the conversation, and one that fails requeues none of the
  span's lines. *(Merge's verifier, items 6, 9, 12)* Every other request under way writes none of it back, by one
  rule: it notes the strikes when it begins, and a result from before a strike whose span's first audio came before
  the request began is written nowhere; its calls' numbers and spend stay. A talk card is not shown, kept in its talk's
  record or in `unshown.jsonl` (`done` `held` `struck`), *(N3a)* its strikes noted where its lines are read
  (`talks.due`), before it waits its turn, and *(Astra on 9ea22921, item 7)* one a strike came to while it waited
  sends its writers nothing (no call, no row); a reply held `struck` and a late look (`Decision`) keep no web
  search in `requests.jsonl` (`tools[].query`), and such a look writes no `decisions.jsonl` row (logged
  `decision_struck`); a digest a strike took a line from while its model wrote is not kept (its request's row is), and
  the next digest reads the same stretch as it stands (`written` `struck`). *(Astra on 69f400eb, items 1 and 5)* A
  listener, research, help or direct-question request under way makes no call after a strike (a composer, a research
  step, a call asked again, a retry, a safety check: `_call`, reason `struck`, no row) and its reply is held
  `struck`; a direct question's and a MORE's lines read before it drop the span's. *(the stack's verifier, N3b,
  N3c)* The afterglow's conversations waiting to be written lose the span's lines and the people carded since it
  began (one left too short is not written, `afterglow_skipped` `struck`), and one being written when a span of it is
  struck shows nothing (`done` `held` `struck`; no `unshown` row, its request's numbers kept), *(Astra on 9ea22921,
  item 7)* nor one struck while it waited its turn on the lock, which sends its writer nothing. A guest's conversation
  keeps nothing of the span in its model context or queue *(Astra on 9ea22921, item 4)*, by converse.jsonl's rule:
  the answers written since its first audio go (a context read since then with them: the next turn reads the room's
  last lines as they stand, without the span's, nor the phone's words of it that no line of Atlas's carried), the
  guest's turns within the span go, and those before or after it stay (one whose answer went is sent with the next
  turn, as the guest's earlier words); a turn queued within it is never asked. An answer under way that read anything
  since the span's first audio shows no card and keeps no words, and its request keeps its numbers; it and a queued
  turn struck are answered "No answer this time: that stretch was struck." *(Astra on 1a756d96, item 3)* So is an
  answer whose card a strike took as it waited to go out; nothing of it is written after. The strike reads and fixes
  `digest.jsonl` under the lock `keep` checks the transcript and appends under, after the transcript is rewritten: a
  digest kept as it lands is in the file and struck there, or finds its lines gone and is kept nowhere; with no
  `digest.jsonl` yet, none is made. *(Merge's verifier, train 91, item 7)* A row another writer appends to a file
  while the strike rewrites it (the digest's clock appends to `requests.jsonl` on its own thread) is read before the
  rename and goes through the same rule; only the moment between that last look and the rename stays open. The
  strike holds the publishing lock throughout (nothing goes out between): at a full day's size (10.5 hours, 52,000
  rows, 17.5 MB of JSONL) 262 ms median on Atlas for the last minute and 304 ms for five minutes
  (`scripts/strike-bench`, Sun Dec 6).
- **Ids.** Rows removed are counted by id kind in `session.json` `struck_rows` (`{"t": 2, "c": 1, ...}`) and added
  when a session is revived, so no id is used twice. `session.json` `strikes`: one `{from, to, at, source, asked_s,
  ref}` per strike (`from`, `to` in audio seconds); a revived session reads them, and a line from inside one is
  dropped (`strike_dropped`, source `atlas` or `phone`). *(Astra on 9ea22921, item 11)* What a strike takes is read
  first (`strike.plan_strike`, nothing written) and kept on its entry as `pending` (ids and times: the lines, phone
  lines, cards and typed lines with their refs, the struck lines' times, the HIGHLIGHT presses, since, until, when it
  was taken and the audio stored then; never a word), with `struck_rows`, before any file is touched; written
  (`strike.apply_strike`, which run again takes the same and changes nothing else), `pending` goes. A file that cannot
  be written leaves it pending: tried every 10 s (`strike.RETRY_S`) while the session is open, once more at its stop,
  and before a session revived after a crash is read; never undone, never his tap again. *(items 10, 12)* A row a
  thread of this process appends as a file is replaced waits for the new one (`store.rows_lock`); the strike waits at
  most 1 s for digest.jsonl's lock (`strike.DIGEST_WAIT_S`), and is otherwise tried again.
- **Told.** An `event` `kind` `strike` `{from, to, lines, words, cards, refs, mores, notes}` (ids and audio seconds,
  no words; *(Merge's verifier at 9ea22921, N3g)* `mores`: the cards kept whose MORE answers it took, which the phone
  drops from its screen and its saved feed; absent from an older server, none; *(Astra on 1a756d96, item 6)* `notes`:
  the ids of the notes he typed in CHAT as lines it took, which leave notes.jsonl, and which the phone drops from its
  notes; absent from an older server, none), sent
  to the phone and viewers and kept in `events.jsonl`, and sent again, every one, to a producer that resumes (after
  the `status` that says `strike`; a phone away at the strike, or back after a restart, strikes its copy then; a
  second time changes nothing: *(Astra on a1ea8994, item 1)* the phone takes each `strike` event once, by its `id`,
  and keeps the ids it took with the session's saved feed (`feed.json` `struck`), so one sent again, after a relaunch
  too, never takes what came after it, such as a MORE he asked again on a card whose answer it took; *(Astra on
  1a756d96, item 5)* a producer back at a session that stays stopped is sent
  its `status` with `strike` true and every `strike` event between `resumed` (or `started`) and `stopped`); then one
  `notice` card from no model: "Struck 1:13:58 PM to 1:15:01 PM: 11 lines, 63 s of audio, 1 card. What a model was
  sent before your tap is beyond reach." (with the `say`'s ref for a typed ask; *(Merge's verifier at a1ea8994, item
  D)* its last sentence, `strike.BEYOND`, says what no strike reaches: the copies the listener, the room reader, Jev
  or a guest's conversation had already sent a model). *(Astra on 1a756d96, items 9 and 13; the Captain's ruling: a notice never says gone while a
  copy remains)* A copy outside the session's files that a step could not change is named, never said struck: "Not
  reached, so still kept: your notes and the day's digest." With the live copy on Vela on, the realm's copies the
  strike changed (his notes, attended talks and their pages, the day's digest, *(Astra on f5fcb1bc, item 7)* his
  kept afterglows) are said to change at the nightly
  copy: "Vela's copy of your notes takes it at tonight's copy." (the session's own copy is sent at once). A talk page
  that could not be taken down is told by a notice of its own: "A talk page made from it could not be taken down: it
  may still show the struck lines." If the files could not be
  read, or the strike could not be kept in session.json, nothing is touched and the notice says "Nothing was struck:
  the session's files could not be written." *(item 11)* If some files could not be written, the event still goes,
  the notice adds "The session's files could not all be written yet: they are tried again until they are.", and once
  they are, a notice says "The strike of 1:13:58 PM to 1:15:01 PM is written to the session's files now." *(Astra on
  9ea22921, the repairs)* A message written before the strike that was waiting for the lock it held (a card, a typed
  line, a proposal, a line) goes to no one after it (`strike_withheld`): the event named it, and the phone had that
  first. The log line `strike` has
  the span, the counts and the files changed, never words.
- **The archive.** At once, a live copy of the session (`archive_live`, why `struck`): rsync sends whole files over
  the old ones, so the struck files replace them. A snapshot of the archive's folder, if the backup host keeps one,
  still holds the span. The nightly copy sees a new fingerprint.
- **The phone** (`status.strike` true; otherwise it acts on no `strike`). The engine zeroes its own `audio.pcm` over
  the span in place (sample = seconds x 16,000; unsent audio goes out as silence). The screen removes the lines (and
  its kept transcript), the cards with their MORE, chat and place in the feed (and its kept feed), settles and drops
  the questions he typed in it (`refs`), clears the words on screen and the Tech view's last messages. *(the
  verifier's item 5)* CHAT's copies too: a question he typed on the listening page in the span is a card of his own,
  which goes whole with its conversation, and an answer in any conversation (`<session>/<card>`) goes with its card.
  His notes on people are his own and stay, *(Astra on 1a756d96, item 6)* but for one he typed in CHAT as a line struck:
  the notes the event names (`notes`) leave the phone's notes (`NoteStore`, in memory and `notes.json`) wherever they
  are (a person's notes, the person object a card brought, the People list, MORE's), a person object a struck card
  brought goes (People draws the person from their name and line until a card brings it again), and someone the
  phone knew only by them goes whole. *(Astra on 69f400eb, item 3)* A conversation on an earlier session's
  card that the strike changes (an answer, his questions of the span, the wait on them) is saved with that session
  (`saveEarlier`), so the next launch or Start does not bring it back. No Menu key. Probes: `D3StrikeProbes`,
  `D3StrikeKeyProbes`.
- **The STRIKE key** (the phone, `status.strike` true; none otherwise, nor on an earlier session's offer). A `notice`
  carrying `strike` draws one row under its text, 44 high whatever it reads (`strike.offer`): in the feed, on the
  card's page, and, for a typed ask, under the offer in the conversation where he typed it (which answers him, never
  "No answer"). STRIKE sends `strike` `{id}` once, on the link that is up, with Rule 8's guards (none for 0.8 s after
  the feed or the page moved; nor when the switch turned the key on). Then the row reads STRIKING until a `strike`
  event over the offer's span comes (the offer's card goes with the span; one left in a conversation reads STRUCK).
  With no link it reads STRIKE · NO LINK and takes no tap: nothing is kept for a later link (a tap not yet sent when
  its link drops is dropped too), and a tap out on a link lost before its strike came is his to tap again (a second
  tap strikes nothing more). Past the offer's 10 minutes, his tap sends nothing and the row reads OFFER LAPSED.
  Probes: `D3StrikeKeyProbes`.
- **Talk records and pages.** *(Merge's verifier, train 91, items 7 and 8)* The struck lines and talk cards (this
  session's, by id) leave every attended record the session has a visit in, the open visit's too
  (`Attendance.strike`; a talk card goes whole, its question and lines with it; the log line `strike` counts the
  records under `attended`), and the talks never again give the card writer a struck card as already on his phone
  (its number stays). A page is made no sooner than 8 minutes (`talks.ROOM_RESUME_S`) after its talk's last line
  while FAMILIAR_ROOM_TALK is not off, but not with it off, nor when recording was paused between the talk's end and
  the ask; so a page made from a record the strike changed whose `source.json` holds any of them (a line by its
  start and end, a talk card by its `at`: source.json keeps no ids) is taken down for good (`down_reason` `struck`),
  never remade by itself: a page is the model's whole text, and no part of it is known to be free of the minute.
  *(D3 Talk Start)* One whose `source.json` holds none of them stands, but its `heard_check` keeps only its verdict
  and numbers (the check read the whole record; its source can be the rest alone). Its `source.json`, `doc.json`, `private.html`, `page.html` and `page.txt` are written empty, never deleted, so the
  nightly copy to Vela (which deletes nothing) takes the empty files over its old ones, as it takes the rewritten
  record. Its shared copy comes off the host when anything of it was put there, on a thread, never under the
  strike's lock; a host that cannot be reached is logged (`pages_down_failed`) and asked again by the maker's sweep
  (`host_left` in page.json). *(d3; Astra on 8d99d6f8, item 3)* Before that step (which can wait on the page's lock
  while a publish holds it), the strike keeps it owed beside the page, `strike_owed.json`: a list of what to take down
  as times alone (a line's `start` and `end`, a talk card's `at`; never a word). The step clears its entry once run;
  every pass of the maker runs what is still owed first (`pages_strike_owed_done`), so a server stopped while the
  step waited finishes it at its next start, which runs the maker whenever one is owed, the switch off included.
  *(Astra on d566a2ef, item 1; on 2c635771)* Once the step finds the page's source holding what the strike took, its
  owed entry says so (`take_down` true, still times alone) before anything is wiped; then `source.json` goes first
  (a `recheck` or a nightly copy meanwhile finds none of it), the other forms, the request rows, the state and the
  host call. A step cut off part way (a SIGTERM kills its thread) is run again from that entry and finishes the
  whole take-down, whatever `source.json` then holds; the entry clears only after a whole run. A page composing at the strike writes nothing (as for any page taken down), and one
  begun from a copy of the record read before it writes nothing and is made at the next pass from the record as it
  stands (`pages_struck_while_reading`; *(D3 Talk Start, Astra on 8d99d6f8, item 1)* a strike from another process
  before the page's first write included, the check on or off: the record on disk lacks a line or talk card of the
  copy; *(Astra on ef1b1f0f, item 1)* the strike looks for the page's `source.json` under the page's lock, so that
  look at the disk and the first write are one step against it: a strike is seen there or finds the source written,
  and takes it down). *(Astra on 9ea22921, item 6)* A page's call out when a strike takes from its
  record (the check or a composing call; *(D3 Talk Start)* a strike from any process, the server's while `familiar
  pages make` runs included, when the copy was the record on disk as `make` began: a line or talk card of the copy
  gone from the record, never one added) is never asked again with that copy and writes nothing of it: its row in
  `pages/requests.jsonl` keeps its numbers and spend with `problems` emptied (`struck` true), the check's answer keeps
  its verdict and numbers (no `line`, `why`), and a page whose source held the span is down while any other waits
  (`waiting`, no try counted) for a later pass to make it from the record as it stands
  (`pages_struck_while_composing`). *(D3 Talk Start, Astra on 8d99d6f8, item 2)* A composing call's row is written
  under the page's lock, its strike asked there (a page down for a strike counts, whatever copy it was made from),
  and a retry is sent only after the disk and the page's state are asked again right before it: a page down, or a
  copy a strike took from, gets none (*(Astra on ef1b1f0f, item 2)* the retry's request is built first and then that
  look taken, under the page's lock, so only the sending follows it). *(Astra on 69f400eb, item 2)* A struck page's `page.json` keeps no quote
  (`problems` goes; `heard_check` keeps its verdict and numbers), and its rows in `pages/requests.jsonl` keep their
  numbers with `problems` emptied (`struck` true), rewritten under the lock the log's two appends take
  (`REQUESTS_LOCK`; a `familiar pages make` run by hand is another process and is not covered).
- **Before it is turned on.** Every item in `docs/research/d3-strike.md` ("Must fix before FAMILIAR_STRIKE is turned
  on") is closed, Astra's five on the stack and item 7 with them, and the stack verifier's most urgent (N1, N3a to c,
  the 5a cap) with N2 and N6; its smaller items are listed there as open. Atin said yes (Sun Dec 6, 8:30 AM) on one
  condition: "we don't want any data deletion without a UI confirmation". Astra's verification of train 103
  (9ea22921) and its repairs: `docs/research/d3-strike.md`, "Astra on train 103".
  (Any voice asking, a name as the subject and a typed dismissal only offer, and only his tap on STRIKE strikes; the
  span's end is fixed when it is offered.)
- **Beyond reach.** What a model was already sent (Anthropic, or Jev's provider when a client is plugged in) cannot be recalled.
- **Proof.** `tests/test_d3_strike.py` (the ask, the span, each file, made-up lines); `e2e/test_d3_strike.py`: a
  made-up session hears a story and "Hey Familiar, delete that.", and afterwards no file of the session or the home,
  no message replayed to a phone attaching later and no later model request holds the story's words, the audio over
  the span is zero and around it intact, and the notice says what was struck; a typed ask sent twice strikes once;
  with the switch off the same lines strike nothing.
