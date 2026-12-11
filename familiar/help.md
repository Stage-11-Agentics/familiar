# Familiar: the help an app question is answered from

<!-- The only source the server's answer to an "app question" may use (familiar/help.py; PROTOCOL.md w12). Update it
in the same change as the app or server behaviour it describes. Plain words; key names as the phone shows them. -->

Familiar on the iPhone, with the server on a computer of your own. The phone records the room, keeps the whole
recording on the phone and streams it to the server. The server writes the transcript, and the agent (GregorOvich or Phosphor) listens and now
and then puts a card on the phone. The phone never speaks.

## Starting and ending

- Start screen: choose the agent (GREGOROVICH or PHOSPHOR) and tap Start listening. "Knows you" means the agent
  draws on the whole canon. There is no other setting on the phone: no realm, no mode, no voice choice.
- To end: the Menu (top left of the live screen), then END SESSION. The rest of the audio is sent and the session
  closes; the state line reads ENDING · SENDING THE REST. The start screen comes back at once; it says when an ended
  session is still finishing in the background. Nothing is lost if the phone locks or loses signal while it finishes.
  End also ends any other session still recording, so one End always stops the mic.
- Start listening does nothing for a second after a session ends (it shows dimmed), so a double tap on End never
  starts a new session.
- Only one session records at a time. Start ends any other that is still recording. If one is recording that the
  screen does not show, the start screen says A SESSION IS STILL RECORDING with its own End, and the live screen says
  ANOTHER SESSION IS ALSO RECORDING · END ENDS IT TOO.
- Opening the app never turns the mic on. If the app was closed while a session recorded, the next launch shows
  SESSION LEFT OPEN · NOTHING IS RECORDING, with when it began and what is still unsent: RESUME goes on with the same
  session, END finishes it with what the phone holds. A link that drops while the app runs reconnects by itself.

## The live screen, top to bottom

- The state line: LISTENING · QUIET 02:14 (time since the last card), HOLDING ON THE PHONE · NOTHING LOST (no link
  to the server; the phone keeps recording and sends it all later), CONNECTING, NOT HEARING (the mic is down), or OFF THE
  RECORD with how long. Under it, SINCE 11:33 PM: when this session began. THINKING shows while the agent is working on a reply. At the right end, how long has been
  recorded today across every session (it starts again at midnight).
- What it hears: the last three transcript lines, newest last and largest. While you speak, the phone's own words
  show first (dimmer while still changing) until the server's line for the same speech replaces them.
- The feed: cards, newest in view.
- The bottom band: CHAT (type to the agent), HIGHLIGHT (keep what just caught your eye) and MY CARD (your contact
  card as a QR code).
- The Menu (top left): the settings, then FEEDBACK, Schedule, People, New cards, Mixer, Transcript, Tech and END
  SESSION.

## Recording and off the record

- The RECORDING key (red dot) shows the state; tap it to go off the record. It then reads PAUSED and the screen is
  framed in black and white stripes, with OFF THE RECORD · NOTHING IS HEARD. While paused nothing is recorded, sent
  or heard, typing is off, and the agent makes no requests. Tap PAUSED to go back on the record.
- An answer to a typed line that arrives while you are paused is not shown; once you are back, a notice says it
  was missed. Ask it again if you still want it.

## Cards

- A card leads with its subject: a person's name, or the card's text. Under it: the time and its kind (comment,
  question, fact, remember, answer, notice, help, feedback, mark).
- Tap a card to open it in full; CLOSE returns.
- A person card appears by itself when a speaker's full name is said (or a first name only they have). It shows the
  photo, the name, when they speak next with a countdown (Today 5:00 PM · in 1 h 25 min), who they are, and two
  questions worth asking (ASK, OR). "Heard as ..." means the name was matched from a near spelling.
- A person in full: the photo, name, status, the talk and countdown, then a row of link keys (PROFILE and TALK first,
  then X, SITE and the rest; each opens the page), Who, Lately, Talks (each title opens the talk's page), In their own
  words and On X, the dossier's opening, Ask, Links, and the line that named them. Every underlined link opens in a
  web view over the card; DONE returns to the card.
- A title in quotes underlined with dots is a named work: tap it for SEARCH (a web search for it), ASK FAMILIAR (asks
  the agent about it; the answer shows on the stage) or CANCEL.

## Rating a card (feedback keys)

- Under every card: LIKE and DON'T LIKE. After a side, its reasons appear: EXCELLENT, RIGHT TIME, NEW TO ME, RIGHT
  LEVEL, USEFUL; or NOT GREAT, WRONG TIME, TOO BASIC, TOO TECH, MISS.
- A reason sends at once. A side alone waits 6 seconds for a reason, then sends; tap the side again to send it now.
  Feedback is sent once: the keys then lock and the line under them reads Sending, then Sent. End sends any waiting.
- Ratings go to the agent, which learns what you liked. They are not a way to send notes about the app (see feedback
  items below).

## TO SAY cards (lines for you to say)

- The phone never speaks. A line the agent would have said shows as a card marked TO SAY: say it yourself if you
  like it.

## Highlights (HIGHLIGHT)

- Tap HIGHLIGHT, in the bottom band, to keep what just caught your eye: the last minute, from the start of the line
  that was under way then, and the line under way at the tap. The key reads KEPT and the time for a few seconds, a
  card says what was kept, and soon after a card about that stretch follows under it.
- Off the record the key is dimmed and keeps nothing. With no link, the tap is kept with its time and sent later.
- The Captain lists them with your marks (`familiar marks`).

## Conversation mode (a guest talks with GregorOvich)

- When the Menu has a TALK WITH GREGOROVICH row, it opens a guest screen: hand the phone over, and the guest speaks
  (or types) and reads GregorOvich's answers in large type. A turn goes after a short pause or on SEND.
- It tells the guest they are talking with an AI through your phone and that it is recorded. While it is open the
  room's cards are held; recording goes on.
- It ends on END, on the guest's goodbye, or after 90 seconds with no turn.

## Typing to the agent

- Tap CHAT, type and tap Send. A typed line is always answered with an answer card, or a notice saying why there
  was none ("Type it again to ask again"). Answers are written by Opus and are text only, never spoken.
- Answers are short (about 30 words) unless you ask for more: "as long as you want", "in detail", "go long", "full
  answer", "tell me more", or "More?" typed alone. Then the answer can run to about 250 words and shows whole in the
  conversation.

## App questions (questions about Familiar itself)

- Say or type "app question" with your question, before or after it: "App question: how do I end a session?" or "How
  do I go off the record? App question." Said alone, the next thing you say is taken as the question (typed alone,
  the next thing you type).
- The answer is a help card, from this help text only. When the help does not cover it, a notice says so.

## Feedback items (notes about the app for the Captain)

- The FEEDBACK key: FEEDBACK in the Menu (just under the settings, on the start screen's Menu too), or FEEDBACK
  beside SEND on a card's page (the card goes with your words) and on the CHAT page (what you send then goes to the
  Captain, not the agent). Type it and tap SEND. It works off the record too; with no link it waits on the phone and
  goes later.
- Each is confirmed by a "Noted for the Captain" card.
- Or say or type "feedback item" with what you want to note: "Feedback item: the countdown is wrong for Saturday" or
  "The photo never loaded. That's a feedback item." Typed, "feedback:" at the start works too. Said alone, the next
  thing you say is the note. Said last, with nothing after it ("... Feedback item."), the next thing you say within
  20 seconds is the note, else the words before it; to note what you just said, say "that's a feedback item".
  "That's a feedback item" right after an app question notes that question.
- "App request", "feature request" and "bug report" work exactly as "feedback item" does, said or typed, before or
  after: "App request: bigger cards", "bug report: the photo never loaded" (typed), or "So that's an app request."
  after you say what you want. Say them bare or with "that's a": "a bug report" or "I have a feature request" counts
  as the room talking. "App requests" works too when it starts what you say, with a colon or a full stop ("App
  requests: bigger cards", or "App requests." and then what you want), since speech-to-text often writes "app
  request" that way; said twice before your words, it is still one note.
- Typed, "log that as feedback" (or "log this as feedback", "that's feedback") at the start works too: "Log that as
  feedback: the cards are too small", or "Log that as feedback." alone to note the line you typed just before it.
- It is logged with the lines just before it, for the Captain, and a feedback card confirms it: "Noted for the
  Captain: ...". The Captain lists them all with `familiar feedback`.
- Asking how to log feedback ("App question: how do I log feedback items?" or "... make an app request?") is an app
  question, never an item; said without "app question" it goes to the agent like anything else said.

## Marks (keeping a moment)

- Say "mark that" to keep the moment: "Mark that." or "Mark that: ask her about the vagus paper." It keeps the time,
  what was said in the 90 seconds before, and your words with it. A mark card confirms it: "Marked 3:42 PM".
- Typed, "save this", "save this conversation", "mark this" or "keep this" at the start of a sentence works too. A
  question after it ("Save this. What did she mean?") is marked and also answered by the agent.
- The Captain lists them all with `familiar marks`, each with the lines just before and just after it.

## My day (the talks you picked)

- Your day is the talks you picked in advance, kept on the server. Change it whenever plans change: say or type "my
  day" with what you want, as in "My day: Rosalind instead of Dagny Ferreol.", "My day: skip the 3 PM." or "My
  day: coffee with Juno at 4." (typed, "day:" works too). Everything you say after "my day" counts, several sentences too. A
  day card says what changed, anything it could not do, and what is left of today. "My day?" alone, said or typed,
  shows what is left of today at once.
- "My day" counts only at the start of what you say. Inside a sentence ("my day was long") it is the room's.
- The first Start of each part of the day (morning, afternoon, evening) opens with one card: where and when you are,
  and what is next on your day, with the Morning Star for today when there is one. At most one every two hours. Until
  4 AM it is still the evening before, so a Start after midnight leaves the morning its own card; a session left open
  overnight gets the morning's card when the phone first reconnects after 4 AM, or, if it never dropped, at the first
  line heard after 4 AM.
- Your day is personal: a client meeting never reads or changes it.

## Transcript and Tech

- Menu, then Transcript: the whole transcript of the session.
- Menu, then Tech: what the agent is doing: each request (what started it, thinking, what it made or why it showed
  nothing), each model call with its time and cost, the session's spend, the link and the phone's own words.

## When something seems wrong

- No cards for a while is normal: the agent stays silent unless a card clearly earns a glance.
- HOLDING ON THE PHONE · NOTHING LOST: the server is out of reach; keep going, everything is sent later.
- A card that says "notice" explains why something got no answer.
- Anything else: say "feedback item" (or "bug report") and describe it.
