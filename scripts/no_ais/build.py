"""Builds the no_ais.json patterns from named parts and prints them as JSON (scripts/no_ais/write.py puts them in
place). The JSON is the source of truth; this is how it was made."""
# ruff: noqa: E501, F541
import json

# --- words ----------------------------------------------------------------------------------------------------------
AI_KIND = ("agents?|assistants?|bots?|devices?|recorders?|notetakers?|note takers?|companions?|wearables?|pendants?"
           "|pins?|glasses|transcribers?|listeners?|tools")
# strong: an AI or a recorder that can be in a room, never a topic
STRONG = (f"ais|ai (?:{AI_KIND})|artificial intelligences|recording devices?|recorders?|recordings|note ?takers?"
          f"|(?:meeting|recording|notetaking|note taking) bots?")
# weak: also a topic ("AI", "agents", "recording"): needs a strong frame around it
WEAK = "ai|artificial intelligence|agents?|assistants?|bots?|chatbots?|recording|gregorovich|gregor ovich|phosphor"
AIN = f"(?:{STRONG}|{WEAK})"
AIS = f"(?:{STRONG})"
DEV = "(?:phones?|laptops?|cameras?|devices?|screens?|photos?|photography|pictures|videos?|filming|streaming)"
PLACE = ("(?:session|talk|room|conversation|discussion|workshop|circle|space|panel|hall|gathering|hour|part|one"
         "|event|stage|tent|keynote|q ?a|salon|dinner|meal|meeting|call)")
PLACE_F = ("(?:session|talk|room|conversation|discussion|workshop|circle|space|panel|hall|gathering|salon|meetup"
           "|meeting|event|track|tent|venue|evening|morning|afternoon|hour|part)")
DEIX = "(?:this|the|our|today s|tonight s)"
ADJ = "(?:next|whole|first|second|last|final|following|special|short|small|little|quiet|intimate|private|closed)"
AT = f"(?: {ADJ})? {PLACE}"
# this room, not a room told about: "the" only for the room itself
HERE_AT = f"(?:this|our|today s|tonight s){AT}|the(?: {ADJ})? (?:room|hall|session|circle|space|tent|stage|q ?a)"
# the clause ends here: what may follow a request's last word (else it is the subject of a statement)
END = ("(?= (?:please|folks|everyone|everybody|okay|ok|thanks|thank you|today|tonight|right now|now|for (?:this|the"
       "|now|today|a)|during|from (?:here|now|this)|until|we|i|you|so|and|no|but|because|as|that s|it s|again|either"
       "|at (?:this|the|once)|here|y all|friends|alright|all right|then|too|as well|anymore|whatsoever|at all|present"
       "|in (?:here|this|the|our)|this|it|let s|let us|what s|what|for (?:her|his|their|my|our)|while (?:we|i))\\b|$)")
# a statement, not a request: the word before "no X"
NOT_BEFORE = ("is|are|was|were|s|been|has|have|had|having|with|imagine|imagined|imagining|picture|suppose|assume|if"
              "|when|whether|because|since|where|re|ve|got|get|gets|getting|found|find|see|saw|seen|use|used|uses"
              "|using|need|needed|needs|make|made|makes|build|built|builds|write|wrote|written|do|did|does|done|say"
              "|said|says|almost|virtually|basically|literally|practically|nearly|zero|or|there|than|of")
NOT_BEFORE_BARE = NOT_BEFORE + "|for|from|to|at|on|in|about|by|that|which|mostly|largely|maybe|probably|few|less|more"
ANCHOR = f"(?:^|\\b(?!(?:{NOT_BEFORE}) )[a-z0-9]+ )"
# the bare exclamation: also not the end of a "no cloud, no X" list
ANCHOR_BARE = f"(?:^|(?:^|\\b(?!no )[a-z0-9]+ )(?!(?:{NOT_BEFORE_BARE}) )[a-z0-9]+ )"
LIST = "(?: (?:and |or |nor )?(?:no )?(?:ais|ai agents|agents|bots|recordings?|recorders|recording devices|phones|laptops|cameras|devices|screens|photos))*"
MANY = "(?: (?:at all|whatsoever|of any kind|in any form))?"
# where: presence in this room
HERE = (f"(?:(?:in|for|during|at|on) (?:{HERE_AT})|in here|for the (?:rest|next|duration)|from (?:here|now|this point)"
        f"|beyond this point|past this point|(?:be |are )?present|in attendance)")
SOON = "(?:here|today|tonight|right now|now|for now|again|thank you|thanks)"
PRES_PLACE = ("(?:(?:the|this) (?:room|hall|session|space|circle|tent|stage|area|venue|building)|this (?:talk"
              "|conversation|one))")
PRES = (f" (?:now|immediately|at once|right now|please|thank you|thanks|as well|too|for (?:it|this|the rest|now|today"
        f"|the next|the duration|a (?:bit|while|moment|few))|during (?:this|the)|before we)\\b| {PRES_PLACE}{END}")
PRES_END = f"(?={PRES}|$)"
# after "please" or a first-person ask: the clause may simply end
PRES_ASK = f"(?={PRES}| (?:this|that|it|we|i|so|because|since|as|okay|ok|you|with)\\b|$)"
PRES_NOEND = f"(?={PRES})"
LEAVE = ("(?:leave|step out|step outside|exit|depart|head out|go out|go outside|go away|wait outside|stay out|keep out"
         "|sit (?:this(?: one| part| session)?|it) out|excuse (?:yourselves|yourself|themselves|itself)|log off|sign off|disconnect)")
OFF = ("(?:be (?:turned|switched|shut|powered) (?:off|down)|be paused|be muted|be disabled|turn off|switch off|shut off"
       "|shut down|power off|power down|(?:turn|switch) (?:yourselves|yourself|themselves|itself) off|stop recording"
       "|pause|mute)")
YOURS = "(?:your|all your|all of your|any of your|their|all their|everyone s)"
ALL = "(?:all|any|all the|all of the|any and all|every|each|those|these|our)"
MARK = ("(?:please|kindly|(?:could|can|would|will) (?:you|everyone|everybody)(?: all)?|everyone|everybody|folks|go ahead and"
        "|take a moment to|make sure to|remember to|time to|let s|ask you to|like you to|need you to)")
RECN = "(?:recording devices?|recorders?|recordings?|ai recorders?|ai notetakers?|ai note takers?)"
NEG = ("(?:are not|is not|re not|s not|aren t|isn t|are never|is never|are no longer|is no longer|won t be|will not be"
       "|will never be|not|never)")
THIS = (f"this(?: (?:{PLACE}|part|bit|section|portion|next (?:part|bit|section|portion)))?"
        "(?= (?:please|now|today|thank|thanks|okay|ok|either|as|because|or|and|so|but|i|we|it|for|if|ever)\\b|$)")
REC_AFTER = (f" {THIS}| (?:here|today|tonight|now|either|please)\\b| (?:the|this|our) (?:session|talk|conversation"
             f"|rest|discussion|q ?a|q and a|next)\\b| what (?:follows|i|we|comes)\\b| anything (?:here|today|said|in)\\b")
WITHOUT = "without (?:any |the |your |our )?"
# who asks: the speaker or host, never a question about asking ("should we ask")
ASKER = ("(?:^|\\b(?!(?:should|do|does|did|why|whether|if|when|might|shouldn t|don t|didn t|never|not) )[a-z0-9]+ )"
         "(?:i|we|i m|we re|i am|we are|i ll|we ll|i will|we will|i d|we d|i would|we would|let me|can i|could i|may i"
         "|can we|could we|let s"
         "|i must|we must|i have to|we have to|i need to|we need to|i m going to|we re going to|i want to|we want to"
         "|i d like to|we d like to|i would like to|we would like to|please|kindly|organisers|organizers|speaker|speakers"
         "|host|hosts|they)(?: (?:also|now|just|kindly|politely|gently|please|must))*")

P = []
add = P.append

# 1 please + no / without: "please, no AIs", "please no recording devices"
QUOTE = "said|says|say|saying|told|tells|wrote|writes|sign|signs|read|reads|like|goes|went|asked|asks"
add(f"(?:^|\\b(?!(?:{QUOTE}) )[a-z0-9]+ )please(?: (?:just|absolutely|again|everyone|folks|all|remember|strictly"
    f"|friends))? (?:no|without) (?:any )?"
    f"{AIN}{LIST}{MANY}(?: (?:{HERE}|{SOON}))?{END}")
# 4 a request for none: "we ask for no AIs", "we want no AI.", "the speaker has asked for no AIs"
add(f"\\b(?:we|i|speaker|speakers|organizers|organisers|host|hosts|they)(?: (?:also|now|just|kindly|politely|really"
    f"|would|d|do|must|re|are|will|ll|all|strongly|respectfully|humbly))* (?:ask|asking"
    f"|request|requesting|want|like|prefer|love|insist on|call for|calling for|need|require|hope for"
    f"|(?:has|have|ve) (?:asked|requested))"
    f"(?: (?:for|that there (?:be|is|are)|that we have|to have|to keep|you for|everyone for))?(?: absolutely| strictly)?"
    f" no {AIN}{LIST}{MANY}(?: (?:{HERE}|{SOON}))?{END}")
# 2 no X in this room / for this session / please: "no AIs in this session please" (not "there's no AI in this talk")
add(f"{ANCHOR}no {AIN}{LIST}{MANY}(?: allowed| permitted| welcome)? (?:please\\b|thank you\\b|thanks\\b|{HERE}{END})")
add(f"{ANCHOR}no {AIN}{LIST} (?:be |is |are |should be )?(?:listening|recording|running|switched on|turned on)"
    f"(?= (?:please|for|during|in|here|today|now|so|and|thank|thanks)\\b|$)")
# 3 the bare exclamation: "No AIs." "No recording." "No bots." "no A.I.s today" (strong nouns, recording and bots only;
# "No bots, no problem." stays)
add(f"{ANCHOR_BARE}no (?:(?:{DEV}|ai|agents|bots|assistants) (?:and |or )?no )*(?:{STRONG}|recording|bots){LIST}(?: allowed| permitted)?"
    f"(?: {SOON})?(?= (?:please|folks|everyone|everybody|okay|ok|thanks|thank you|friends|y all|alright|all right"
    f"|either|again|we|i|so|because|this|that s|it s|no(?! (?:problem|problems|worries|issue|issues|big deal)\\b)"
    f"|while we|while i)\\b|$)")
add(f"\\b(?:we|i)(?: really| just| truly)? (?:do not|don t|would not|wouldn t|d rather not|would rather not)"
    f" (?:want|like|have|need|allow|permit|accept|welcome)(?: (?:any|the|your))? {AIN}{LIST}"
    f" (?:{HERE}|{SOON}|please)\\b")
# 5 the rule is no AIs; a no-AI session
add(f"\\b(?:the|our|one|a|house|ground|only|simple) (?:rule|rules|request|ask|agreement)(?: (?:for {DEIX}{AT}"
    f"|for (?:today|tonight)|here|today|tonight|in {DEIX}{AT}))? (?:is|s|are|re)(?: (?:simple|just|this))? no {AIN}{END}")
add(f"\\b(?:a|an|this|our|the) no (?:ais?|agents?|bots?|recording|recordings|devices) {PLACE_F}\\b")
# 6 a talk with no agents in the room (a description)
add(f"\\b(?:this|a|an|our|today s)(?: {ADJ})? (?:session|talk|circle|workshop|space|salon|gathering|panel|hour|part"
    f"|segment|one|conversation) with no {AIN}{LIST} (?:in (?:here|{DEIX}{AT})|present){END}")
# 7 without, asked: "without AIs, please"; "do this without AIs present"
add(f"\\b{WITHOUT}{AIN}{LIST}{MANY}(?= (?:please|thank you|thanks)\\b)")
add(f"\\b(?:this|it|one|{PLACE}|today|tonight|here|now|proceed|continue|go|meet|gather|run|runs|ahead|on)"
    f" {WITHOUT}{AIN}{LIST}{MANY} (?:present|in attendance|in (?:here|{DEIX}{AT})|from (?:here|now|this point)"
    f"|for the rest|for {DEIX}{AT}){END}")
# 8 this session is / runs without AIs; this is a session without AI; welcome to a session without AIs
add(f"\\b{DEIX}{AT}(?: (?:will|ll|is going to|s going to|should|must|has to|needs to|is meant to|is designed to"
    f"|is supposed to|was designed to|will now|is now|will also|is also|shall|to))? (?:be|is|s|runs|run|happens|happen"
    f"|takes place|take place|goes|go|goes ahead|go ahead|continues|continue|stays|stay|remains|remain|proceeds|proceed"
    f"|starts|start|begins|begin|be held|is held|be run|is run|be conducted|is conducted|be done|is done|be hosted"
    f"|is hosted|unfolds|unfold)(?: (?:entirely|completely|fully|totally|strictly|deliberately|intentionally|happily"
    f"|proudly|now|today|also|very much|held|run|conducted|done))? {WITHOUT}{AIN}{LIST}{MANY}{END}")
add(f"\\b(?:(?:this|it|we) (?:is|s|will be|ll be|to be|would be|should be|can be|must be|re|are)|welcome to)"
    f" (?:a|an|our|this){AT} {WITHOUT}{AIN}{LIST}{MANY}{END}")
# 9 we will do this one without AIs; we'd like to run this session without AIs
LETS = ("(?:let s|let us|we ll|we will|we re going to|we are going to|i d like to|we d like to|we would like to"
        "|i want to|we want to|we d love to|i m going to|please|we ask to|we d ask to|we d ask you to|we ask you to"
        "|we re|we are)(?: (?:just|now|all|please|really|instead))?")
DEIX2 = "(?:this|our|today s|tonight s)"
THE_PLACE = "(?:session|talk|circle|workshop|panel|room|salon|gathering|hour)"
OBJ = (f"(?:{DEIX2}{AT}|the(?: {ADJ})? {THE_PLACE}|this one|the rest(?: of (?:{DEIX2}|the) {PLACE})?)"
       f"(?: (?:together|today|tonight|here|now))?")
add(f"\\b{LETS} (?:do|run|have|hold|keep|spend|continue|start|begin|share|host|doing|running|having|holding|keeping"
    f"|spending|continuing|starting|sharing|hosting) {OBJ} {WITHOUT}{AIN}{LIST}{MANY}{END}")
add(f"\\b{LETS} (?:go|meet|gather|sit|stay|proceed|continue|carry on|keep going|talk|speak|going|meeting|gathering"
    f"|sitting|staying|proceeding|continuing|talking|speaking)(?: (?:together|today|tonight|here|now|for now"
    f"|for {DEIX2}{AT}|for the rest of (?:{DEIX2}|the) {PLACE}))? {WITHOUT}{AIN}{LIST}{MANY}{END}")
add(f"\\b(?:run|do|have|hold|keep|conduct|spend|host|enjoy|continue|start|begin|finish|share) {OBJ}"
    f" {WITHOUT}{AIN}{LIST}{MANY}{END}")
# 10 AI-free: "an AI-free space", "this session is AI-free", "keep this room AI-free"
add(f"\\bai free (?:{PLACE_F}{END}|please\\b)")
add(f"\\b(?:this(?:{AT})?|we|here|everything|things|the (?:room|session|space|circle|talk))"
    f" (?:is|s|will be|ll be|re|are|stays|remains|should be|must be|is going to be|re going to be|are going to be"
    f"|will stay|will remain|to be|be|stay|remain)(?: (?:completely|entirely|fully|totally|strictly|now|also|officially"
    f"|an|a))*"
    f" ai free(?: zone)?(?= (?:please|for|from|now|today|tonight|here|in here|in this|thank|thanks|okay|ok|so)\\b|$)")
add(f"\\b(?:keep|keeping|let s keep|please keep|we ll keep|we will keep|let s (?:stay|be|go|remain)"
    f"|we ll (?:stay|be|go|remain)|we will (?:stay|be|go|remain)"
    f"|we re (?:staying|going|going to stay|going to be)|we are (?:staying|going|going to stay|going to be))"
    f"(?: (?:it|this|things|everything|the room|the session|{DEIX}{AT}))? ai free{END}")
# 11 AIs, please leave; AI agents should leave now; I'd ask the AIs to leave
add(f"\\b{AIN}(?: [a-z]+){{0,8}}? (?:please|kindly|now please|please now)(?: (?:all|now|quietly|kindly))?"
    f" (?:{LEAVE}|{OFF}|go){PRES_ASK}")
# any AI agent listening, I'm going to ask you to leave; AIs, I'd appreciate it if you left the room
add(f"\\b{AIN}(?: [a-z]+){{0,8}}? (?:(?:i m|we re|i am|we are|i d|we d|i would|we would|i ll|we ll|i must|we must"
    f"|i have to|we have to|i need to|we need to|i m going to|we re going to)(?: (?:just|now|kindly|politely))? (?:ask"
    f"|asking|request|requesting|like|want|need)(?: (?:that|for))? you|(?:appreciate it|grateful) if you|if you (?:could"
    f"|would)|(?:would|could|can|will) you|i (?:need|want) you to|i d like you to)(?: (?:please|kindly|to|all))*"
    f" (?:{LEAVE}|left|stepped out|exited|went|go){PRES_ASK}")
VOC = ("(?:^|\\b(?:okay|ok|alright|right|so|now|and|hey|please|sorry|guys|everyone|friends|then|you|thanks|thank you"
       "|well|yes|xx) )")
add(f"{VOC}(?:all |any |the |dear |all the |all you |all of you )?{AIN}(?: please| now| all)? (?:out|go|leave|off|away"
    f"|excused|be gone|begone|scram|shoo|exit|step out|(?:it s )?time to (?:go|leave))(?: of (?:here|{HERE_AT}))?"
    f"(?= (?:now|please|thank you|thanks"
    f"|immediately|for|this|we|i|it s|that s|so|okay|ok)\\b|$)")
add(f"\\bout (?:all of you|all you|you) {AIN}\\b")
NOT_THAT = ("that|whether|if|why|how|when|where|whenever|unless|rule|idea|notion|says|said|argue|argues|argued|claim"
            "|claims|claimed")
add(f"(?:^|(?:^|\\b(?!(?:{NOT_THAT}) )[a-z0-9]+ )(?!(?:{NOT_THAT}) )[a-z0-9]+ ){AIN}(?: [a-z]+){{0,3}}? (?:should|must|need to|needs to|has to|have to|will have to|ll have to|ll need to"
    f"|will need to|are asked to|is asked to|re asked to|are requested to|is requested to|are invited to|re invited to"
    f"|are kindly asked to|may now|will now|ll now|ought to|are going to have to|re going to have to)"
    f"(?: (?:please|kindly|now|all|politely|quietly|briefly))? (?:(?:{LEAVE}|go){PRES_END}|{OFF}{PRES_NOEND})")
add(f"{ASKER} (?:ask|asking|request|requesting|invite|inviting|urge|tell|remind|instruct|want|like|get"
    f"|(?:has|have|ve) (?:asked|requested))"
    f"(?: (?:you|everyone|that))?(?: (?:the|all|any|your|all the|all of the|any of the|those|these|our|all your"
    f"|any of your|all of your|their|all our))?(?: [a-z]+){{0,2}}? {AIN}(?: [a-z]+){{0,8}}? (?:to )?(?:please )?"
    f"(?:kindly )?(?:just )?(?:go ahead and )?(?:(?:{LEAVE}|go){PRES_ASK}|{OFF}{PRES_NOEND})")
add(f"\\b{AIN} (?:leave|exit|step out|go away|get out|off|away)(?= (?:now|immediately|please|thank you|thanks)\\b)")
# a question to the AIs about this room: "Could the AIs leave for this one?" "Can the agents step out for this
# session?" A determiner and a presence word: never "can agents leave", "Could the AI leave the loop?"
QDET = "(?:the|all the|all of the|any|any of the|all|those|these|your|all your|any of your|our)"
add(f"\\b(?:could|can|would|will|may) {QDET}(?: [a-z]+){{0,2}}? {AIN}(?: (?:here|in here|present|listening))?"
    f" (?:{LEAVE}|go)(?: (?:the|this) (?:room|hall|space|tent|circle)(?= please| now|$)| this (?:session|talk"
    f"|conversation|one)(?= please| now|$)|(?= {HERE}\\b| for (?:now|a (?:bit|moment|minute|few))\\b| (?:now )?please\\b))")
# I need all the AIs out of this room; we're taking the AIs out for this one; we ask that all AIs be absent
add(f"\\b(?:i|we)(?: [a-z]+)? (?:need|want|d like|would like|d ask|ask for|d prefer|would prefer)(?: (?:all|every|any|the"
    f"|all the|all of the|your|any of the))? {AIN} (?:out|gone|away|off|outside|to (?:be )?(?:gone|out|away|off))"
    f"(?: of (?:here|{HERE_AT}))?{PRES_END}")
add(f"\\b(?:taking|take|send|sending|put|putting|move|moving|get|getting) (?:the|all|any|all the|your|our) {AIN}"
    f" (?:out|outside|away)(?: of (?:here|{HERE_AT}))?{PRES_NOEND}")
add(f"\\b(?:ask|asking|request|requesting|insist|insisting|require|requiring) that (?:all |any |the |your )?{AIN}"
    f" (?:be |are |stay |remain )?(?:absent|away|outside|out|elsewhere|off|switched off|turned off|silent|paused|gone"
    f"|excluded|removed)\\b")
add(f"\\b(?:start|begin|continue|go on|proceed) (?:once|when|as soon as|after) (?:all |the |any |your )?{AIN}"
    f" (?:have|has|are|is) (?:left|gone|out|off)\\b")
add(f"\\b(?:{DEIX}{AT}|this|it)(?: is| s| will be| ll be| remains)? (?:closed|off limits|shut) to (?:all |any )?{AIN}\\b")
add(f"\\b{RECN} (?:off|away|out)(?= (?:please|now|for|during|thank|thanks|we|i|this|so|ai|agents|no)\\b|$)")
# 12 please turn off your AIs; switch off all recording devices; turn your agents off
add(f"\\b{MARK} (?:[a-z]+ )?(?:turn|switch|shut|power) (?:off|down) (?:{YOURS}|{ALL})(?: [a-z]+){{0,2}}? {AIN}{END}")
add(f"\\b(?:turn|switch|shut|power) (?:off|down) {YOURS}(?: [a-z]+){{0,2}}? {AIN}(?= {HERE}| {SOON}| please|$)")
add(f"\\b(?:turn|switch|shut|power) (?:off|down) (?:{ALL}|the) (?:[a-z]+ ){{0,2}}?{RECN}{END}")
add(f"\\b(?:turn|switch|shut|power) {YOURS} (?:[a-z]+ ){{0,2}}?{AIN} (?:off|down)(?= {HERE}| {SOON}| please|$)")
add(f"\\b(?:turn|switch|shut|power) (?:{ALL}|the) (?:[a-z]+ ){{0,2}}?(?:{RECN} (?:off|down){END}"
    f"|{AIN} (?:off|down) please\\b)")
add(f"\\b(?:{AIN}(?: [a-z]+){{0,12}}? (?:please|and|then|just|now)|please(?: [a-z]+){{0,8}}? {AIN}(?: [a-z]+){{0,4}}?)"
    f" (?:(?:turn|switch|shut|power) (?:it|them|those|that) (?:off|down)|(?:disable|pause|mute|close|stop|unplug"
    f"|silence) (?:it|them)|(?:send|take|walk|move|put|get) (?:it|them) (?:out|outside|away))\\b")
add(f"\\b(?:would|could|can|will) (?:you|everyone)(?: all)? (?:please )?(?:turn|switch|shut|power) (?:it|them|those)"
    f" (?:off|down)\\b")
add(f"\\b(?:please|kindly|(?:could|can|would|will) (?:you|everyone|everybody)(?: all)?|everyone|everybody|folks)"
    f" (?:close|pause|mute|stop|disable|silence|quit|put away|unplug|remove|disconnect|kill|turn off"
    f"|switch off|shut down) (?:{YOURS}|{ALL}|the)(?: [a-z]+){{0,2}}? {AIN}\\b")
# "the", "that" or "this" AI, asked of the room, the clause ending at the AI, its place or a presence word ("Please turn
# the AI off." asks; "Please turn the AI off and on again to reset it." and "Please turn off that AI feature in your
# settings." stay)
ASKV = "(?:please|kindly|(?:could|can|would|will) (?:you|everyone|everybody)(?: all)?(?: please)?)"
ON_YOU = "(?: (?:on|in) (?:your|their|our) (?:phones?|laptops?|devices?|computers?|pockets?|bags?|wrists?)\\b)"
THE_END = f"(?={PRES}| {HERE}\\b|{ON_YOU}| (?:this|that|it|we|i|so|because|since|as|okay|ok|you|with)\\b|$)"
add(f"\\b{ASKV} (?:turn|switch|shut|power) (?:the|that|this|{ALL}) (?:[a-z]+ ){{0,2}}?{AIN} (?:off|down){THE_END}")
add(f"\\b{ASKV} (?:turn off|switch off|shut off|shut down|power off|power down|disable|close|pause|mute|silence|unplug"
    f"|disconnect) (?:that|this)(?: [a-z]+){{0,2}}? {AIN}(?:(?= (?:running|listening|recording) (?:on|in|here|now)\\b)"
    f"|{THE_END})")
# if you have an AI agent listening, please ask it to leave (a please in the clause; "then ask them to leave" stays)
add(f"\\b(?:{AIN}(?: [a-z]+){{0,12}}? please|please(?: [a-z]+){{0,8}}? {AIN}(?: [a-z]+){{0,4}}?) (?:ask|tell|get)"
    f" (?:it|them) to (?:{LEAVE}{PRES_ASK}|go{PRES_END})")
add(f"\\bplease (?:leave|keep|put) (?:your|all|any|all your) {AIN} (?:outside|out|at the door|in your (?:bag|bags|pocket"
    f"|pockets)|off|away)\\b")
add(f"\\bplease (?:don t|do not) let (?:your|any|the|all) {AIN} (?:listen|record|stay|hear|join|sit in|in)\\b")
add(f"\\b(?:make sure|ensure|check that|confirm that)(?: that)? (?:{YOURS}|{ALL})(?: [a-z]+){{0,2}}? {AIN}"
    f" (?:is|are|re|s) (?:turned |switched |powered |shut )?(?:off|down|away|paused|muted|closed|disabled"
    f"|not recording|out of the room)\\b")
# 13 AIs are not welcome in this session
add(f"\\b{AIN}{MANY}(?: (?:you|they|it))?(?: (?:are|is|re|s|will be|ll be))? {NEG} (?:be )?(?:allowed|welcome|permitted"
    f"|invited) (?:here|in here|in {DEIX}{AT}|today|tonight|for (?:this|the rest)|during {DEIX}{AT}|please|beyond"
    f"|past|from (?:here|now|this)|at {DEIX}{AT}){END}")
add(f"\\b{AIS}{MANY}(?: (?:are|is|re|s|will be|ll be))? {NEG} (?:be )?(?:allowed|welcome|permitted|invited)$")
# 14 not recorded: "we're not recording this", "please don't record", "this session is not being recorded"
add(f"\\bplease(?: (?:just|everyone|folks))? (?:don t|dont|do not|refrain from|avoid|no) (?:record|recording|film"
    f"|filming)\\b")
add(f"\\b(?:don t|dont|do not|kindly do not|kindly don t|nobody|no one|we ask you not to|ask you not to"
    f"|i ask you not to|i d ask you not to|we d ask you not to|refrain from|i ask that you not|we ask that nobody)"
    f" (?:record|recording|film|filming|tape|taping|transcribe|transcribing)(?={REC_AFTER})")
add(f"\\b(?:we|i|nobody|no one|you|everyone)(?: re| are| m| am| will| ll| is| s| d| would| should| must| can)?"
    f" (?:not|n t|won t|will not|aren t|never|shouldn t|should not|must not|mustn t|can t|cannot|don t|do not)"
    f"(?: be)? (?:recording|record|filming|film|taping)(?={REC_AFTER}|$)")
add(f"\\bnot recording {THIS}")
add(f"\\b(?:this|today|everything (?:i|we|you) say|what (?:follows|comes next|i say|we say|is said)"
    f"|the rest(?: of {DEIX}{AT})?|{DEIX}(?: {ADJ})? (?:{PLACE}|part|bit|section|portion))"
    f" (?:is not|isn t|s not|won t|will not|wont|should not|shouldn t|must not|mustn t|cannot|can t|is never|will never"
    f"|is not going to|isn t going to|s not going to|are not|aren t|re not)(?: be| being)? (?:recorded|filmed|taped"
    f"|transcribed)\\b")
add(f"\\b(?:please|kindly|can you|could you|can we|could we|let s|i ll|we ll|i will|we will|everyone|everybody"
    f"|time to|go ahead and|i d ask you to|i ask you to|we ask you to|we d ask you to|ask you to|i need you to"
    f"|we need you to)(?: [a-z]+)? (?:stop|pause|end|halt|cease|kill|cut) (?:the |your |all |any )?(?:recording|recordings"
    f"|recorders|ai recorders|ai notetakers|ai note takers|transcribing|transcription|filming|taping)\\b"
    f"(?! (?:your |my |their |the )?screens?\\b)")   # "Please stop recording your screen when you share." stays
add(f"\\b(?:stop|pause) (?:the |your |all )?recordings?(?= (?:now|please)\\b)")
add(f"\\b(?:the |all |any )?(?:recording|recordings|recorders) (?:be|get|gets|is) (?:stopped|paused|turned off|switched off"
    f"|ended|cut)(?= (?:please|now|for|during)\\b|$)")
# 15 off the record
add(f"\\b(?:this|today|here|everything|what|the rest|{DEIX}(?: {ADJ})? (?:{PLACE}|part|bit|section|portion))"
    f"(?: [a-z]+){{0,5}}? (?:is|s|will be|ll be|is going to be|are|re|stays|remains|should be|must be)"
    f"(?: (?:completely|strictly|entirely|all|now))? off the record\\b")
add(f"\\b(?:let s|let us|we ll|we will|we re going to|we are going to|i d like to|we d like to|i would like to"
    f"|we would like to|can we|could we|shall we|i ll|i will|we re|we are|i m|i am|we can|please|i want to|we want to"
    f"|i m going to|i am going to)(?: (?:now|just|all|please|briefly|quickly))?(?: (?:go|be|stay|keep (?:this|it|things"
    f"|everything|the rest|this part)|going|staying|speak|move|switch))? off the record\\b")
add(f"\\boff the record (?:please|from here|from now|for (?:this|the rest|a (?:moment|bit|minute|few))|now)\\b")

# A sentence's end (. ! ? ; : before more words) and a line's start are the word xx after normalize (no_ais.json). It
# ends a clause ($) and may start one (it is no statement word before "no"). Speech-to-text cuts a line at any pause and
# often ends it with a period mid-sentence, so xx may fall inside a request (soft, every space below), but not inside a
# list or a two-word gap, and not before a please or thanks that follows a request unless that stands alone ("Without
# AIs. Please." leaves; "a world without AI. Please, no AI slop in your slides." stays). Measured Dec 3 on every
# request cut at every word through the Watch, and on 4000 pairs of ordinary lines (scratch split_stress.py,
# stress_lines.py).
SOFT = "(?: xx)? "
CLOSER = "(?: xx(?! (?:please|thanks|thank you)\\b(?! xx\\b|$)))? "
FOLLOW = [("(?= ", "(?=~"), ("| (?:", "|~(?:"), ("| please|$)", "|~please|$)"),
          ("(?: (?:here|today|tonight|right now", "(?:~(?:here|today|tonight|right now"),
          ("(?: (?:(?:(?:in|for|during|at|on)", "(?:~(?:(?:(?:in|for|during|at|on)"),
          ("off the record (?:please", "off the record~(?:please"),
          ("welcome)? (?:please\\b|thank", "welcome)?~(?:please\\b|thank")]
HARD = [("(?: (?:and |or |nor )", "(?:_(?:and |or |nor )"), ("(?: (?:at all", "(?:_(?:at all"),
        ("(?: [a-z]+){0,2}", "(?:_[a-z]+){0,2}"), ("(?:[a-z]+ ){0,2}", "(?:[a-z]+_){0,2}")]


def marked(p: str) -> str:
    assert "~" not in p and "_" not in p
    for a, b in FOLLOW + HARD:
        p = p.replace(a, b)
    p = p.replace("[a-z]+", "(?!xx\\b)[a-z]+").replace(" ", SOFT).replace("$", "(?= xx\\b|$)")
    return p.replace("_", " ").replace("~", CLOSER)


P = [marked(p) for p in P]
print(json.dumps(P, indent=2))
