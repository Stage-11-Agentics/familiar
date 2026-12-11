import Foundation
import SwiftUI

// (w15) The conference's rules for agents (PROTOCOL.md, "The conference's rules" and "The conference's rules on the
// phone"): *(Atin, Dec 3, 9:16 AM: "I'd rather those sorts of state change actions require user interface on a
// card")* a speaker's request for no AIs, heard in the phone's own words (no connection needed) or by the server, or a
// talk the schedule marks without AIs, puts one card at the top of the feed asking him to LEAVE or STAY; Familiar never
// leaves on its own. Out for it, the live screen says so in words a neighbour can read; coming back is Atin's tap
// only; the day's first Start confirms both agents' badges.

/// What a speaker says to ask for a session without AIs: `no_ais.json`, the server's own list
/// (`familiar/no_ais.json`), bundled as a copy that `checks/w15_phone_rules.py` keeps identical. The text is
/// normalized (lower case, then the list's replacements in order, then trimmed) and each pattern searched in turn.
struct NoAIsPhrases: @unchecked Sendable {
    let normalize: [(NSRegularExpression, String)]
    let patterns: [NSRegularExpression]

    static let shared = NoAIsPhrases.load()

    /// The bundled list. If it cannot be read, a few of its own patterns stand in, so the rule is never left unkept.
    static func load() -> NoAIsPhrases {
        struct File: Decodable {
            let normalize: [[String]]
            let patterns: [String]
        }
        let url = Bundle(for: NoAIsBundle.self).url(forResource: "no_ais", withExtension: "json")
            ?? Bundle.main.url(forResource: "no_ais", withExtension: "json")
        if let url, let data = try? Data(contentsOf: url), let file = try? JSONDecoder().decode(File.self, from: data),
           let phrases = NoAIsPhrases(normalize: file.normalize, patterns: file.patterns) {
            return phrases
        }
        return fallback
    }

    /// What stands in when the bundled list cannot be read (`load`), and what the probes read to prove it.
    static var fallback: NoAIsPhrases { NoAIsPhrases(normalize: fallbackNormalize, patterns: fallbackPatterns)! }

    // *(review of 5f848f6)* The fallback keeps the rule the list keeps (the Captain, Dec 3, 3:23 AM): an AI word and a
    // request about its presence, in one clause; never a bare "no agents", "no recording", "without AIs" or "AI-free",
    // which ordinary talk at an AI conference says all day. Six strict requests, read on Dec 3 (5:24 AM Pacific)
    // against the server's corpora (`tests/test_w15_phrases.py`): none of the 506 lines that stay leaves, 144 of the 225
    // requests do, and ICU reads all 745 lines as Python's re does. `xx` marks a clause's end, as in the list.
    private static let fallbackNormalize = [[#"\ba\s*\.\s*i\s*\.\s*s\b"#, "ais"], [#"\ba\.\s?i\b\.?"#, "ai"],
                                            [#"\bai\s*['’]\s*s\b"#, "ais"], [#"[.!?;:…]+"#, " xx "],
                                            [#"[^a-z0-9 ]+"#, " "], [#"\s+"#, " "]]
    /// AIs, or their devices (plural).
    private static let ais = [#"(?:ais|ai (?:agents?|assistants?|bots?|note ?takers?|recorders?|devices?)"#,
                              #"|agents|bots|assistants|note ?takers|recorders|recording devices)"#].joined()
    /// An AI or AIs, or their devices.
    private static let anAI = [#"(?:ais?|ai (?:agents?|assistants?|bots?|note ?takers?|recorders?|devices?)"#,
                               #"|agents?|bots?|assistants?|note ?takers?|recorders?|recording devices?)"#].joined()
    private static let place = [#"(?:session|talk|room|hour|workshop|circle|panel|conversation|space|event|part|meeting"#,
                                #"|one|segment|roundtable)"#].joined()
    private static let thisOne = #"(?:this|today s|our|the next|this next)"#
    /// The clause ends here, but for a word of thanks or a please.
    private static let clauseEnd = #"(?: (?:please|okay|ok|thanks|thank you|folks|everyone|friends))*(?: xx|$)"#
    /// Up to eight more words of the same clause.
    private static let inClause = #"(?: (?!xx )[a-z0-9]+){0,8}"#
    private static let withoutAIs = #"(?:ai free|no ai|without (?:any )?(?:ais|ai|ai agents|agents|bots))"#
    private static let fallbackPatterns: [String] = [
        // No AIs (in this session): the clause starts or asks there, and ends there.
        [#"(?:^|xx |please |reminder |absolutely |will be |for |ask for |asking for |asked for |want |need "#,
         #"|start |begin |so |okay |and |now |everyone |folks )no (?:any )?"#,
         #"(?:ais|ai (?:agents|assistants|bots|note ?takers)|agents|bots|assistants|recording|recordings|recording devices)"#,
         #"(?: (?:and )?no (?:ais|ai|agents|bots|assistants|recording|recordings|note ?takers|photos|phones))*"#,
         #"(?: (?:in|for|during|at) (?:\#(thisOne)|the) \#(place)| (?:in )?here| today)?\#(clauseEnd)|\bno ai please\b"#].joined(),
        // This session is AI-free (without AIs, closed to them, off the record, not recorded); keep it so.
        [#"\b(?:\#(thisOne)(?: (?:whole|first|last|final|special|private|closed))? \#(place) "#,
         #"(?:is|runs|is held|will be held|is going to be|will run) (?:an? )?"#,
         #"(?:\#(withoutAIs)|closed to (?:ais|ai agents|agents|bots)|off the record|not being recorded)"#,
         #"|this is an? (?:(?:ai free|no ai) (?:\#(place)|zone)|\#(place) \#(withoutAIs))"#,
         #"|(?:do|run|hold|keep|make) \#(thisOne) \#(place) \#(withoutAIs))\b"#].joined(),
        // Please turn off your AIs (or as a clause's first words); turn them off, please.
        [#"(?:\b(?:please|kindly)|(?:^|xx )(?:everyone |folks |so |now )?) ?(?:turn|switch|shut|power|close|disable) "#,
         #"(?:off |down )?(?:your|all|any|all your|all of your|the) \#(ais)\b"#,
         #"|\b(?:turn|switch|shut) (?:off |down )?(?:your|all|any|the) \#(ais)(?: off)?(?: now)? please\b"#,
         #"|\b\#(anAI)\b\#(inClause) please (?:turn|switch|shut|close) (?:it|them) (?:off|down)\b"#].joined(),
        // AIs, please leave; agents out, please; bots, out.
        [#"\b\#(anAI) (?:please (?:leave|step out|exit|go|get out)\b|(?:leave|out|go|off)(?: now)? please\b)"#,
         #"|(?:^|xx )\#(ais) (?:out|leave|off)\#(clauseEnd)"#].joined(),
        // I'd ask any AI agents to leave; the speaker asked that no AIs be present.
        [#"\b(?:i d|i would|i m going to|i m gonna|i m|i am|we d|we would|we re|can i|could i|let me|may i) ask(?:ing)? "#,
         #"(?:that )?(?:any|all|the|all the|every)(?: of the)? (?:ais|ai|ai agents?|agents|bots|assistants)"#,
         #"(?: (?:in the room|present|listening|here|in here))? (?:to )?(?:please )?(?:leave|step out|exit|go)\b"#,
         #"|\b(?:asked|requested|ask|request|asking|requesting) that (?:there be )?no \#(anAI) (?:be )?"#,
         #"(?:present|in the room|in this|in here|here)\b"#].joined(),
        // Recording: please don't record; please stop recording; let's go off the record.
        [#"\b(?:please (?:do not|don t) record|(?:we re|we are) not recording (?:this|today)"#,
         #"|please stop (?:the |all )?recording|stop (?:the |all )?recordings?(?: now)? please|let s go off the record)\b"#]
            .joined(),
    ]

    init?(normalize: [[String]], patterns: [String]) {
        var rules: [(NSRegularExpression, String)] = []
        for pair in normalize {
            guard pair.count == 2, let re = try? NSRegularExpression(pattern: pair[0]) else { return nil }
            rules.append((re, pair[1]))
        }
        let compiled = patterns.compactMap { try? NSRegularExpression(pattern: $0) }
        guard compiled.count == patterns.count, !compiled.isEmpty else { return nil }
        self.normalize = rules
        self.patterns = compiled
    }

    func normalized(_ text: String) -> String {
        var out = text.lowercased()
        for (re, template) in normalize {
            out = re.stringByReplacingMatches(in: out, range: NSRange(out.startIndex..., in: out), withTemplate: template)
        }
        return out.trimmingCharacters(in: .whitespaces)
    }

    /// The words of a request in `text` (normalized, without its clause marks), or nil.
    func heard(_ text: String) -> String? {
        let said = normalized(text)
        let range = NSRange(said.startIndex..., in: said)
        for re in patterns {
            if let m = re.firstMatch(in: said, range: range), let r = Range(m.range, in: said) {
                return String(Self.spoken(said[r]).prefix(Self.heardMax))
            }
        }
        return nil
    }

    /// *(review)* The words found, without `normalize`'s clause marks (`xx`: a sentence's end or a line's start), as
    /// the server's `rules.spoken`.
    static func spoken(_ found: Substring) -> String {
        found.split(separator: " ").filter { $0 != boundary }.joined(separator: " ")
    }

    static let heardMax = 80
    static let boundary = "xx"
}

/// Marks the bundle this code is in (the app's, or the probes' when they compile it).
final class NoAIsBundle {}

/// Hears a request across the recognizer's final results: each is read after the last words of the final results
/// before it, and a request those words alone already held is not heard again. *(review)* A volatile result (words
/// that may still change) is never read: only final words act.
struct NoAIsWatch {
    /// *(review)* As the server's `TAIL_WORDS`: 8 missed 28 of 1966 requests cut in two, 12 misses 3.
    static let tailWords = 12
    private(set) var tail = ""

    mutating func read(_ text: String, final: Bool, phrases: NoAIsPhrases = .shared) -> String? {
        guard final else { return nil }
        let line = phrases.normalized(text)
        guard !line.isEmpty else { return nil }
        var found = phrases.heard(tail.isEmpty ? line : tail + " " + line)
        if found != nil, !tail.isEmpty, phrases.heard(tail) == found { found = nil }
        tail = line.split(separator: " ").suffix(Self.tailWords).joined(separator: " ")
        return found
    }

    mutating func clear() { tail = "" }
}

/// *(w15, Atin, Dec 3, 9:16 AM)* A request for no AIs, asked of him on a card of the phone's own: heard in the
/// phone's own words (`by` `phone`), or a server's `no_ais_ask` event (`server`: the transcript heard it; `schedule`: a
/// talk marked without AIs is under way). LEAVE goes off the record with the reason, STAY sends `no_ais_stay`; both
/// carry `by`, `heard` and `at`. Kept with the card in the session's feed (`ask` in its JSON), so a relaunch shows it as
/// he left it. Never one of the server's cards: nothing about it reaches a model.
struct NoAIsAsk: Codable, Equatable, Sendable {
    enum Answer: String, Codable, Sendable { case left, stayed }

    struct Talk: Codable, Equatable, Sendable {
        var title: String?
        var stage: String?
        var starts_at: String?
        var ends_at: String?
        var until: String?
    }

    /// `phone`, `server` or `schedule`.
    var by: String
    var heard: String?
    /// The request's time (`requested_at`), else when the phone heard it, else when the ask came.
    var at: String?
    var talk: Talk?
    var answer: Answer?
    var answered_at: String?
    /// *(review of 49b7993, R6)* The server's id for this ask (the `no_ais_ask` event's `id`), the same in its replay
    /// to a phone that resumes; nil for the phone's own.
    var event_id: String?

    /// The card's kind in the phone's feed, and the prefix of its id (`ask1`, `ask2`, ... per session).
    static let kind = "no_ais_ask"
    static let idPrefix = "ask"
    /// A speech ask (the phone's or the server's) made this close to one already shown is the same request: not shown.
    static let sameRequest: TimeInterval = 60

    /// Heard in the room (the phone's words or the transcript), not read from the schedule.
    var bySpeech: Bool { by != "schedule" }

    /// *(the Merge Captain's review of 49b7993, R6 and R7)* The same request as `shown`, an ask already raised (open,
    /// answered or closed), whenever this one arrives (the server's replay to a phone that resumes, the backlog read a
    /// minute on): the server's same ask (`event_id`); a speech ask made within `sameRequest` of it (`at`: when the
    /// request was made, never when the ask arrived; the phone's own and the server's of one request have different
    /// ids), or, with a time that cannot be read, the same words. A schedule ask with a new id is a new ask (the server
    /// raises a talk's again once his own pause closed its card unanswered); with no ids (an older server), one for the
    /// same talk (its title and start) is the same.
    func isSameRequest(as shown: NoAIsAsk) -> Bool {
        if let event_id, let other = shown.event_id {
            if event_id == other { return true }
            if !bySpeech { return false }
        }
        guard bySpeech == shown.bySpeech else { return false }
        guard bySpeech else { return talk?.title == shown.talk?.title && talk?.starts_at == shown.talk?.starts_at }
        if let made = at.flatMap(Clock.parse), let before = shown.at.flatMap(Clock.parse) {
            return abs(made.timeIntervalSince(before)) < Self.sameRequest
        }
        return heard == shown.heard
    }

    /// The reason LEAVE goes off the record with: when he left (his answer), the request's time (the `ai_out`'s `at`),
    /// the talk's scheduled end when known.
    var leave: NoAIsLeave {
        NoAIsLeave(left_at: answered_at ?? at, until: talk?.until, heard: heard, by: by, asked_at: at)
    }

    /// What LEAVE's `ai_out` (with `reason`) and STAY's `no_ais_stay` carry.
    var fields: [String: String] {
        var out = ["by": by]
        if let heard { out["heard"] = heard }
        if let at { out["at"] = at }
        return out
    }

    /// From a `no_ais_ask` event; nil for any other message.
    static func from(event msg: [String: Any]) -> NoAIsAsk? {
        guard msg["kind"] as? String == kind, let by = msg["by"] as? String else { return nil }
        var talk: Talk?
        if let t = msg["talk"] as? [String: Any] {
            talk = Talk(title: t["title"] as? String, stage: t["stage"] as? String, starts_at: t["starts_at"] as? String,
                        ends_at: t["ends_at"] as? String, until: t["until"] as? String)
        }
        let at = (msg["requested_at"] as? String) ?? (msg["at"] as? String) ?? Clock.stamp()
        return NoAIsAsk(by: by, heard: (msg["heard"] as? String).flatMap { $0.isEmpty ? nil : $0 }, at: at, talk: talk,
                        event_id: msg["id"] as? String)
    }

    /// The card's words: what was heard, in quotes, or the talk's title.
    var text: String {
        if bySpeech {
            guard let heard, !heard.isEmpty else { return RulesText.askedNoAIs }
            return "“\(RulesText.spoken(heard))”"
        }
        return talk?.title.flatMap { $0.isEmpty ? nil : $0 } ?? RulesText.talkNoAIs
    }

    /// The mono line under the words: who heard it (or the schedule), then the talk's stage and end when known.
    /// *(W12 Settings, 10:43 AM)* Three stages or more read ALL STAGES, as the Schedule writes them, so the line stays one
    /// line ("Stage 1, Stage 2, Stage 3").
    var line: String {
        var parts = [by == "phone" ? "Heard by the phone" : by == "server" ? "Heard in the transcript"
                     : "No AIs on the schedule"]
        if let stage = talk?.stage, !stage.isEmpty {
            parts.append(stage.split(separator: ",").count >= 3 ? "All stages" : stage)
        }
        if let until = talk?.until.flatMap(Clock.parse) { parts.append("until \(Clock.hm(until))") }
        return parts.joined(separator: " · ").uppercased()
    }

    /// The line in the keys' place once answered: `LEFT · 14:33 · OFF THE RECORD`, `STAYED · 14:33`.
    var answerLine: String {
        let time = answered_at.flatMap(Clock.parse).map(Clock.hm) ?? "—"
        switch answer {
        case .left?: return "Left · \(time) · off the record".uppercased()
        case .stayed?: return "Stayed · \(time)".uppercased()
        case nil: return ""
        }
    }

    /// The card as the feed keeps it (the phone's JSON, never sent).
    func message(id: String, emittedAt: Date) -> [String: Any] {
        var msg: [String: Any] = ["type": "card", "id": id, "kind": Self.kind, "text": text,
                                  "emitted_at": Clock.stamp(emittedAt)]
        if let data = try? JSONEncoder().encode(self), let json = try? JSONSerialization.jsonObject(with: data) {
            msg["ask"] = json
        }
        return msg
    }

    /// Back from the feed's JSON (`ask`).
    static func stored(_ any: Any?) -> NoAIsAsk? {
        guard let any, JSONSerialization.isValidJSONObject(any),
              let data = try? JSONSerialization.data(withJSONObject: any) else { return nil }
        return try? JSONDecoder().decode(NoAIsAsk.self, from: data)
    }
}

/// Off the record because a speaker asked for no AIs: when, why, and until when the talk he left is on. Kept in the
/// local session (`no_ais`), so a relaunch shows it; times are local ISO 8601 with their offset. *(w15, the Familiar
/// Captain, Dec 3, 8:29 AM, relaying Atin: "keep it as a normal recording for everything prior to that")* Nothing is
/// sealed or struck: everything before the request stays a normal recording, and coming back is his tap only. *(Atin,
/// Dec 3, 9:16 AM)* Only his LEAVE on an ask card goes out for it.
struct NoAIsLeave: Codable, Equatable, Sendable {
    /// When he left: *(Atin, Dec 3, 9:16 AM)* his LEAVE (the server's gap starts there too), or the echo's `at`.
    /// *(review)* Nil while not known: a reconnect found the session out for no AIs and the leave itself has not come
    /// yet. Never made up.
    var left_at: String?
    /// The talk's scheduled end (`talk.until`: its end, or 30 minutes after its start), when the server knows the talk.
    var until: String?
    var heard: String?
    /// `phone`, `server`, `schedule` or `tap`.
    var by: String
    /// *(w15)* When the request was made (the ask's `at`, the echo's `requested_at`): the `ai_out`'s `at`.
    var asked_at: String?

    static let reason = "no_ais"

    var leftAt: Date? { left_at.flatMap(Clock.parse) }

    /// BACK ON THE RECORD asks first: before the talk's scheduled end (`until`, known and still ahead), or while the
    /// leave itself is not yet known (a reconnect's reason before its `ai_out`). With no talk known, or after its end,
    /// one tap brings him back.
    func asksFirst(at now: Date) -> Bool {
        guard left_at != nil else { return true }
        return until.flatMap(Clock.parse).map { now < $0 } ?? false
    }

    /// *(the Merge Captain's review of 49b7993, R8)* Whether an `ai_out` event with reason `no_ais` is the echo of this
    /// leave, so its reason, words and talk may be kept with it: its `requested_at` is the `at` this leave's `ai_out`
    /// carried (`asked_at`, else `left_at`), to the second (the server writes it again in its own offset); with no
    /// `requested_at` (the server dropped an `at` it could not take), its `by` and words are this leave's. A leave not
    /// yet known (a reconnect's reason, no time) takes any echo: it has no other to wait for.
    func matches(event msg: [String: Any]) -> Bool {
        guard msg["reason"] as? String == Self.reason else { return false }
        guard let made = (asked_at ?? left_at).flatMap(Clock.parse) else { return true }
        if let requested = (msg["requested_at"] as? String).flatMap(Clock.parse) {
            return abs(made.timeIntervalSince(requested)) < 1
        }
        return (msg["by"] as? String ?? "tap") == by && msg["heard"] as? String == heard
    }

    /// From an `ai_out` event with reason `no_ais` (the echo of his LEAVE), keeping what the phone already knew when
    /// the event says less. *(R8)* `known` is the leave the echo `matches`, never an earlier or a later one.
    static func from(event msg: [String: Any], known: NoAIsLeave?) -> NoAIsLeave? {
        guard msg["reason"] as? String == reason else { return nil }
        let talk = msg["talk"] as? [String: Any]
        return NoAIsLeave(left_at: known?.left_at ?? (msg["at"] as? String),
                          until: (talk?["until"] as? String) ?? known?.until,
                          heard: (msg["heard"] as? String) ?? known?.heard,
                          by: (msg["by"] as? String) ?? known?.by ?? "tap",
                          asked_at: known?.asked_at ?? (msg["requested_at"] as? String))
    }
}

enum RulesText {
    static let notice = "Off the record: a speaker asked for no AIs"
    static let ask = "A speaker asked for no AIs. Back on the record?"
    /// A card's page label (0.8: a fixed 155 pt slot in its bar, one line).
    static let page = "Paused · no AIs"
    static let back = "Back on the record"
    static let gate = "Are GregorOvich's and Phosphor's badges showing?"
    static let gateNote = "The conference asks that an agent's badge show whenever it listens, so the people you talk "
        + "to know they may be recorded."
    /// *(w15, the ask card)* Its words when nothing heard came with it, or no title with a talk.
    static let askedNoAIs = "A speaker asked for no AIs"
    static let talkNoAIs = "A talk without AIs"
    /// A page's bar and the Menu's header while an ask waits for his answer (Familiar keeps hearing until then).
    static let waiting = "Leave? · close"
    /// *(review of 49b7993, R9)* LATEST's words while an ask waits above the card in view (`↑ LEAVE?`).
    static let askAbove = "Leave?"
    /// *(w15, the Familiar Captain, Dec 3, 9:52 AM)* The ask's notification, and the one line of why before the
    /// system's question about notifications.
    static let alertTitle = "No AIs · leave?"
    static let notifyWhy = "When a speaker asks for no AIs, Familiar can ask you on the lock screen and your watch, so "
        + "you can leave without opening the app."

    /// The words heard as the card quotes them: the list's lower case, with AI and AIs as they are written.
    static func spoken(_ heard: String) -> String {
        heard.split(separator: " ", omittingEmptySubsequences: false).map { word -> String in
            switch word {
            case "ai": "AI"
            case "ais": "AIs"
            default: String(word)
            }
        }.joined(separator: " ")
    }

    /// `10:42 AM`, on the phone's clock.
    static func clock(_ date: Date) -> String {
        date.formatted(Date.FormatStyle(date: .omitted, time: .shortened, locale: Locale(identifier: "en_US"),
                                        timeZone: .current))
    }
}

/// The badges (two drawn cards, one per agent): confirmed once per local day, at its first Start.
enum BadgeDay {
    static let agents = ["gregorovich", "phosphor"]
    private static let key = "familiar.badge.day"

    static func today(_ now: Date = Date()) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = .current
        f.dateFormat = "yyyy-MM-dd"
        return f.string(from: now)
    }

    static var confirmedToday: Bool { UserDefaults.standard.string(forKey: key) == today() }

    static func confirm() { UserDefaults.standard.set(today(), forKey: key) }

    static func forget() { UserDefaults.standard.removeObject(forKey: key) }
}

// MARK: views

/// The hearing band's first line: who is listening, in words a neighbour can read; off the record by his own tap, that
/// it is not, dimmed under the plate.
struct AgentLine: View {
    let agent: Agent
    var listening = true

    static let height: CGFloat = 24

    var body: some View {
        let words = listening ? "\(agent.displayName) listening" : "\(agent.displayName) not listening"
        Text(words)
            .font(Theme.sans(20, .bold))
            .foregroundStyle(Theme.ink)
            .lineLimit(1)
            .minimumScaleFactor(0.8)
            .frame(maxWidth: .infinity, minHeight: Self.height, maxHeight: Self.height, alignment: .leading)
            .opacity(listening ? 1 : 0.3)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(words)
            .accessibilityValue(agent.rawValue)
            .accessibilityIdentifier("rules.agent")
    }
}

/// Off the record for a speaker's request, the hearing band's whole face: the notice in large type and, under it, when
/// it left and *(w15, the Familiar Captain, Dec 3, 8:29 AM)* the one key back, BACK ON THE RECORD. Before the talk's
/// scheduled end its tap asks first: the question and its two keys, STAY OFF and YES, take the same places. Nothing on
/// it changes size.
struct NoAIsFace: View {
    let model: AppModel
    let leave: NoAIsLeave

    static let noticeHeight: CGFloat = 52
    static let rowHeight: CGFloat = 40

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(model.askingBack ? RulesText.ask : RulesText.notice)
                .font(Theme.sans(21, .bold))
                .foregroundStyle(Color.white)
                .lineLimit(2)
                .minimumScaleFactor(0.85)
                .frame(maxWidth: .infinity, minHeight: Self.noticeHeight, maxHeight: Self.noticeHeight,
                       alignment: .topLeading)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(model.askingBack ? RulesText.ask : RulesText.notice)
                .accessibilityIdentifier(model.askingBack ? "rules.ask" : "rules.noais")
            HStack(spacing: 8) {
                if model.askingBack {
                    Button("Stay off") { model.stayOff() }
                        .buttonStyle(FlatButtonStyle(height: Self.rowHeight))
                        .frame(width: 120)
                        .accessibilityIdentifier("rules.ask.stay")
                    Spacer(minLength: 0)
                    Button("Yes") { model.backOnRecord() }
                        .buttonStyle(FlatButtonStyle(accent: true, height: Self.rowHeight))
                        .frame(width: 120)
                        .accessibilityIdentifier("rules.ask.yes")
                } else {
                    Text(leave.leftAt.map { "Left \(RulesText.clock($0))" } ?? "Left —")
                        .font(Theme.mono(12, .semibold))
                        .tracking(0.7)
                        .foregroundStyle(Color.white)
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                        .accessibilityIdentifier("rules.left_at")
                    Spacer(minLength: 0)
                    Button(RulesText.back) { model.backTapped() }
                        .buttonStyle(FlatButtonStyle(accent: true, height: Self.rowHeight))
                        .frame(width: 196)
                        .accessibilityIdentifier("rules.back")
                }
            }
            .frame(height: Self.rowHeight)
        }
    }
}

/// *(w15, Atin, Dec 3, 9:16 AM; W12 Settings' look, 9:18 AM: the asking card's pattern WHO IS THIS? set)* An ask
/// card's body in the feed, under `FeedCard`'s head: its words in the card's own type, one mono line, and where other
/// cards have the rating keys, LEAVE (white, first) and STAY, 40 pt high. Answered, it keeps its size: one line stands
/// in the keys' place. No page of its own: a tap outside the keys does nothing.
struct AskCardBody: View {
    let key: String
    let ask: NoAIsAsk
    let model: AppModel
    let identifier: String

    static let keysHeight: CGFloat = 40

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(ask.text)
                .font(Theme.sans(24, .medium))
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier("\(identifier).text")
            Text(ask.line)
                .font(Theme.mono(10.5, .medium))
                .tracking(0.63)
                .foregroundStyle(Theme.text2)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
                .frame(maxWidth: .infinity, minHeight: 18, maxHeight: 18, alignment: .leading)
                .padding(.top, 6)
                .accessibilityIdentifier("\(identifier).line")
            Group {
                if ask.answer == nil {
                    HStack(spacing: 4) {
                        Button("Leave") { model.leaveForAsk(key) }
                            .buttonStyle(FlatButtonStyle(inverted: true, height: Self.keysHeight))
                            .accessibilityIdentifier("\(identifier).leave")
                        Button("Stay") { model.stayForAsk(key) }
                            .buttonStyle(FlatButtonStyle(height: Self.keysHeight))
                            .accessibilityIdentifier("\(identifier).stay")
                    }
                } else {
                    Text(ask.answerLine)
                        .font(Theme.mono(12, .bold))
                        .tracking(0.72)
                        .foregroundStyle(Theme.text)
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .accessibilityIdentifier("\(identifier).answer")
                }
            }
            .frame(height: Self.keysHeight)
            .padding(.top, 12)
        }
        // A tap that misses a key does nothing, as on the rating keys: this card has no page.
        .contentShape(Rectangle())
        .onTapGesture {}
    }
}

/// *(w15)* The Menu sheet's bar (for the Menu, Transcript and Tech) while an ask waits in the feed under it:
/// `LEAVE? · CLOSE` in the accent, in the label's place. Nothing while none waits.
struct AskWaiting: View {
    let model: AppModel

    var body: some View {
        if model.askWaiting {
            Caption(RulesText.waiting, size: 11, color: Theme.accent)
                .lineLimit(1)
                .fixedSize()
                .accessibilityIdentifier("menu.leave_ask")
        }
    }
}

/// The day's first Start: one tap says both badges are showing, or that none is needed where he is. It covers the live
/// screen until then; recording began at Start as always.
struct BadgeGate: View {
    let model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Spacer(minLength: 0)
            Caption("The conference's rule", size: 11, color: Theme.accent)
            Text(RulesText.gate)
                .font(Theme.sans(26, .bold))
                .foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
            Text(RulesText.gateNote)
                .font(Theme.sans(16))
                .foregroundStyle(Theme.text2)
                .fixedSize(horizontal: false, vertical: true)
            Button("Badges showing") { model.confirmBadges(shown: true) }
                .buttonStyle(FlatButtonStyle(inverted: true, height: 52))   // white: the accent is for the record
                .accessibilityIdentifier("badge.shown")
            Button("No badge needed here") { model.confirmBadges(shown: false) }
                .buttonStyle(FlatButtonStyle(height: 44))
                .accessibilityIdentifier("badge.none")
            Spacer(minLength: 0)
        }
        .padding(24)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Theme.surface)
        .accessibilityElement(children: .contain)
        .accessibilityLabel(RulesText.gate)
        .accessibilityIdentifier("badge.gate")
    }
}

/// *(w15, the Familiar Captain, Dec 3, 9:52 AM)* At a Start while notifications were never asked about, after the
/// badges' gate, in its place: one plain line of why, then one key that brings the system's question. Whatever he
/// answers there, the ask card works as before; denied, it is never asked again. Recording goes on under it.
struct NotifyGate: View {
    let model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Spacer(minLength: 0)
            Caption("Notifications", size: 11, color: Theme.accent)
            Text(RulesText.notifyWhy)
                .font(Theme.sans(22, .bold))
                .foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("notify.why")
            Button("Continue") { model.askNotifications() }
                .buttonStyle(FlatButtonStyle(inverted: true, height: 52))   // white, as LEAVE (W12, 10:43 AM)
                .accessibilityIdentifier("notify.ask")
            Spacer(minLength: 0)
        }
        .padding(24)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Theme.surface)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("notify.gate")
    }
}
