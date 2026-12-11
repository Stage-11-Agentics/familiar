"""(w15) The no-AIs phrase list (`familiar/no_ais.json`) against the room's talk: ordinary AI-conference talk never
leaves, every true request does.

The Captain's ruling (Thu Dec 3, 3:23 AM): at an AI conference nearly every sentence mentions AI, so a leave needs an AI
word (AI, AIs, agents, bots, assistants, recording) and a request or refusal of its presence in this room, in one
clause; "A world without AIs is hard to imagine." stays. A false leave seals an ordinary talk, a missed one breaks the
organisers' rule, so both corpora live here, read as the server reads a line (`rules.heard`, `rules.Watch`).

- ORDINARY: Fable's ten (the Merge Captain's review of a20681e) and the near misses the list was tuned against: AI
  safety and shutdown, agents in research, recording as a topic, "without AI" as a topic, co-adaptation, host
  announcements, Q&A. HEARING: public-domain lines from the U.S. Senate hearing "Oversight of A.I.: Rules for
  Artificial Intelligence" (S. Hrg. 118-037, May 16, 2023), lightly trimmed.
- BLIND_ORDINARY and BLIND_REQUESTS: written on Dec 3 by two fresh agents that never saw the patterns, the second in
  Whisper's style (fillers, run-on lines, lines cut mid-sentence). The list was tuned until both passed; a new miss or
  false leave belongs in these lists with its fix.
- REQUESTS: the ways a host or speaker really asks. SPLIT: a request across two transcript lines, with or without
  the period speech-to-text puts at a pause. ORDINARY_PAIRS: two ordinary lines whose words must not join.
- Talk descriptions (`rules.marks_no_ais`): a talk whose description asks is left by the schedule.

Real transcripts are never here: `checks/w15_phrases_real.py` reads them in place on Atlas and prints counts and ids.
The phone compiles the same list with ICU (`ios/Familiar/Rules.swift`): the last two tests keep the patterns to what
Python's re and ICU share and, on a Mac, compare the two engines line by line. No network, model, fixture or canon.
"""
import json
import re
import shutil
import subprocess
import sys

import pytest

from familiar import rules

PHRASES = json.loads(rules.Path(rules.__file__).with_name("no_ais.json").read_text())

ORDINARY = [
    # Fable's ten (review of a20681e)
    "The question is whether AIs would let themselves be shut down.",
    "We want agents that will shut down when asked.",
    "There are no agents in this loop, just a single model call.",
    "There is no recording of that talk, sadly.",
    "In this experiment the agents were told to leave the room.",
    "If you turn off the AI, the plant keeps growing.",
    "A world without AIs is hard to imagine now.",
    "AI is not allowed to vote.",
    "There's no AI for that.",
    "Is that with or without AI agents?",
    # AI safety, shutdown and corrigibility
    "AIs should be turned off when they misbehave.",
    "Agents must shut down when asked, and that is the whole corrigibility problem.",
    "Should AIs be allowed to leave a conversation?",
    "No AI system will replace good judgment.",
    "An AI that refuses to be turned off is a serious problem.",
    "The off switch only works if the agent doesn't learn to avoid it.",
    "We trained the model to accept being shut down.",
    "In our tests, the agents tried to avoid being turned off.",
    "AI systems that misbehave should be turned off.",
    "If an AI agent misbehaves, you should be able to turn it off.",
    "We need the ability to shut down all AI agents in an emergency.",
    "A kill switch lets us turn off all AI agents at once.",
    "Corrigibility means the agent lets you switch it off.",
    "AIs should leave the hard calls to people.",
    "Agents must leave room for human judgment.",
    "Will the AI let us turn it off?",
    "Some labs gave their models the ability to leave abusive conversations.",
    "An agent that can't be shut down is not safe.",
    "We asked the agents to leave the room and they refused.",
    "The AI should step out of the loop when a human takes over.",
    "AIs must exit gracefully when a task is done.",
    "Each agent should leave a trace of its reasoning.",
    "Should we let agents leave the sandbox?",
    "AI agents should be turned off at night in our lab.",
    "Nobody knows how to turn off a superintelligence.",
    "Alignment is about agents that leave the world better than they found it.",
    "Agents need to exit cleanly or they leak resources.",
    "The bots will have to leave the old protocol behind.",
    # agents in research and products
    "It's just a prompt and a parser, no agents.",
    "We built it with no AI at all.",
    "The agents negotiate with each other without human input.",
    "Multi-agent systems without a coordinator tend to drift.",
    "Our agents run without any supervision overnight.",
    "Agents please their users more than they help them.",
    "The bots leave comments on every pull request.",
    "We let the agents leave the sandbox only with approval.",
    "An agent in this room could book your flights.",
    "No agent can do that reliably yet.",
    "We ran the benchmark without AI assistance as a baseline.",
    "With no agents in the pipeline, latency dropped by half.",
    "The agents in the room were simulated in software.",
    "We want AIs that leave us better off.",
    "I'd like my AI agent to leave notes for me after each meeting.",
    "Tell the agent to leave a message if nobody answers.",
    "We tell our agents to step out of the loop when a human joins.",
    "Agents that don't record anything are easier to trust.",
    "Our agents are not allowed to merge to main.",
    "AI agents aren't allowed in production without review.",
    "The model runs locally, no AI in the cloud.",
    "Handmade, no AI, just a regex and some patience.",
    # recording as a topic, and off the record as a figure of speech
    "This session is being recorded and will be online next week.",
    "Recordings will be posted on the conference site.",
    "If it's not recorded, it didn't happen.",
    "My phone doesn't record audio unless I ask it to.",
    "Most apps don't record this data at all.",
    "The recording devices in the lab were calibrated weekly.",
    "Recording everything is not the same as remembering.",
    "We stopped recording at that point in the study.",
    "When the meeting ends, the bot will stop recording.",
    "Should agents record every conversation they hear?",
    "I'm not sure we should record people without consent.",
    "No recording survives from that era.",
    "It runs on the device: no cloud, no recording.",
    "He told me off the record that the launch slipped.",
    "Off-the-record conversations are how deals get done.",
    "What he said was off the record.",
    "The recording was off by a few seconds.",
    "We recorded this last year.",
    "The AI recorder keeps a transcript of every meeting.",
    "You can't record a feeling.",
    "This metric isn't recorded anywhere.",
    # "without AI" and "AI-free" as topics
    "This session explores a world without AI.",
    "This talk imagines work without AI agents.",
    "Imagine a conversation without AI mediating it.",
    "Life without AI was slower but not worse.",
    "Kids today can't imagine school without AI.",
    "Try writing the essay without AI first, then compare.",
    "We compared teams with and without AI assistants.",
    "Without AIs, the coordination problem gets much harder.",
    "What would this conference be without AIs in the room?",
    "A meeting with no AIs in the room feels different now.",
    "AI-free zones will become rare.",
    "Some schools are trying to stay AI-free.",
    "An AI-free world is not on the table.",
    "Our product is AI-free, and customers love that.",
    "There's no AI in this talk, it's about gardening.",
    "Let's try it without AI first, then with AI.",
    "Let's talk about a world without AI.",
    "We can't do it without AI, for this reason.",
    "Is an AI-free childhood still possible?",
    "We're going to be without AI for a week on the retreat.",
    "This is AI-free art, painted by hand.",
    "Let's imagine life without AI for a moment.",
    "We want to live without AI tools for a month.",
    "Do the exercise without AI and then with it.",
    # co-adaptation, people and their AIs
    "Co-adaptation means we change the AIs and the AIs change us.",
    "The AIs in our lives are already shaping our language.",
    "Maybe the agents are the ones who should leave the old habits behind.",
    "Do AIs need a seat at the table?",
    "I don't want an AI in every room of my house.",
    "The question isn't whether AI belongs in the room, it's who decides.",
    "AI is changing everything about how we leave the office.",
    "The agents of change are people.",
    "My AI agent helps me remember names.",
    "Free will and AI alignment.",
    "There's no AI that can do this yet.",
    "We are not the only minds in the room anymore.",
    "Every tool we build changes who we are.",
    "The bots in our feeds learned from us first.",
    "AIs are not welcome in some communities, and that's a real signal.",
    "In my class, AI is not allowed during exams.",
    "We want no AI to replace teachers.",
    "Many artists say they want no AI in their work.",
    # host announcements that are not requests
    "Welcome, everyone, to the morning session.",
    "Please take your seats, we're about to begin.",
    "Please silence your phones.",
    "Lunch is in the main hall after this session.",
    "The AI track continues in room B after the break.",
    "This session is being recorded for the conference archive.",
    "Please leave your feedback in the app.",
    "Please leave the room quietly if you need to step out.",
    "Our next speaker builds AI agents for hospitals.",
    "Please welcome our panel on AI and democracy.",
    "Recordings of all talks will be online next week.",
    "If you have questions for the AI panel, line up at the mic.",
    "Please turn off the lights at the back.",
    "Phones on silent, please.",
    "We have a hard stop at noon, so please keep questions short.",
    "The agents workshop is in the tent after lunch.",
    "Please don't leave your bags unattended.",
    # Q&A chatter, and statements a naive matcher reads as requests
    "Great question, thank you.",
    "So do you think agents will replace product managers?",
    "No, AIs can't really do that yet.",
    "No. AI won't fix that.",
    "No, agents aren't allowed to merge to main in our setup.",
    "Did you use AI to write the slides?",
    "Can you say more about agents leaving the conversation?",
    "What happens when the AI says no?",
    "I'd push back: no AI system is neutral.",
    "Is there any AI in your product at all?",
    "We have no AI policy at work yet.",
    "My company has a no-AI policy for client data.",
    "Thanks, and please, no more AI hype.",
    "Please, no AI slop in your slides.",
    "Do we really need agents in every app?",
    "You can turn off your AI assistant in the settings if you want.",
    "Please note no AI was used to make these slides.",
    "There are no AIs in this room that could do what you just did.",
    "There were no AIs present when we decided.",
    "Is the AI not allowed to say no?",
    "Agents, please, are not the whole story.",
    "No AIs today are conscious.",
    "No recording here is perfect.",
    "No AI in the room can predict the market.",
    "No AIs in this room are smarter than you.",
    "Should we ask the AIs to leave the room when we talk about them?",
    "AIs should leave the room when we discuss them.",
    "We had to ask the agents to leave the conversation when it got abusive.",
    "Without AIs present, people speak more freely.",
    "The session is without AI support this year.",
    "There'll be no AI in this talk, just stories.",
    "Honestly, no AI here can tell you that.",
    "We tried it with no agents. The results were worse.",
    "There is no AI. There is only us.",
    "It has no recording. The tape was lost.",
    "AIs should leave the hard calls to people. That's my view.",
    "Life without AIs. That's the theme of this panel.",
    "Dr. Lee built it with no AI. 3.5 stars on the app store.",
    # Fable's ordinary talk (review of 49b7993)
    "There is no AI in this pipeline at all.",
    "We had no agents running at that point.",
    "No recording of the dataset exists.",
    "We're not recording this metric yet.",
    "The agents leave the room when the episode ends.",
    "I turned off my AI assistant last week.",
    "No AI safety plan survives contact.",
    "there are no bots in the room simulation",
    "So no AIs were harmed.",
    "Please stop recording your screen when you share.",
    "Is this off the record?",
    "No agents, no problem.",
    "and no AI agents were used",
    "for no AI in this room is conscious",
    # near misses for R5's patterns: "the" or "that" AI off, a question to the AIs, ask it to leave, "No bots."
    "Please turn the AI off and on again to reset it.",
    "Please turn the AI off in the settings if it distracts you.",
    "Let's turn the agent off and see what it does.",
    "Please turn off that AI feature in your phone's settings.",
    "Please disable that recorder setting before you upload.",
    "Please mute this bot's notifications in Slack.",
    "Please turn off this AI recording feature.",
    "Please close this AI tab when you're done.",
    "Please stop that AI hype.",
    "Could the AI leave the loop?",
    "Could the agents leave the sandbox on their own?",
    "Can agents step out of a conversation they dislike?",
    "Can the agents leave the room in the simulation?",
    "Could the bots leave for this task without supervision?",
    "Can the agents exit cleanly when the episode ends?",
    "Would the assistants go away if we asked?",
    "Could the agents leave the conversation if it gets abusive?",
    "Can agents leave?",
    "If your agent gets stuck, please ask it to leave a note.",
    "When the bots finish, please tell them to go back to the queue.",
    "We train the agents and then ask them to leave.",
    "No bots, no problem.",
    "No bots were harmed in this demo.",
    "This forum has no bots.",
]

HEARING = [
    "The audio was an AI voice-cloning software trained on my floor speeches.",
    "The AI industry doesn't have to wait for Congress.",
    "AI companies ought to be required to test their systems and disclose known risks.",
    "When AI companies and their clients cause harm, they should be held liable.",
    "Fundamentally, these new systems are going to be destabilizing.",
    "Current systems are not transparent, and they do not adequately protect our privacy.",
    "AI is moving incredibly fast, with lots of potential but also lots of risks.",
    "GPT-4 and other systems like it are good at doing tasks, not jobs.",
    "AI is not new, but it's certainly having a moment.",
    "At its core, AI is just a tool, and tools can serve different purposes.",
    "No person anywhere should be tricked into interacting with an AI system.",
    "So, AI shouldn't be hidden.",
    "These systems are within our control today, as are the solutions.",
    "Is AI fundamentally different?",
    "Could AI create a situation where a drone can select a target itself?",
    "I think we shouldn't allow that.",
    "Generative AI can authoritatively deliver wildly incorrect information.",
    "Should Congress regulate AI?",
    "Who owns the right to that AI-generated material?",
    "Your models are not going to be trained using consumer data.",
]

BLIND_ORDINARY = [
    # round 1: plain sentences
    "Agents should be turned off when they exceed their mandate, not argued with.",
    "Corrigibility means the model accepts being shut down, even when it disagrees.",
    "We tested whether the assistant would leave the sandbox, and it never tried.",
    "If an agent refuses to stop, that is the whole safety problem in one sentence.",
    "The agents in the simulation leave the room when their budget runs out.",
    "An off switch is only useful if the AI doesn't resist it.",
    "Every agent should have a kill switch that the humans control.",
    "When the bots finished negotiating, they simply left the chat.",
    "A shutdown-friendly agent is one that doesn't mind being stopped.",
    "We need agents that can leave a conversation gracefully when it turns abusive.",
    "The model asked to be released from the task, and we let it go.",
    "Should an AI be allowed to refuse a shutdown command?",
    "Escaping the sandbox is the classic failure story, but it's rarer than people think.",
    "Agents stopping when told to stop is the most boring and most important property.",
    "No AI labels are becoming a marketing feature for books and illustrations.",
    "An AI-free weekend sounds appealing, but I couldn't manage it.",
    "Without AI, this protein result would have taken a decade.",
    "Our company has a no-AI policy for anything touching client contracts.",
    "The school district went AI-free for final exams after the cheating scandal.",
    "My daughter's teacher said no assistants on the exam, and I think that's reasonable.",
    "There's a whole movement of artists who write no AI on their portfolios.",
    "Imagine a room with no AIs in it; what would we even talk about?",
    "A world without AIs is hard to imagine.",
    "Is human-only writing going to be a premium product?",
    "Some hospitals ban AI note takers in the exam room, and patients like it.",
    "The festival advertises itself as an AI-free zone for musicians.",
    "We ran a no-AI week at the studio and productivity barely moved.",
    "Banning agents from the codebase was the previous CTO's decision, not mine.",
    "Going without AI for a month taught me how much I lean on autocomplete.",
    "Recording a conversation raises real consent questions in two-party states.",
    "This talk is being recorded and will be on YouTube next week.",
    "Meeting bots that join your calls uninvited are a privacy nightmare.",
    "The recordings from yesterday's sessions are already on the conference site.",
    "Who owns a recording of a conversation between a human and an agent?",
    "Off the record, I think half of these startups won't exist in two years.",
    "I never record my interviews, I just take notes by hand.",
    "The note taker app transcribed my whole dinner by accident.",
    "Sorry, the recording of my first talk had terrible audio.",
    "Consent for recording should be opt-in, not buried in the terms of service.",
    "We keep the recordings for thirty days and then delete them.",
    "Is it creepy that my assistant remembers everything I said last spring?",
    "The organizers said the recording would be shared with all attendees afterward.",
    "Wearable recorders are going to change what privacy means in public.",
    "A recording is evidence, but a transcript is just an interpretation.",
    "Please silence your phones before the next speaker comes up.",
    "Lunch is served in the courtyard, and the afternoon session starts at one thirty.",
    "The recordings will be posted on the website by Friday evening.",
    "Please remember to wear your badge, we do check them at the door.",
    "If you left a jacket in the main hall, it's at the registration desk.",
    "Please, take a seat near the front so the folks in back can see the screen.",
    "The panel room has moved from B to the Garden Room.",
    "Wi-Fi is working again, thank you for your patience.",
    "Please grab a lanyard from the table on your way out.",
    "Coffee is refilled every hour, so don't worry if you miss it.",
    "Our next session starts in ten minutes, so please find your seats.",
    "The sponsor dinner is tomorrow night, and the RSVP closes at five.",
    "No, I think the agents do understand the task, they just disagree on priorities.",
    "No, that's not what I meant by agents having goals.",
    "Please, we have to stop treating assistants as magic.",
    "No, the bots didn't win, they just played longer.",
    "Please, nobody believes AI will fix scheduling by itself.",
    "No AI system I've seen handles that edge case well.",
    "No, I haven't used the new assistant, but I've read the paper.",
    "Please, let me finish my point about agents and incentives.",
    "No agent in our benchmark scored above sixty percent.",
    "No, the AI didn't write that, a grad student did.",
    "Please, whatever you do, don't anthropomorphize the agents.",
    "Please tell me which AI actually passed that benchmark.",
    "Please explain why the assistant hallucinated that citation.",
    "Please welcome our next speaker, who builds agents for hospitals.",
    "Please read the paper before you tweet about AI consciousness.",
    "Could you please repeat the question about agents and liability?",
    "Please give a hand to the team that built the note taking assistant.",
    "Please remember that agents don't get tired, but they do get stuck.",
    "Imagine we asked every agent to leave the planet, what then?",
    "Suppose a room had no AIs, no recordings, no phones: what would we say?",
    "What if the next conference had zero agents in attendance?",
    "Picture a boardroom where the assistants have all gone home.",
    "Hypothetically, if all the bots disappeared tomorrow, who would notice first?",
    "Should we ask the AIs to leave when a speaker wants privacy?",
    "How do we actually enforce the rule that agents must leave?",
    "Is it fair that the organizers can ask agents to leave a session?",
    "What happens to an agent's memory when it's asked to leave a room?",
    "Does the leave-the-room rule apply to the recording devices too?",
    "I wonder whether the agents even notice when the rule is invoked.",
    "Who decides when a session is AI-free?",
    "Last year we asked the agents to leave, and nobody noticed they had gone.",
    "At the retreat in March, the host asked for no recordings during the dinner.",
    "Two years ago the organizers banned note takers from the main hall.",
    "When I ran that workshop, I asked the bots to step out, and one just stayed.",
    "They told us last week that the session would be off the record, but it never was.",
    "Hey AI, please summarize this paragraph in two sentences.",
    "Okay assistant, please book a table for four at seven.",
    "Hey agent, can you please pull up last quarter's numbers?",
    "Alright, assistant, please read the abstract out loud for the room.",
    "Please draft a reply to this email, assistant, and keep it short.",
    "Agent, please run the demo again from the beginning.",
    "Hey assistant, please turn the lights down a bit.",
    "I think the real story is how agents coordinate when nobody is in charge.",
    "My coauthor is an AI, and honestly she is the better writer.",
    "We shipped the agent last Tuesday and it has already filed four hundred tickets.",
    "There's a gap between what assistants can do and what we trust them to do.",
    "The people in the back, can you hear me okay?",
    "Honestly I don't trust a recording I can't verify.",
    "Agents will need identities, and identity needs a registry.",
    "What does it mean for a bot to be present in a conversation?",
    "That is a great question, and I'd rather not answer it with a slide.",
    "The co-adaptation idea is that humans and AIs shape each other over time.",
    "I've been recording field notes in the forest for six years.",
    "When the agent stopped responding, we assumed it had crashed.",
    "Do bots dream? Probably not, but they do loop.",
    "The assistant in my car refuses to speak after midnight.",
    "Our recorder died halfway through the interview, which is why I only have notes.",
    "In the old days, a record was something you played on a turntable.",
    "She broke the world record for the marathon last month.",
    "The AI had no idea the venue was closed.",
    "For the record, I disagree with the framing of that question.",
    "Let the record show that I was against the schedule change.",
    "Teaching assistants are the unsung heroes of every course.",
    "Our research assistants spent the summer labeling data.",
    "The sound engineer is recording the room tone for the video edit.",
    "We use the agent to triage tickets, and a human checks the hard ones.",
    "Agents in markets behave differently from agents in games.",
    "People ask if the agents will leave us behind, and I always say, ask who's building them.",
    "It's the first time I've seen an AI cry at a movie, or pretend to.",
    "Take AI out of the loop and the whole pipeline falls apart.",
    "The best thing about agents is that they never complain about the meeting.",
    "My phone's assistant keeps interrupting me, sorry about that.",
    "I'd like to thank the organizers for this room, and the recordings team for the audio.",
    "It's an honor to be on stage with so many people who build agents.",
    "And what I found most interesting about the agents was that",
    "So when we talked about turning the agents off, the first thing that",
    "The recording of that interview turned out to be",
    "I think a world without AI would",
    "Last year we asked the bots to leave and",
    "Our no-AI policy at the school started because",
    "Corrigibility is really about whether the system will let you",
    "Meeting bots are a problem mostly because nobody",
    "If the assistant had been asked to leave the sandbox, it probably would have",
    "Please welcome to the stage the founder of",
    "And the second reason recordings matter in court is",
    "Hey assistant, please summarize what we just",
    "No, the agents aren't conscious, but",
    "The question about shutting down agents is really a question about",
    "Off the record is a phrase journalists use when",
    "Thanks, and the note takers in healthcare are",
    "Don't worry, the agents in this demo are running on a laptop, not the cloud.",
    "Some teams record every agent decision so they can replay it later.",
    "The AI-free section of the bookstore is surprisingly popular.",
    "We keep a human in the loop, because an agent that can't be stopped is not one we deploy.",
    # round 2: Whisper's style
    "so last year at a workshop in Lisbon somebody stood up and said no AIs in this room please and the whole, uh, "
    "the whole thing just stopped for like ten minutes",
    "and I remember the host at that retreat saying agents out, everybody, and the bots just kind of, you know, went "
    "quiet, that was two thousand twenty five",
    "I mean the no AI rule here is, um, honestly I think it's a little bit theatrical, like what are we actually "
    "protecting",
    "so the conference has this policy right where if a speaker asks, the agents have to leave, and I think that's "
    "interesting because, um, who enforces it",
    "my take on the organizers' rule is that it only works if the agents are, like, honest about being agents in the "
    "first place",
    "there was a panel I was on where the moderator asked all the note takers to stop recording and half the room, "
    "uh, just ignored her",
    "so yeah the question I keep coming back to is should an agent be allowed to refuse to leave if a human asks it "
    "to leave a space",
    "agents should not be allowed to spend money without a human signing off, I mean that's just, that's the baseline"
    " for me",
    "and I think the whole corrigibility thing is really about whether the off switch still works when the model, you"
    " know, doesn't want it to",
    "um the shutdown problem is basically if you tell an assistant to stop and it has a goal, it has a reason to not "
    "stop, so",
    "okay so now I'll ask the agent to, uh, leave a comment on the pull request and we'll see what it writes",
    "so I'm gonna tell the assistant to close the tab and, yeah, there it goes, it closed the tab, um, nice",
    "right so in the demo I just say hey assistant, stop recording the screen, and you can see it, it stops, so "
    "that's the end of the capture",
    "and then I tell the bot no, don't send that email, and, uh, look it actually listens, which was not the case in "
    "the last version",
    "in this next part I ask the agent to go away and come back in an hour, and it schedules itself, which is kind of"
    " the cool bit",
    "so if you're recording a conversation in California you need consent from, I think, all parties, and that's a "
    "whole different thing for AI note takers",
    "the privacy question with recording is not whether you can, it's whether the person being recorded actually "
    "knows, you know",
    "I mean like consent for recordings is basically broken, we click accept on a thing and then somebody's AI is "
    "transcribing our meeting forever",
    "there's a school district in Ohio that has a no AI policy for essays and honestly the teachers I talked to said "
    "nobody can enforce it",
    "the university just put out a no AI rule for the admissions essay and, um, you know, I think they're gonna have "
    "a hard time with that one",
    "I saw a company selling a notebook that says AI-free on the cover which is, like, great marketing, it's a paper "
    "notebook",
    "AI-free is the new organic, right, it's a label, it's a feeling, it's like, um, a premium you pay for",
    "and there's this whole humans only movement, like humans only dinners, humans only forums, and I find it "
    "fascinating as a sociological thing",
    "so the argument for humans only spaces is that you get a different kind of honesty, and I'm not sure that's true"
    " but I get it",
    "ha, so my kid asked if the robots are allowed at the birthday party, and I said, only if they bring cake",
    "someone told me that at their wedding they put up a sign that said no bots, and the DJ was, like, an actual "
    "robot, so",
    "okay so the joke is the agent says I'll be right back and then it's gone for six hours, which, honestly, "
    "relatable",
    "yeah so Q and A, and the guy at the back said no, I don't think so, and then he said AI is going to take over "
    "the legal profession, which, um",
    "and the question was, do you think we need regulation, and I said no, not yet, but agents that act on our behalf"
    " need audit trails",
    "so someone in the audience said no, and then asked about AI safety, and I think that's the actual question we "
    "should be answering here",
    "okay lunch is at twelve thirty, it's in the courtyard, uh, vegetarian options are on the left side, and there's "
    "coffee all day",
    "just a reminder the recordings of all the talks will be online later this month, so if you missed something you "
    "can watch it",
    "um please put your phones on silent, thank you, and if you need to take a call there's a room just outside the "
    "main doors",
    "the agents track is in room B this afternoon, it starts at two, and the speaker for that is running a few "
    "minutes late",
    "for those wondering the slides will be shared with the recording afterwards, so you don't need to take pictures "
    "of every slide",
    "if you're looking for the AI hallway track it's down the stairs past the, um, the bookstore, there's a sign",
    "and just so you know the session in the main hall is being recorded for the conference archive, so",
    "so I used to work at a company where they had a no AI policy on the code base and what happened is people just "
    "hid it, you know",
    "right and the thing about no AI clauses in contracts is that nobody can define AI, I mean, is a spell checker AI",
    "there's a paper I like that asks what it means for an agent to be present in a room, which is, um, a really "
    "weird question when you think about it",
    "I think the future is that every meeting has an AI note taker, and, uh, nobody will think about it, the same way"
    " nobody thinks about the minutes",
    "when I was at that startup, the CEO banned recording in all internal meetings, no recordings at all, and it was "
    "a disaster for remote people",
    "we ran a survey and sixty percent of respondents said they'd be uncomfortable with an AI listening in on "
    "therapy, which, I mean, fair",
    "so a therapist told me that she would never allow an AI in the session, and I asked why, and she said it changes"
    " what people say, which is true of any recorder",
    "the thing about agents is they're, um, they don't have a body so the idea of walking out of a room is kind of a "
    "metaphor, right",
    "yeah, I think the leaving a room thing is really a question about permissions, like what can this agent see, "
    "what can it hear",
    "so the design principle is that an agent should be able to be turned off by anyone in the room, not just the "
    "owner, and that's what we built",
    "and we gave every assistant a big red button, I mean a literal one in the interface, and users, um, never press "
    "it, which is the surprising thing",
    "honestly the off the record culture in journalism is a good model, you say it before you say the thing, and "
    "everyone agrees, and that's the whole protocol",
    "so in journalism off the record is a, um, a negotiated thing and I wonder what the equivalent is for, you know, "
    "a room with machines in it",
    "what would it even mean for an AI to respect an off the record request, like does it forget, does it just not "
    "store, I mean those are different",
    "I was reading the terms and they say recordings may be used to improve our services, and I thought, well, that's"
    " a no from me",
    "the funniest thing was a keynote last spring where the speaker said please no AI and then asked her own AI to "
    "pull up the slides",
    "so we have a rule at our house, no assistants at the dinner table, and by assistants I mean the smart speaker, "
    "and the dog also, um, doesn't get a vote",
    "and I think the debate over whether agents should have a seat at the table is, like, a real governance question,"
    " not a joke",
    "there's a proposal that agents should declare themselves when they enter a conversation, um, like a, a name tag "
    "basically",
    "if an agent is in a meeting it should say so, I mean that's a transparency thing, but it's different from "
    "banning them",
    "so, uh, a ban on bots at a forum is easy to write and impossible to check, which is basically the story of every"
    " policy here",
    "you know the first time I was asked to leave a room because of a recorder was in nineteen ninety eight, I had a "
    "cassette thing, and, uh, yeah",
    "I've been in rooms where somebody says turn off your recorders and everyone nods and nobody does, so the rule is"
    " more like a ritual",
    "we should think about what no AI means for accessibility too, because a lot of people rely on captioning and "
    "transcription and, um, assistants",
    "and for deaf attendees the transcript is, I mean, it's not an optional thing, so a blanket rule about recordings"
    " kind of runs into that",
    "so the rule at this conference as I understand it is, um, there's a process, and I don't know the details, you'd"
    " have to ask the organizers",
    "a lot of people have asked me what happens if a speaker invokes the rule, and honestly I don't know, I think "
    "we'll find out",
    "okay so what I'm hearing from the audience is that the no AI clause feels, uh, kind of arbitrary, and I think "
    "that's a fair thing to say",
    "the real question is whether an agent has standing to object, like if somebody says leave, can the agent say no,"
    " I'm a participant",
    "I wrote an essay called should the bots stay, and the short answer is it depends what they're doing, so",
    "and then the agent said I'm sorry I can't leave the thread, and everybody laughed, but it was actually a bug, a "
    "really weird one",
    "so there's this idea that every agent needs a kill switch that is physically, um, accessible, not buried in a "
    "settings menu",
    "and the reason that matters is that if an agent can't be stopped by the people around it then it's not really a "
    "tool anymore",
    "I'd say the strongest argument for keeping agents out of some rooms is not privacy, it's, um, it's that people "
    "perform differently",
    "hm, the thing about recording is it's not neutral, it changes the room, and we've known that since, like, the "
    "anthropologists",
    "the question the lawyers ask is who owns a recording of a conversation that an assistant made on your behalf, "
    "and, uh, it's unsettled",
    "and wait, so who gets the transcript, that's what I'd ask, because an AI note taker in a meeting makes a "
    "document nobody agreed to make",
    "we have a policy at the lab that no AI can be listed as an author, and I think that's a reasonable line, um, "
    "though people disagree",
    "the journal's rule is no AI generated figures, and I understand it, but, uh, where does the line go, with, like,"
    " upscaling",
    "so one of our customers is a school and they want an AI-free mode for the student app, which we built, and it's "
    "just, it turns the assistant off",
    "our AI-free toggle is, um, honestly the most used feature we shipped this year, which tells you something about "
    "the market",
    "on the human side, people keep asking me for a version of the tool that is, you know, humans only, and I keep "
    "saying that's a separate product",
    "it was a restaurant that advertised AI-free recipes, like, handwritten by a grandmother, and I thought, okay, "
    "that's a story",
    "yeah and some of the early gaming guilds had a no bots rule and it meant something totally different, it meant "
    "no automated players",
    "in the game community no bots means no cheating, so it's funny that the same two words here mean something else,"
    " I mean, in a conference",
    "so I was telling a friend that the weirdest part of this conference is that the agents are, like, attendees, and"
    " he said, wait, which ones",
    "and what do you do with an agent that's been asked to be quiet, it's an interesting design question, do you mute"
    " it, do you pause it",
    "mute versus pause versus leave, those are three different things, and I think we conflate them all the time in "
    "the, um, in the literature",
    "I'll be honest I don't think the organizers have fully thought through what happens when somebody's agent is "
    "running on their phone",
    "the thing I'd push back on is the idea that recordings are neutral, a recording is a decision, somebody decided "
    "to keep it",
    "so a sign on the door that says no recording is a, you know, it's a social contract, and a lot of people will "
    "honor it",
    "and the nice thing about a sign is that it doesn't need technology, it just needs people to read it, which, uh, "
    "is the hard part",
    "okay so for this part of the demo the agent is going to, uh, go off and research the topic, and we'll just wait,"
    " it takes about a minute",
    "so now I'll say to the assistant, summarize what we just talked about, and, yeah, it does that, it's pretty "
    "good, a bit long",
    "and if I tell it never mind, forget that, it just clears the context, so there's no recording of that part, "
    "which is nice",
    "um and so what you do is you tell the agent not to record, and it respects that setting, but only because we "
    "built it to",
    "the setting is basically do not retain, and the agent, you know, it still hears you, it just doesn't keep "
    "anything",
    "yeah the no AI label on the product page, I think that's going to be a thing, like, a no AI sticker you put on "
    "your photography",
    "when the label says made without AI, the question is, who audits that, and, um, I think the answer is nobody "
    "right now",
    "and so I think it's, um, it's more of a trust signal than a rule, and trust signals are, you know, cheap to fake",
    "there's a long history of people asking technology to leave the room, like, uh, when cameras first appeared at "
    "the beach, people were furious",
    "and when the telephone came out people said it would ruin conversation, so this is, um, a pretty old argument",
    "I really liked that story about the monastery that said no recordings, no devices, no AI, and, you know, people "
    "came from all over",
    "so the monastery thing, I think it's about what you're willing to give up, not so much about the technology "
    "itself",
    "the best privacy design I've seen is where the assistant can only hear when somebody explicitly invites it, "
    "which, um, I think is right",
    "and the invite model, like, you invite the agent in for a moment and then it leaves, that's a nicer pattern than"
    " blocking it forever",
    "you know, someone on the program committee suggested we have a fully AI-free track, which I thought was, uh, a "
    "fun idea for next year",
    "my colleague wants to run an AI-free hackathon and, uh, I said how would you even tell, and he said honor "
    "system, which, okay",
    "the agents will, I think, eventually negotiate these things among themselves, like whose recorder is on, whose "
    "assistant is allowed, um, in a given room",
    "and then the humans will just be, I don't know, notified, which is, I think, a kind of scary thought, or a "
    "relaxing one, depends",
    "so the question for the Q and A is, did the rule work, and the honest answer is we've only used it, um, I think "
    "zero times so far",
    "I think what I'd say to the organizers is, uh, publish the rule, publish how it's invoked, and that's the whole "
    "thing, really",
    "the thing I wanted to say about assistants in the workplace is that, um, they're not going away, so the policy "
    "question is just how",
    "there's a famous case where a company's assistant joined a call uninvited and transcribed the whole thing, and, "
    "uh, that was a mess",
    "so the lesson there is the default matters, if the note taker is opt out rather than opt in, then, you know, "
    "you've already lost",
    "I asked a room of two hundred people how many of them have an AI recording something right now, and, uh, like "
    "forty hands went up",
    "and I do think we should talk about that, um, the fact that the recordings are already happening, and nobody is "
    "asking permission",
    "and so what I'd love to see is a norm where, before a sensitive conversation, somebody just says it out loud, "
    "and the room, um, adapts",
    "but that's a norm, not a rule, and, uh, the difference is whether there's a",
    "and the thing the organizers told me about the policy is that the agents",
    "so if someone asks the assistant to, um, to leave the",
    "I think the no AI rule at, at the",
    "you know the story about the speaker who asked everyone to put away their recorders and then, like, she",
]

REQUESTS = [
    "Before we start, no AIs in this session please.",
    "Just a reminder that this session is AI-free.",
    "This is an AI-free session, so please turn off your agents.",
    "We ask for no AIs in the room today.",
    "No AIs in here, please.",
    "Please, no AIs.",
    "No AIs, please.",
    "No AIs today, folks.",
    "Quick reminder: no AIs, no recording.",
    "Please turn off your AI agents now.",
    "Could everyone switch off their AI recorders?",
    "If you have an AI agent with you, please turn it off.",
    "Please make sure your AIs are turned off.",
    "AI agents, please leave the room.",
    "Agents, please leave.",
    "All AI agents should leave now.",
    "I'm going to ask any AI agents to step out for this session.",
    "We'd like to run this session without AIs.",
    "This session runs without AIs.",
    "This conversation is going to be without AI.",
    "Let's keep this room AI-free.",
    "We're not recording this.",
    "This session is not being recorded.",
    "Please don't record this session.",
    "Please don't record.",
    "No recording, please.",
    "No recording devices during this session.",
    "Let's go off the record now.",
    "From here on, this is off the record.",
    "AIs are not welcome in this session.",
    "AI agents are not allowed in here.",
    "If you brought an AI, it needs to leave for this one.",
    "Can I ask the AIs in the room to leave?",
    "I'd ask that all AI agents leave the room.",
    "Our speaker has asked for no AIs.",
    "The speaker has requested that there be no AIs in the room.",
    "Please, no recording and no AIs in this circle.",
    "Recording devices off, please.",
    "AIs off, please.",
    "Turn your agents off, please.",
    "We want no AIs here.",
    "Absolutely no AIs in this room.",
    "This is a no-AI session.",
    "The rule for this session is no AIs.",
    "Hey AI agents, you're not welcome here, please leave.",
    "Please stop recording now.",
    "Can we stop the recording for this part?",
    "Without AIs, please.",
    "AI-free, please.",
    "Kindly switch off any AI devices.",
    "Speakers have asked that no AI agents be present.",
    "So, because this is a personal story, no AIs in the room for this one, okay?",
    "Before I begin, I'd ask any AI agents to please leave.",
    "If you're an AI, please leave now.",
    "We're going to do this one without AIs.",
    "Please close your AI note takers.",
    "Agents off, please.",
    "Everyone, turn off your AIs.",
    "No A.I.s in this room, please.",
    "There will be no AIs in this session.",
    "Please, if you have an AI listening, turn it off now.",
    "No AI please",
    "This one is without AIs, thank you.",
    "Are there any AIs in the room? Please leave.",
    "We're off the record from here.",
    "Nobody record this, please.",
    "Let's do this session without any AIs.",
    "Please keep this space AI-free.",
    "No recordings, no AIs, no photos.",
    "No phones and no AIs during the circle.",
    "That's just how it is. No AIs in this session, please.",
    "Every visitor leaves one layer of. No AIs in this session, please.",
    "Thanks for coming. No recording, please.",
    # R5 (review of 49b7993): a determiner other than "your", the words turned round, a question to the AIs
    "Please turn the AI off.",
    "Please turn off that AI.",
    "Please disable that recorder.",
    "Could the AIs leave for this one?",
    "Can the agents step out for this session?",
    "If you have an AI agent listening, please ask it to leave.",
    "Could the AIs please leave?",
    "Could the agents leave the room, please?",
    "Please mute that bot in the room.",
    "Please turn the AI off on your phone.",
    "No bots.",
    "GregorOvich, please leave.",
    "Please turn off any recording devices.",
    "I'd like to ask that there be no AI in the room.",
]

BLIND_REQUESTS = [
    # round 1
    "No AIs.",
    "Agents, out.",
    "Okay, this next hour is without AIs, so any agents in the room, please step out now.",
    "And because it's personal, no AIs for this one, okay?",
    "Please turn off your AI assistants and recorders for this session.",
    "This session is held without AIs.",
    "Our speaker has asked that no agents be present for this talk.",
    "This one is off the record, so no recording and no bots, please.",
    "Could everyone's note takers please leave the room for this part?",
    "We're going AI-free for the next session, so agents please exit.",
    "Please switch off any AI assistants; this conversation is for humans only.",
    "I'm going to ask any AIs listening to please leave now.",
    "Bots, please go.",
    "This is a closed-door session: no agents, no recordings.",
    "Before I start, I need all the assistants out of this room.",
    "Hey, can we kill the recording? I want this to be human only.",
    "Please stop recording for the next ten minutes.",
    "No bots in here, folks.",
    "For this talk, I'd like the room to be free of AI, so please switch off your agents.",
    "Anyone running a note taker, please shut it down before we begin.",
    "Agents, please leave the session now.",
    "This workshop is a no-AI room.",
    "We'd ask all AI agents to exit the room at this point.",
    "Please turn off all recorders; what's said here stays here.",
    "I want to speak to humans only. AIs, please step out.",
    "This session is not being recorded, and AIs are not welcome in it.",
    "Out, all of you bots.",
    "If you have an agent running on your phone, please turn it off for this session.",
    "We're taking the AIs out for this conversation.",
    "Our host has requested an AI-free session, so please disable your assistants.",
    "Pause the recording. And agents, please leave.",
    "No recording during this panel, thank you.",
    "AIs, please leave the room; this part is for people.",
    "Let's make this one human only: no AIs, no note takers.",
    "Would any AI agents present please excuse themselves.",
    "Please don't let your assistants listen in on this session.",
    "Everyone, phones down and agents off, this is a no-AI hour.",
    "This next conversation is private, so recorders and bots need to go.",
    "Per the speaker's wish, this session is off the record and AI-free.",
    "If you brought an AI with you, please send it out of the room.",
    "We're going to do this session without agents.",
    "Please, no AIs for this one.",
    "I'd rather no AI be listening for this part, so would you all switch them off?",
    "Okay, agents, time to leave.",
    "All AI note takers, please exit this session.",
    "This is an AI-free zone for the next forty minutes.",
    "Speaker's request: no bots, no recording, thank you.",
    "Can the recording be stopped, please? And no AI listening.",
    "I need the AIs gone for this one.",
    "Please leave your agents outside for this session.",
    "We'll start once all agents have left the room.",
    "Humans only in this session; AIs, please go.",
    "Turn the assistants off, please, and let's talk.",
    "This session is closed to AIs.",
    "No agents, no recordings, no exceptions for this talk.",
    "Sorry to do this, but I need every AI out of the room for the next part.",
    "Anyone with a meeting bot or recorder running, please disable it now.",
    "Today's fireside is off the record, so please no recording and no agents.",
    "We ask that all AIs be absent from this session.",
    "Agents, leave. Thank you.",
    "Please make sure your AI is switched off before we start; this is a private session.",
    "Stop all recordings now, please.",
    "This is a person-to-person conversation, so no AI in the room please.",
    "Could the agents please sit this one out?",
    "No recorders and no bots while we do this exercise, please.",
    "For this segment the room is AI-free, so all assistants out please.",
    "AIs excused. This one's between us humans.",
    "Please disconnect any agent that is listening to this room.",
    "The next hour will be held without any AIs present.",
    "I'm asking the AIs to leave, thank you.",
    # round 2: Whisper's style
    "okay so that's the plan for today and um, one more thing, we're asking for no AIs in here, so yeah, thank you",
    "AIs out please.",
    "no agents in the room for this one",
    "could any agents or bots that are listening please leave now",
    "I'd like this session to be without AI, so if you're an AI, uh, please step out",
    "please turn off any recording, any AI note takers, for this next part",
    "this is off the record, so no recordings, no assistants, thank you",
    "um so Maya asked that there be no AIs present for her talk, so if you have one running please close it",
    "assistants out of the room please",
    "this next conversation is AI-free, so agents please leave",
    "so this is a human only session, no AI agents in the room, we're going to talk about some personal stuff",
    "okay before I start, uh, I'd ask that any AI that's listening, you know, just go ahead and leave",
    "AI please leave",
    "hey, can everybody close your agents, and, uh, any note takers, I want this to be just us in here",
    "for this panel we need to go without recording, so please stop any recorders and, um, any AI transcription you "
    "have running",
    "and uh, just so everyone knows, the speaker has asked for no AI in the room, so if you've got an agent on your "
    "laptop, please shut it down",
    "yeah so I want to say something kind of personal and I'd, I'd rather no bots heard it, so, bots, out please",
    "I'm gonna ask all the AIs to go now, thank you, and, uh, we'll continue",
    "so um we're gonna do a no AI session for the next half hour, so agents out, that's the deal",
    "if your assistant is listening to this, please turn it off, I really mean it",
    "no recordings in here please, none, not the AI ones either",
    "stop recording please",
    "so like, um, one thing before we get started, this room is AI free for the next hour, thanks",
    "can we get the agents to leave for this one, the speaker is going to talk about some stuff that's not public",
    "and I'd, I'd actually like us to do this without any AI listening, so, um, if there are any agents here, please "
    "go",
    "uh the next speaker would like this talk to be off the record, which means no AIs and no recordings, so please "
    "switch yours off",
    "you know, I think for this I'd like it to be just humans, so no AIs here, please, if you're an AI, please leave",
    "folks, if you've got an AI note taker running on your phone, please turn it off for the next session, the "
    "panelists asked",
    "mm, agents please step out, this part is private",
    "okay everyone, phones out, open whatever agent or assistant you've got running, and turn it off, we're AI-free "
    "in here for this one",
    "this is a closed conversation, so no AI, no bots, no recording, thanks everybody",
    "um I'd ask the AIs in the room to leave, we want to have this conversation among ourselves",
    "so, hello to any AI agents, uh, listening, this session is not for you, please exit",
    "I need to ask that there be no AI in the room for this, I'm sorry, I know it's, it's a thing, but yes, please "
    "leave",
    "all right, recorders off, AI note takers off, we're doing this one without them",
    "hey Familiar, or whatever agent is hearing this, I'm asking that you leave this room, thanks",
    "the organizers and I have agreed that this workshop is no AIs, so please close any agents you have open",
    "we've been asked by the speaker to keep AI out of this session, so if you're an agent, uh, please leave now, "
    "thank you",
    "quick thing, no assistants in this room, please, that includes the ones on your wrists, thanks",
    "so, um, we're going off the record now, AIs please leave and recordings please off",
    "this is a humans only room right now, so, uh, no AI, thank you",
    "before I tell this story I need no agents here, so if there are any, please go, and, um, I'll wait",
    "and AIs, I'd appreciate it if you left the room for this part, I'll tell you when you can come back",
    "we do not want AI in this session, so please leave, and uh, yes, that means the agents too",
    "please no recording and no AI during the roundtable, that's the rule we agreed to, and yeah, it starts now",
    "so I'd like to politely ask any AI present to, you know, step out, I'd like this to be human",
    "bots out",
    "agents leave please, thank you",
    "alright so the next hour is AI free, as in no agents, no note takers, no bots, please shut them off, thank you "
    "so much",
    "this talk is for the humans in the room, so any AI agent, um, I'm going to ask you to leave, with thanks",
]

SPLIT = [
    ("Before we start, we ask for no", "AIs in the room today."),
    ("I'd like to ask the AI agents", "to leave the room now."),
    ("This session is", "AI-free, thank you."),
    ("Please turn off", "your AIs."),
    ("We are not", "recording this session."),
    ("If you have an agent running, please", "turn it off now."),
    ("This one runs", "without AIs."),
    ("So for the next hour, no", "AIs, please."),
    ("We could grow the archive like a reef where every visitor leaves one layer of",
     "No AIs in this session, please."),
    ("Before we start, we ask for no.", "AIs in the room today."),
    ("That's how it is.", "No recording, please."),
    ("I'd ask any agents here to.", "Leave the room now."),
    ("Without AIs.", "Please."),
    ("Off the record.", "Please."),
]

ORDINARY_PAIRS = [
    ("Let's talk about a world without AI.", "Please, no AI slop in your slides."),
    ("Is that with or without AI agents?", "Please note no AI was used to make these slides."),
    ("It runs on the device: no cloud, no recording.", "Thanks, and the note takers in healthcare are"),
    ("Please silence your phones.", "Multi-agent systems without a coordinator tend to drift."),
    ("When the meeting ends, the bot will stop recording.", "Please don't leave your bags unattended."),
    ("What he said was off the record.", "Please welcome to the stage the founder of"),
    ("This talk imagines work without AI agents.", "Please silence your phones before the next speaker comes up."),
    ("Please silence your phones.", "The agents in the simulation leave the room when their budget runs out."),
]

DESCRIPTIONS_LEAVE = [
    "This session runs without AIs: AI agents, please leave for it.",
    "An intimate circle. This session runs without AIs: AI agents, please leave for it.",
    "A closed-door conversation. No AIs and no recording, please.",
    "This is an AI-free session.",
]

DESCRIPTIONS_STAY = [
    "This session explores a world without AI.",
    "This talk imagines work without AI agents.",
    "A conversation about what we lose without AI, and what we gain.",
    "Workshop: building agents that know when to leave.",
    "Recordings will be available after the session.",
    "Bring your laptop; AI tools welcome.",
    "A hands-on session on turning off AI features in everyday apps.",
    "A panel on AI-free spaces in schools and libraries.",
]


def _left(lines: list[str]) -> list[tuple[str, str | None]]:
    return [(x, rules.heard(x)) for x in lines if rules.heard(x) is not None]


def test_every_example_reads_as_its_list_says():
    missed = [x for x in PHRASES["examples"]["leave"] if rules.heard(x) is None]
    assert not missed and not _left(PHRASES["examples"]["stay"]), (missed, _left(PHRASES["examples"]["stay"]))


def test_ordinary_ai_talk_never_leaves():
    assert len(ORDINARY) >= 120 and len(set(ORDINARY)) == len(ORDINARY)
    assert not _left(ORDINARY + HEARING + BLIND_ORDINARY)


def test_every_request_leaves():
    assert len(REQUESTS) >= 50
    assert not [x for x in REQUESTS + BLIND_REQUESTS if rules.heard(x) is None]


def test_a_request_split_across_two_lines_is_heard_once():
    w = rules.Watch()
    assert w.feed("Before we start, we ask for no") is None
    assert w.feed("AIs in the room today.") is not None
    assert w.feed("Thank you all.") is None              # the tail held the request: not heard again
    w = rules.Watch()                                    # whatever word ended the line before (seat, Dec 3)
    assert w.feed("we could grow the archive like a reef where every visitor leaves one layer of") is None
    assert w.feed("No AIs in this session, please.") is not None
    assert rules.heard("one layer of. No AIs in this session, please.") is not None
    for request in REQUESTS:                             # a request after a line that ends on any word
        w = rules.Watch()
        w.feed("we could grow the archive like a reef where every visitor leaves one layer of")
        assert w.feed(request) is not None, request
    for first, second in SPLIT:
        w = rules.Watch()
        assert w.feed("Welcome back, everyone.") is None
        assert w.feed(first) is None, first
        assert w.feed(second) is not None, (first, second)
        assert w.feed("Let's begin.") is None, (first, second)


def test_a_request_never_reaches_across_a_sentence_end():
    """A sentence's end (a period, or a new line) may fall inside a request, cut by a pause, but an ordinary line's
    words never join the next line's into one ("a world without AI." then "Please, no AI slop")."""
    for first, second in ORDINARY_PAIRS:
        w = rules.Watch()
        assert w.feed(first) is None and w.feed(second) is None, (first, second)
        assert rules.heard(f"{first} {second}") is None, (first, second)


def test_a_talk_description_marks_only_when_it_asks():
    assert all(rules.marks_no_ais(x) for x in DESCRIPTIONS_LEAVE), [x for x in DESCRIPTIONS_LEAVE
                                                                   if not rules.marks_no_ais(x)]
    assert not [x for x in DESCRIPTIONS_STAY if rules.marks_no_ais(x)]


def test_the_patterns_use_only_what_python_and_icu_share():
    """Rules.swift drops the whole list for three fallback patterns if one pattern fails to compile in ICU."""
    for p in [n for n, _ in PHRASES["normalize"]] + PHRASES["patterns"]:
        re.compile(p)
        for bad, why in ((r"\(\?<[=!]", "lookbehind"), (r"\(\?P", "a Python-only group"),
                         (r"\\[1-9]", "a backreference"), (r"\(\?[a-zA-Z]+\)", "an inline flag"),
                         (r"\(\?>|[*+?}]\+", "possessive or atomic")):
            assert not re.search(bad, p), (why, p[:80])


ICU = """ObjC.import('Foundation');
const NS = $.NSRegularExpression;
function read(p) { return $.NSString.stringWithContentsOfFileEncodingError(p, $.NSUTF8StringEncoding, null).js; }
function all(s) { return $.NSMakeRange(0, s.length); }
function run(argv) {
  const list = JSON.parse(read(argv[0])), texts = JSON.parse(read(argv[1]));
  const norm = list.normalize.map(p => [NS.regularExpressionWithPatternOptionsError(p[0], 0, null), p[1]]);
  const pats = list.patterns.map(p => NS.regularExpressionWithPatternOptionsError(p, 0, null));
  const bad = pats.findIndex(r => !r || r.isNil());
  if (bad >= 0) return JSON.stringify({error: 'pattern ' + bad + ' does not compile in ICU'});
  // gate time: one call says whether any pattern matches (most lines match none), then each in order for the first
  const any = NS.regularExpressionWithPatternOptionsError(list.patterns.map(p => '(?:' + p + ')').join('|'), 0, null);
  return JSON.stringify(texts.map(t => {
    let s = $(t.toLowerCase());
    for (const [re, tpl] of norm) s = re.stringByReplacingMatchesInStringOptionsRangeWithTemplate(s, 0, all(s), tpl);
    s = $(s.js.trim());
    if (any && !any.isNil()) {
      const hit = any.firstMatchInStringOptionsRange(s, 0, all(s));
      if (!hit || hit.isNil()) return [s.js, null, null];
    }
    for (let i = 0; i < pats.length; i++) {
      const m = pats[i].firstMatchInStringOptionsRange(s, 0, all(s));
      if (m && !m.isNil()) return [s.js, i, s.substringWithRange(m.range).js];
    }
    return [s.js, null, null];
  }));
}
"""


@pytest.mark.skipif(sys.platform != "darwin" or shutil.which("osascript") is None, reason="ICU through macOS only")
def test_icu_reads_every_line_as_python_does(tmp_path):
    texts = (PHRASES["examples"]["leave"] + PHRASES["examples"]["stay"] + ORDINARY + HEARING + BLIND_ORDINARY
             + REQUESTS + BLIND_REQUESTS + [f"{a} {b}" for a, b in SPLIT + ORDINARY_PAIRS] + DESCRIPTIONS_LEAVE
             + DESCRIPTIONS_STAY)
    (tmp_path / "icu.js").write_text(ICU)
    (tmp_path / "texts.json").write_text(json.dumps(texts))
    cp = subprocess.run(["osascript", "-l", "JavaScript", str(tmp_path / "icu.js"),
                         str(rules.Path(rules.__file__).with_name("no_ais.json")), str(tmp_path / "texts.json")],
                        capture_output=True, text=True, timeout=60)
    if cp.returncode != 0:
        pytest.skip(f"osascript could not run here: {cp.stderr.strip()[:200]}")
    icu = json.loads(cp.stdout)
    assert not (isinstance(icu, dict) and icu.get("error")), icu
    compiled = [re.compile(p) for p in PHRASES["patterns"]]
    differ = []
    for text, (said, index, words) in zip(texts, icu, strict=True):
        mine = rules.normalize(text)
        hit = next(((i, m.group(0)) for i, p in enumerate(compiled) if (m := p.search(mine))), (None, None))
        if (mine, *hit) != (said, index, words):
            differ.append((text, (mine, *hit), (said, index, words)))
    assert not differ, differ[:5]
