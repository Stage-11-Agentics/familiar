import Foundation
import Observation
import SwiftUI
import UIKit
import os

/// The feed's moves, for a check's failed run (`app.log`): what came to rest, what closed, the scroll's phases.
let feedLog = Logger(subsystem: "com.gregorovich.familiar", category: "feed")

struct TranscriptLine: Identifiable, Equatable {
    let id: String
    let text: String
    let audioStart: Double
    let audioEnd: Double
    let emittedAt: Date
    /// (w13) The voice the server took the line for (`atin`, `s2` ...), and the name it shows under (W13
    /// Diarization's `speaker`, `speaker_name`); nil when it could not tell. A `speakers` event may change either.
    var speaker: String? = nil
    var speakerName: String? = nil
}

/// (w13) A row of the Transcript: a line heard, or a message of a card's conversation with its tag.
struct TranscriptRow: Identifiable {
    let id: String
    let at: Date
    let text: String
    var tag: String?
    /// Over a line where the speaker changes, who spoke; `Unsure` over a line no voice was told for that follows a
    /// line with one, so it is not read as the voice above.
    var speaker: String?
    var isAtin = false
    var unsure = false
    /// The name the line's voice shows under, on every line of it (`transcript.line`'s value); nil when it has none.
    var name: String?
}

struct Person: Equatable {
    let slug: String
    let name: String
    let oneLine: String
    let lookFor: String
    let openers: [String]
    let photo: String?
    /// (w6) The people file's `speaking` line, and the person's talks in order of start (both empty for most people).
    var speaking: String? = nil
    var talks: [Talk] = []
    /// (w7) What the full card shows besides: how the conference lists them, their track and handles, what they have
    /// been doing lately, and their own profile on the ticket site.
    var listedAs = ""
    var track = ""
    var handles = ""
    var lately = ""
    var siteProfile: SiteProfile? = nil
    /// (w7) A short phrase shown as written about whether they are coming (`not coming`, `unconfirmed`), with one
    /// sourced sentence; nil when the file says nothing of it.
    var status: String? = nil
    var statusNote = ""
    /// (w12) Their links as the server sends them (`person.links`; empty from an older server or file), and their
    /// bio on X (`x_bio`, paragraphs), for the full card.
    var links: [PersonLink] = []
    var xBio = ""
    /// *(w21)* `person.kind` as the server sends it (`met` for a stranger met, `agent`, ...), else empty; and his notes
    /// on them as the card carried them (`person.notes`, newest first, at most 5) with how many there are in all
    /// (`notes_count`).
    var kind = ""
    var notes: [PersonNote] = []
    var notesCount = 0
}

/// (w7) A person's own profile on the conference's ticket site: their line, their about (paragraphs), their links.
struct SiteProfile: Equatable {
    let line: String
    let about: String
    let links: [String]
    let url: String
}

/// (w7) The opening of a speaker's dossier on the server, for the full card.
enum DossierState: Equatable {
    case loading
    case shown(section: String, paragraphs: [String])
    case none
}

/// (w7) Feedback is sent once (Atin, Nov 30, 11:42 PM: Like and a reason "should mark the card as sent ... a one-time
/// thing"): a reason sends at once with its side; a side alone sends after `sendPause`, or at a second tap on it. The
/// card shows Sent only once the server has recorded it (its `react` event, which echoes the `ref`), and says so when
/// it could not be sent. From the send on, the keys are locked.
struct FeedbackSend: Equatable {
    enum State: String { case choosing, sending, sent, failed }

    var state: State
    var verdict: Feedback
    /// The `react`'s ref (set when it goes out).
    var ref = ""
    /// (w13) The card id it went with (set when it goes out): the quick card's, after the writer's card took its place.
    var target = ""
    /// Choosing: when the side alone goes.
    var until: Date?
    /// Sending: when it first went out on the link there is now (nil: it waits to go).
    var went: Date?
    /// Sending: it went out, and the server has not answered for `answerWait`.
    var unanswered = false
    /// Failed: why, as the server said.
    var why = ""

    /// What was chosen, in the keys' words: `Like · Excellent`, or the side alone.
    var words: String {
        verdict.side == verdict ? verdict.key : "\(verdict.side.key) · \(verdict.key)"
    }
}

/// Atin's feedback under every card, person card, proposal and spoken line, sent as `react` verdicts (w6, Atin, Nov
/// 30: "be sure to have a general like and don't like"): Like or Don't like first, then that side's reasons. The last
/// one tapped counts; a reason says its side too.
enum Feedback: String, CaseIterable, Sendable {
    case like
    case dislike
    case excellent
    case rightTime = "right_time"
    case newToMe = "new_to_me"
    case rightLevel = "right_level"
    case useful
    case notGreat = "not_great"
    case wrongTime = "wrong_time"
    case tooBasic = "too_basic"
    case tooTechnical = "too_technical"
    case miss

    /// The two general keys, Like first.
    static let sides: [Feedback] = [.like, .dislike]

    /// Each side's reasons, in the order they show: each positive above where its opposite would be.
    static func reasons(_ side: Feedback) -> [Feedback] {
        side == .like ? [.excellent, .rightTime, .newToMe, .rightLevel, .useful]
                      : [.notGreat, .wrongTime, .tooBasic, .tooTechnical, .miss]
    }

    /// Like or Don't like: the side this verdict is on (a side key is its own).
    var side: Feedback {
        switch self {
        case .like, .excellent, .rightTime, .newToMe, .rightLevel, .useful: .like
        default: .dislike
        }
    }

    /// His words, as the listener reads them (PROTOCOL.md `react`, familiar/protocol.py FEEDBACK).
    var words: String {
        switch self {
        case .like: "Liked it"
        case .dislike: "Didn't like it"
        case .excellent: "Excellent"
        case .rightTime: "Perfect timing"
        case .newToMe: "New to me"
        case .rightLevel: "The right level"
        case .useful: "Useful"
        case .notGreat: "Not that great"
        case .wrongTime: "Interesting, wrong time"
        case .tooBasic: "Too entry level"
        case .tooTechnical: "Too technical"
        case .miss: "A total miss"
        }
    }

    /// The key's label, short enough for five keys across the phone.
    var key: String {
        switch self {
        case .like: "Like"
        case .dislike: "Don't like"
        case .excellent: "Excellent"
        case .rightTime: "Right time"
        case .newToMe: "New to me"
        case .rightLevel: "Right level"
        case .useful: "Useful"
        case .notGreat: "Not great"
        case .wrongTime: "Wrong time"
        case .tooBasic: "Too basic"
        case .tooTechnical: "Too tech"
        case .miss: "Miss"
        }
    }
}

/// (w13, F60) What Jev decided when its gate opened, as the gate request's `listener` `thinking` carries it (`jev`):
/// each of its `moment` choices with its probability, and `worth_a_glance`. Jev is an optional external model whose
/// client is not included in this release: without it no `jev` arrives, and no card of this kind is made.
struct JevMoment: Equatable {
    let moment: [String: Double]
    let worthAGlance: Double

    /// The three likeliest choices, likeliest first (a tie in Jev's order of the choices).
    var likeliest: [(name: String, p: Double)] {
        let order = Self.choices.map(\.name)
        let rank = { (name: String) in order.firstIndex(of: name) ?? order.count }
        return moment.sorted { $0.value != $1.value ? $0.value > $1.value : rank($0.key) < rank($1.key) }
            .prefix(3).map { ($0.key, $0.value) }
    }

    /// Jev's six choices in its order, each in the words a person reads (the keeper's spec, F60).
    static let choices: [(name: String, words: String)] = [
        ("nothing", "Nothing"),
        ("unsure_fact", "A fact nobody was sure of"),
        ("open_question", "A question nobody answered"),
        ("invites_question", "Questions were invited"),
        ("worth_keeping", "Something to follow up on"),
        ("asked_assistant", "The assistant was asked"),
    ]

    static func words(_ name: String) -> String {
        choices.first { $0.name == name }?.words ?? name.replacingOccurrences(of: "_", with: " ").capitalized
    }

    /// From a `thinking`'s `jev`: nil unless it holds at least one probability.
    init?(_ value: Any?) {
        guard let jev = value as? [String: Any], let raw = jev["moment"] as? [String: Any] else { return nil }
        var moment: [String: Double] = [:]
        for (name, p) in raw {
            if let p = p as? NSNumber, p.doubleValue.isFinite { moment[name] = min(1, max(0, p.doubleValue)) }
        }
        guard !moment.isEmpty else { return nil }
        self.moment = moment
        let glance = (jev["worth_a_glance"] as? NSNumber)?.doubleValue ?? 0
        worthAGlance = glance.isFinite ? min(1, max(0, glance)) : 0
    }

    init(moment: [String: Double], worthAGlance: Double) {
        self.moment = moment
        self.worthAGlance = worthAGlance
    }
}

struct Card: Identifiable, Equatable {
    /// A spoken line's state: waiting behind another, being said (a tap stops it), said in full, or stopped before
    /// the end.
    enum Speech: String { case waiting, speaking, said, stopped }

    let id: String
    /// The server's kind, or `said` for a line the phone voiced.
    let kind: String
    let text: String
    let emittedAt: Date
    let person: Person?
    /// A person card's photo on the session's server (`photo_url` resolved against its origin), or nil.
    let photoURL: URL?
    /// The words heard when a person's name was matched loosely (a sound-alike letter off), else nil.
    var heardAs: String?
    /// (w7) How a person card's name came up: `introduced` or `mentioned` (nil on other cards).
    var heard: String?
    /// The agent who spoke a `said` line.
    var agent: Agent?
    var speech: Speech?
    var read = false
    /// (w14) A `page` card's talk page, else nil.
    var page: PageRef?
    /// *(w15)* The phone's own card asking him to LEAVE or STAY for a request for no AIs, else nil.
    var ask: NoAIsAsk?
    /// (w13) The id of the earlier card whose place this one takes (`card.replaces`: Jev's writer's card after the
    /// quick card of the same moment), else nil.
    var replaces: String?
    /// (w13) A quick card a writer's card may still take the place of (`card.quick`): its MORE waits for the writer's.
    var quick = false
    /// (w13, F60) A pending card's: what Jev decided when its gate opened (kind `pending`, the gate request's id).
    var jev: JevMoment?
    /// (w16, talk signal) `card.signal`: the talk this card says is starting, for its START / END key, else nil.
    var signal: TalkSignal?
    /// *(w22)* The HIGHLIGHT press this card is about (`card.highlight`): its `mark` card, which confirms it, or a card
    /// the deeper look wrote about it, which goes under that `mark` card in the feed. Else nil.
    var highlight: String?
    var isHighlightKept: Bool { kind == "mark" && highlight != nil }
    /// *(w21)* A person card offered as one to pick for a note he typed in CHAT (`note_pick` `{text}`): his words, to
    /// fill its NOTE field.
    var notePick: String?
    /// *(D2)* `card.would_say`: a line the agent would have said aloud, shown for him to say himself (Dec 5: the phone
    /// never speaks). Its head and its page say TO SAY.
    var wouldSay = false
    /// *(d3)* `card.strike`: a notice offering to strike a span he asked for, for its STRIKE key, else nil.
    var strike: StrikeOffer?

    /// (w13, F60) The card the phone shows while a gate request is written: Jev's question and probabilities, until a
    /// card takes its place or the request ends with none. Not a card of the day: never rated, closed, opened, kept or
    /// counted.
    static let pending = "pending"
    var isPending: Bool { kind == Self.pending }

    /// (w13) The kind as a card's head names it, before its time: `FACT · 14:28`.
    var heading: String { highlight != nil && !isHighlightKept ? "↳ \(kindHeading)" : kindHeading }

    private var kindHeading: String {
        switch kind {
        case "comment": "Comment"
        case "question": "Question"
        case "fact": "Fact"
        case "remember": "Remember"
        case "person": "Person"
        case "said": "Said aloud"
        case "answer": "Answer"
        case "notice": "Notice"
        case "help": "About Familiar"
        case "feedback": "Feedback item"
        case "mark": "Marked"
        case "chat": "Chat"
        case "page": "Talk page"                            // (w14)
        case NoAIsAsk.kind: "No AIs"                        // (w15)
        default: kind.replacingOccurrences(of: "_", with: " ").capitalized
        }
    }

    /// (w13) His own words kept for him (a feedback item, a mark, a conversation of his own): a small card, never
    /// rated, `YOURS` in its head.
    var isOwn: Bool { ["feedback", "mark", "chat"].contains(kind) }

    /// (w13) A card that MORE is written for: the kinds that are the agent's words. A person's MORE is their dossier;
    /// a line said aloud, an answer, a notice and his own words have none.
    var hasMore: Bool { person == nil && ["fact", "question", "comment", "remember", "help"].contains(kind) }

    /// (w13) What a question asked on this card's page is about, for `say.about` and `more.about`.
    var about: [String: String] {
        let words = person.map { [$0.name, RichText.plain($0.oneLine)].filter { !$0.isEmpty }.joined(separator: ": ") }
        return ["id": id, "kind": kind, "text": words ?? RichText.plain(text)]
    }

    /// (w7) What the card is about, as its header: a person's name; for any other card, its text.
    var subject: String { person?.name ?? RichText.plain(text) }

    /// (w7) The kind, small and secondary under the subject: nothing for a person (the name says it).
    var kindLabel: String {
        switch kind {
        case "comment": "Comment"
        case "question": "Question"
        case "fact": "Fact"
        case "remember": "Remember"
        case "person": ""
        case "said": "Said aloud"
        case "page": "Talk page"
        default: kind.capitalized
        }
    }
}

/// (w16, talk signal) A card's `signal`: the talk (schedule id), its title and its end. Read leniently: no object, no
/// signal; an `ends_at` that does not parse is nil (the row then never reads OVER).
struct TalkSignal: Equatable, Sendable {
    let talk: String
    let title: String
    let endsAt: Date?

    init?(_ value: Any?) {
        guard let raw = value as? [String: Any] else { return nil }
        talk = raw["talk"] as? String ?? ""
        title = raw["title"] as? String ?? ""
        endsAt = (raw["ends_at"] as? String).flatMap(Clock.parse)
    }

    /// START stays this long past `ends_at`, then the row reads OVER (END on the talk started shows however late).
    static let grace: TimeInterval = 5 * 60
}

/// A person card's photo: loading, drawn, or shown without one (no `photo_url`, a failed load, or one over 3 s).
enum CardPhoto {
    case loading
    case drawn(UIImage)
    case none
}

struct Proposal: Identifiable, Equatable {
    let id: String
    let agent: String
    let text: String
    let emittedAt: Date
    let expiresAt: Date
    var answer: Bool?

    /// The agent's name as the screens show it.
    var agentName: String { Agent(rawValue: agent)?.displayName ?? agent }
}

/// How long has been recorded on the phone's local day `day` (w7): the stored sessions' seconds in it, other than the
/// live one, and the live one's. Only audio taken on the record is in a recording, so both are time on the record.
struct RecordedToday: Equatable {
    /// The day counted, as it was in the phone's time zone when it was counted: a flight to another zone changes
    /// nothing shown until the engine counts again.
    var day: DateInterval
    var others: TimeInterval
    var mine: TimeInterval
    /// *(w16, F65)* The live session's whole time on the record, every day of it: the top line's time.
    var session: TimeInterval = 0

    /// The seconds to show at `now`: nothing recorded yet on a day these were not counted for.
    func seconds(at now: Date) -> TimeInterval {
        now >= day.start && now < day.end ? others + mine : 0
    }
}

/// Everything the screens show and every action they take. Lives on the main actor; the session engine reports in.
@MainActor @Observable
final class AppModel {
    /// *(w12)* `leftOpen`: a session the app was closed in while it recorded, found at launch, waiting for RESUME or END.
    enum Screen { case start, consent, live, leftOpen }

    /// *(w12)* A session the app was closed in while it recorded, as the launch found it: nothing is heard until Atin
    /// picks RESUME or END (the Captain, Dec 3: "I hear nothing until he presses Start").
    struct LeftOpen {
        let session: LocalSession
        /// When it began on this phone.
        let began: Date?
        /// What its recording holds on the phone, and how much of it the server has not taken yet (seconds).
        let recorded: TimeInterval
        let unsent: TimeInterval
    }

    let config: LaunchConfig
    /// (w13) The Menu's settings, kept on the phone.
    let settings: Settings
    var screen: Screen = .start

    // The session's settings. Atin, Nov 30: no realm or mode choice on the start screen; a session is personal unless
    // FAMILIAR_REALM says otherwise at launch, and (w13) its mode is the Menu's Spoken lines (*(w20)* casual unless
    // FAMILIAR_MODE says otherwise: Spoken lines is a lever now, and START TALK the way into talk mode).
    var realm: Realm = .personal
    /// *(w20)* Whatever changes it (START TALK, END, a card's START or END, a `status` from the server), the new mode's
    /// levers go live: the Mixer edits the live set again, and the session's server hears that set (`sendPrefs`).
    var mode: Mode = .casual {
        didSet {
            guard mode != oldValue else { return }
            mixerEdit = nil
            sendPrefs(engine)
        }
    }
    /// (w16, talk signal) The talk whose START is in force: set at his START, cleared at END and at any change to
    /// casual, and by the Menu's NEVER; it follows `status.talk` as `mode` follows `status.mode`. Kept with the session.
    private(set) var startedTalk: String?
    /// (w16, talk signal; the Opus verifier's 10) The mode the START in force left (talk under NEVER, or casual): its
    /// END goes back to it on the screen at once, as the server does. Kept with the session.
    @ObservationIgnored private var startedFrom: Mode?
    /// *(w22 T2)* The server's newest `status` had `mode_by` (the room's switch `offer` or `on`): one END always returns
    /// him to casual (T1, "One END"), so the screen never goes back to `startedFrom`. Kept with the session.
    @ObservationIgnored private var oneEnd = false
    var agent: Agent = .gregorovich

    // The live session.
    var link: LinkState = .offline
    var inputName = ""
    /// True while the input is delivering audio; the listening line follows this, not the link.
    var capturing = false
    var onRecord = true {
        didSet { if oldValue, !onRecord { converse.offRecord() } }   // (w22 C2) off the record ends a conversation
    }
    var offSince: Date?
    var startedAt: Date?
    /// *(w12)* When the session on screen began on this phone (its Start, or its recording's `started_at` when
    /// resumed): the live screen says so, so two sessions never pass as one.
    var began: Date?
    /// *(w12)* Recorders in this process still taking audio that this screen does not show (`Recorders`): the start
    /// screen names them with an End of their own, and the live screen's End ends them too.
    private(set) var unseenRecorders = 0
    /// *(w12)* The session the launch found open, while the `leftOpen` screen shows it.
    private(set) var leftOpen: LeftOpen?
    /// *(w12)* False for `startGuard` after a session leaves the screen: a Start then is ignored (Dec 3: End is bottom
    /// right and Start fills the next screen under the same thumb: an End and a Start a moment apart began a session).
    private(set) var startArmed = true
    /// *(w12)* How many Start taps the guard ignored in this process (the checks read it).
    private(set) var startIgnored = 0
    static let startGuard: TimeInterval = 1
    /// How long has been recorded today across every session (w7), as the live session's engine last counted it.
    var recorded = RecordedToday(day: DateInterval(start: .distantPast, duration: 0), others: 0, mine: 0)
    /// *(w16)* Whole seconds the live session has recorded that its server has not acked yet (`noteBehind`). From
    /// `behindShownFrom` the state line says so (`12 S BEHIND`) in place of RECORDING, and keeps saying so until the
    /// server is caught up (`behindGoneAt` or less): a link hovering at 5 s never swaps the word every second.
    private(set) var behind = 0
    private(set) var behindShown = false
    static let behindShownFrom = 5
    static let behindGoneAt = 1

    func noteBehind(_ seconds: Int) {
        behind = seconds
        if seconds >= Self.behindShownFrom {
            behindShown = true
        } else if seconds <= Self.behindGoneAt {
            behindShown = false
        }
    }

    /// *(w16, F64)* The latest round trip: from when a line was said (its end, on the phone's clock) to when Atlas's
    /// line for it reached the phone, new at each arrival; nil before the session's first. `tripAt`: that arrival.
    private(set) var trip: TimeInterval?
    private(set) var tripAt: Date?
    /// *(w16, F64)* The readout is in the accent (`tripHotFrom` or more); it changes at most once a second
    /// (`tripHotHold`), so a burst of lines never flickers it.
    private(set) var tripHot = false
    private var tripHotSince = Date.distantPast
    private var tripHotWaiting = false
    static let tripHotFrom: TimeInterval = 5
    static let tripHotHold: TimeInterval = 1
    /// *(w16, F64)* A reading older than this is shown faded: it is not a live one.
    static let tripStaleAfter: TimeInterval = 30

    /// *(w16, F64)* A round trip just measured (nil: a new session, none yet).
    func noteTrip(_ seconds: TimeInterval?, at now: Date = Date()) {
        trip = seconds
        tripAt = seconds == nil ? nil : now
        if seconds == nil {
            tripHot = false
            tripHotSince = .distantPast
            return
        }
        settleTripHot(now)
    }

    private func settleTripHot(_ now: Date) {
        let hot = (trip ?? 0) >= Self.tripHotFrom
        guard hot != tripHot else { return }
        let wait = Self.tripHotHold - now.timeIntervalSince(tripHotSince)
        if wait <= 0 {
            tripHot = hot
            tripHotSince = now
            return
        }
        guard !tripHotWaiting else { return }
        tripHotWaiting = true
        Task { @MainActor [weak self] in
            try? await Task.sleep(for: .seconds(wait))
            guard let self else { return }
            self.tripHotWaiting = false
            self.settleTripHot(Date())
        }
    }
    var sessionID: String?
    var spend: Double = 0
    /// *(w20)* The session's spend as the server's `status` gives it (`spend` `{usd, usd_per_hour}`), nil while none
    /// has: the Mixer's foot.
    var serverSpend: ServerSpend?
    struct ServerSpend: Equatable {
        let usd: Double
        let perHour: Double
    }
    /// *(w20)* Whether the session's server takes the Mixer's own levers (its `status` carries `spend` only with
    /// FAMILIAR_MIXER on); nil before its first `status`.
    var mixerOnServer: Bool?
    /// *(D2)* Whether the session's server may speak through the phone (`status.speaker`): false hides the Mixer's
    /// Spoken lines; nil (before its first `status`, or a server that does not say) keeps it.
    var speakerOnServer: Bool?
    /// *(w20)* Who decides now, as the server's `status` says (`decide_by`), nil before one says.
    var decideBy: String?
    var lines: [TranscriptLine] = []
    var cards: [Card] = [] { didSet { noteStage() } }
    var proposals: [Proposal] = [] { didSet { noteStage() } }
    /// (w13) The card in view in the feed, by its key (this session's: its id; an earlier session's:
    /// `<session>/<id>`); nil is the listening page.
    var surfaced: String?
    var lastCardAt: Date?
    /// (w13) The day's earlier sessions, oldest first, and their cards, oldest first.
    var earlier: [EarlierSession] = []
    var earlierCards: [String: [Card]] = [:]
    /// *(d3; Astra on a1ea8994, item 1)* The `strike` events this session's copy has taken, by id, and each earlier
    /// session's, kept with its feed (`FeedFile.struck`): every resume sends a session's strike events again, and one
    /// taken already changes nothing, so it never takes what came after it (a MORE he asked again on a card it kept).
    var struckEvents: Set<String> = []
    var earlierStruck: [String: Set<String>] = [:]
    /// (w13) The cards he closed (✕), by key: out of the feed, kept in the session's records.
    var closed: Set<String> = []
    /// (w13) The card just closed, while UNDO shows.
    var undo: String?
    /// (w13) Cards that came while he had moved back (`↑ 2 NEW`).
    var missed = 0 {
        didSet { if missed == 0 { countedPending = [] } }   // (F60, J5) none counted: no pending card either
    }
    /// (w13, F60, J5) The pending cards LATEST counts: `arrive` counted them (they came while he was moved back), or his
    /// chat went in under them (`ask`). Only these take one off it when they go; one that came into view never added.
    @ObservationIgnored private var countedPending: Set<String> = []
    /// (w13) When the feed last moved a card into view by itself: taps on the stage's cards wait `feedGuard` after.
    var feedMovedAt: Date?
    /// (w13) The cards the feed's move at `at` left where they were (a card replaced lower moves only those under it);
    /// for any other move, every card moved.
    @ObservationIgnored private var feedStill: (at: Date, keys: Set<String>)?
    /// (w13) Each card's conversation and MORE, by key.
    var threads: [String: ChatThread] = [:]
    var mores: [String: MoreState] = [:]
    /// (w13) The page open over the whole screen: a card's key, or `Self.newChat` for a conversation of its own.
    var page: String?
    static let newChat = "new"
    /// (w13) What the Menu's sheet over the whole screen shows: the Menu, or the Transcript or Tech it opens. A page
    /// closes it. *(w16)* `schedule`: the Schedule, in the same sheet (live, and from the start screen's Menu).
    /// *(w18)* `newCards`: NEW CARDS' settings (Vibrate, How many, *(w19)* Deeper cards), in the Menu's place.
    /// *(w20)* `mixer`: the Mixer, in the Menu's place.
    /// *(w21)* `people`: everyone met and everyone noted, in the same sheet (live, and from the start screen's Menu).
    var drawer: Drawer?
    /// *(w22 D3)* `feedback`: FEEDBACK, in the same sheet (live, and from the start screen's Menu).
    enum Drawer { case menu, transcript, tech, schedule, newCards, mixer, people, feedback, chat }
    /// (w13) When the Menu's sheet was last closed by hand (its ✕ CLOSE or a drag up, noted by `MenuSheet` on the live
    /// screen and the start screen alike): the menu key, where ✕ CLOSE was, takes no tap for `SheetMotion.closeGuard`
    /// after it, so a double tap on ✕ CLOSE does not open the Menu again.
    @ObservationIgnored var menuClosedAt = Date.distantPast
    /// *(w16)* The conference's programme kept on the phone, and the Schedule screen's own state.
    let schedule: ScheduleStore
    let scheduleView = ScheduleScreen()
    /// *(w16)* His picks, for the Schedule's My day boxes (`GET` and `POST /myday`), kept on the phone.
    let myDay: MyDayStore
    /// *(w21)* His notes on people, kept on the phone until the server has them, and the people met or noted.
    let notes: NoteStore
    /// *(w22 D3)* What he sent by a FEEDBACK key, kept on the phone until the server has logged it.
    let captainBox: FeedbackStore
    /// *(w22 CH)* The free chat with the agent, kept on the phone.
    let chat: ChatStore
    /// *(w21)* The NOTE field open over everything: whose, and the words it opened with.
    var noteTarget: NoteTarget?
    struct NoteTarget: Equatable {
        let slug: String
        let name: String
        var text = ""
        /// The last SAVE could not be written (the phone's storage full): the field stays open and says so.
        var failed = false
    }
    /// *(w21)* The person whose page is open over the People screen, by slug.
    var peoplePage: String?
    /// (w13) What he typed on a page and did not send, by key (`newChat` for the listening page's), until it is sent
    /// or the session ends.
    var drafts: [String: String] = [:]
    /// *(w22 D3)* The pages (by draft key) whose box has FEEDBACK on: where a draft is going is kept with it.
    var draftsForCaptain: Set<String> = []
    /// (w13) When this session began, for the line between it and the day's earlier sessions.
    var sessionBegan: Date?
    /// Person cards' photos, by card id.
    var photos: [String: CardPhoto] = [:]
    var ending = false
    var problem: String?
    /// *(w17)* The words of this server's refusal of a start while another phone records (`PhoneBusy`), until a start
    /// to it is answered: a strip at the live screen's foot, over any card.
    private(set) var phoneBusyWords: String?
    @ObservationIgnored private var phoneBusyObserver: NSObjectProtocol?
    /// The feedback item Atin gave each card, proposal or spoken line, by id.
    var feedback: [String: Feedback] = [:]
    /// (w7) Where each one's feedback stands: choosing (a side alone, waiting for why), on its way, sent, or refused.
    var sends: [String: FeedbackSend] = [:]
    /// (w7) Dossier openings fetched from the server, by person slug.
    var dossiers: [String: DossierState] = [:]
    /// The listener's requests this session (PROTOCOL.md `listener`), newest first.
    var requests: [ListenerRequest] = []
    /// (w14) The sheet that shows his contact card as a code (*(w13 My Card)* with Signal, X and Email under it).
    let leave = LeaveModel()
    /// *(w22 C2)* Conversation mode: a guest talks with the agent through this phone and reads its answers.
    let converse = Converse()
    /// The last messages from the server, newest first, for the technical view.
    var rawEvents: [RawEvent] = []
    /// *(w14)* The room's energy: the newest reading of this session by `emitted_at` (a producer that returns is sent
    /// the newest reading and his answer to it before its `status`), whether the server reads energy for the session
    /// (`status.energy`; a server without readings sends no field), and the answer given to each reading, by its id:
    /// his tap, or the server's `energy_feedback` event (sent again on return, so an answered reading takes no other).
    var energy: EnergyReading?
    var energyState: EnergyState = .unavailable
    var energyAnswers: [String: String] = [:]
    /// *(w14)* His setting for the readings, kept on the phone (on unless he turned it off): every `start` carries it,
    /// and the switch in Tech changes it.
    private(set) var energyWanted: Bool
    private static let energyKey = "familiar.energy"
    /// *(w14)* Each answer's ref, to the reading it answers, until the server takes or refuses it.
    @ObservationIgnored private var energyRefs: [String: String] = [:]
    /// *(w14)* When the switch last went to the session, so a status that still disagrees sends it again only after
    /// `energySwitchAgain`.
    @ObservationIgnored private var energySwitchSent: Date?
    private static let energySwitchAgain: TimeInterval = 5
    /// Where the phone's own words stand (the technical view says it; the live screen never shows an error for it).
    var wordsStatus: WordsStatus = .starting
    /// The phone's own words (w6), display only, less what Atlas's lines have covered.
    private var words = WordsOnScreen()
    /// The recognizer run whose words show; reports from any other are from before an off, an end or a restart.
    private var wordsRun: Int?
    /// Why the device's model could not be fetched at launch, if it could not.
    private var wordsProblem: String?
    /// Clears the words `wordsLinger` after the last result unless a newer one came.
    private var wordsExpiry: Task<Void, Never>?
    /// Words leave this long after the last result if no line of Atlas's took their place first: speech the server
    /// never transcribes (noise, crosstalk) or a run cut short never lingers.
    static let wordsLinger: Duration = .seconds(10)

    private var engine: SessionEngine?
    /// *(w10)* Ended sessions still finishing (each on its own engine and recording, unseen): their server has not
    /// confirmed the end yet. They never hold up a new Start.
    private(set) var finishing: [SessionEngine] = []
    /// *(w10)* Time from iOS to finish an end after the app leaves the screen (nil: none asked for, as in probes).
    private let background: BackgroundTime?
    /// Whether `launched()` has run in this process.
    private var didLaunch = false
    /// The server the session belongs to: a person card's `photo_url` is loaded from its origin.
    private var server: URL

    /// The session's server as the technical view names it: host and port.
    var serverName: String {
        guard let host = server.host() else { return server.absoluteString }
        return server.port.map { "\(host):\($0)" } ?? host
    }

    private var reported: Set<String> = []
    private var voiced: Set<String> = []
    /// (w13) Each card as it came, JSON, by this session's id and by earlier session, for the day's feed on disk.
    @ObservationIgnored private var raw: [String: String] = [:]
    @ObservationIgnored private var earlierRaw: [String: [String: String]] = [:]
    /// (w13) This session's cards that another took the place of (`card.replaces`), to the id of the one that did: a
    /// replaced card the server sends again is dropped, and the answer to a rating sent with its id finds the card in
    /// its place.
    @ObservationIgnored private var replaced: [String: String] = [:]
    /// (w13) A card held back while he chooses a reason for the card it takes the place of, by that card's id: it takes
    /// the place when his choice settles (PROTOCOL.md: a card arriving then moves nothing).
    @ObservationIgnored private var held: [String: Card] = [:]
    /// (w13) When a card took the place of the one whose page is open: its rating keys wait `feedGuard` after.
    @ObservationIgnored var pageChangedAt: Date?
    /// (w13) Which card each question (`say` ref) was asked on, by key.
    @ObservationIgnored var asked: [String: String] = [:]
    /// (w13) The questions on their way, oldest first, until an answer, a notice or an `error` with the ref settles
    /// each, or the screen gives up on it (`chatWait`, End). Kept with this session's feed and sent again by the engine
    /// on every new link with the same ref, after a relaunch too.
    private(set) var asking: [Asking] = []
    /// (w13) Wakes when the first question's time is up.
    @ObservationIgnored private var askClock: Task<Void, Never>?
    /// (w13) Cards whole on screen since the feed last rested: read once they are no longer the card in view.
    @ObservationIgnored private var wholeSeen: Set<String> = []
    /// (w13) Cards whole on screen whose `rendered` waits for their photo.
    @ObservationIgnored private var renderWhenDrawn: Set<String> = []
    /// (w13) Conversations of his own begun on the listening page.
    @ObservationIgnored private var ownCount = 0
    /// How many of this session's cards there were when CHAT opened an empty page: his own card goes right above
    /// them, where the listening page was, so a card that came while the page was open stays newer and counted.
    @ObservationIgnored private var newChatBase: Int?
    /// *(w16)* The page that opens with the keyboard down, once: the conversation a line from a person's page on the
    /// Schedule opened (`askAbout`). CHAT's own SEND keeps its page and so its keyboard down; this page is a new one.
    @ObservationIgnored var quietPage: String?
    /// (w16) The app has been in the background since it was last at the front.
    @ObservationIgnored private var wasAway = false
    private var rawCount = 0
    /// Counts sessions on this screen: a timer or receipt from an earlier session never touches a later one.
    private var epoch = 0
    /// The modes this phone asked for that the server has not reported, in tap order, each with its time: a report
    /// confirms them as the engine does (`SessionEngine.confirmed`: *(w16)* by `status.mode_at` when the server names
    /// it, else the oldest when its mode matches); any other report is from before the taps, and changes nothing while
    /// a tap waits.
    private var awaitingModes: [SessionEngine.ModeTap] = []
    /// *(w16, talk signal)* The time of his newest mode tap on this screen. The next tap's is after it
    /// (`LocalSession.modeTime`), so each tap has one time, born here, that the kept tap and the wire carry unmoved:
    /// what the screen waits by is what the server names (the verifier of f2b92d12, item 25).
    @ObservationIgnored private var lastModeTap: Date?
    /// *(w16, talk signal)* The server confirms mode taps by their time: its last `status` had `mode_at`.
    @ObservationIgnored private var confirmsByTap = false
    /// After a `resumed`: the open proposals the server re-sends, until its `status` marks the end of the catch-up.
    private var catchingUp: Set<String>?
    @ObservationIgnored private lazy var voice = Voice(silent: config.silentSpeech)
    @ObservationIgnored private var recordersObserver: NSObjectProtocol?
    @ObservationIgnored private var ratingsObserver: NSObjectProtocol?
    /// Counts the start guards set: only the newest one's timer arms Start again.
    @ObservationIgnored private var guards = 0

    // (w15) The conference's rules.
    /// This session's ask cards so far (their ids are `ask1`, `ask2`, ...).
    @ObservationIgnored private var askCount = 0
    /// The strong haptics an ask's arrival asked for (the probes read it; iOS plays them only in the foreground).
    private(set) var askBuzzes = 0
    /// *(w18)* The new cards' buzzes (`CardBuzz`): how many went in this process (the probes read it), the spacing
    /// between them, and the vibrate (a probe may stand in for it).
    @ObservationIgnored private(set) var cardBuzzes = 0
    @ObservationIgnored var cardBuzz = CardBuzz()
    @ObservationIgnored var vibrate: () -> Void = CardBuzz.vibrate
    /// *(w22)* The last HIGHLIGHT press while the key reads KEPT, and the press's light haptic (a probe may stand in).
    private(set) var lastHighlight: Highlight.Press?
    @ObservationIgnored var highlightHaptic: @MainActor () -> Void = Highlight.tapLightly
    /// *(w18)* Between a `started` or `resumed` and its `status`: what comes is the server's catch-up for a phone that
    /// attached (the cards held for it), never a buzz.
    @ObservationIgnored private var replaying = false
    /// *(w18)* His last tap on the talk key, and when a card's page last closed (the key sits under its bar's right
    /// end, as under the Menu's).
    @ObservationIgnored private var talkTappedAt = Date.distantPast
    @ObservationIgnored var pageClosedAt = Date.distantPast
    /// *(w22 T2)* When the room last changed the mode on this screen: the talk key changed face with no tap of his.
    @ObservationIgnored private var roomMovedModeAt = Date.distantPast
    /// *(w15, the Familiar Captain, Dec 3, 9:52 AM)* The ask cards' notifications (`AskNotifications`, made at launch
    /// unless FAMILIAR_NOTIFY is off; nil under the UI checks and in the probes unless one is given).
    @ObservationIgnored var alerts: AskAlerts?
    /// *(battery warning)* The phone's battery as `BatteryWarning` reads it (probes stand in), and what this session
    /// has told him of it.
    @ObservationIgnored var battery: @MainActor () -> (level: Float, charging: Bool) = { BatteryWarning.now() }
    @ObservationIgnored private var batteryWarning = BatteryWarning()
    /// This session's notifications' scope: an answer on another's does nothing.
    @ObservationIgnored private(set) var alertScope = String(UUID().uuidString.prefix(8))
    /// At a Start while notifications were never asked about: the one line of why, after the badges' gate.
    var notifyGate = false
    /// Off the record because a speaker asked for no AIs (nil on the record, or off by his own tap).
    var noAIs: NoAIsLeave?
    /// His tap back on (BACK ON THE RECORD, or the record key) before the talk's scheduled end asks first, in the band
    /// (a page or a drawer over it closes first).
    var askingBack = false
    /// The badges' gate covers the live screen until one tap (the day's first Start).
    var badgeGate = false

    init(config: LaunchConfig, background: BackgroundTime? = nil) {
        self.config = config
        self.background = background
        self.server = config.server
        let settings = Settings(config: config)
        self.settings = settings
        self.wordsStatus = config.words == .off ? .off : settings.words == .off ? .offInMenu : .starting
        self.realm = config.realm ?? .personal
        self.mode = settings.mode
        self.agent = settings.agent
        self.energyWanted = UserDefaults.standard.object(forKey: Self.energyKey) as? Bool ?? true
        // (w16) The programme on disk is read now, before any network: offline after a relaunch it is all there is.
        self.schedule = ScheduleStore()
        // (w16) His picks too, from disk: a tap made offline before a relaunch is still there and still goes.
        self.myDay = MyDayStore()
        // (w21) His notes too: one saved offline before a relaunch is still on its cards and still goes.
        self.notes = NoteStore()
        // (w22 D3) And his feedback items waiting.
        self.captainBox = FeedbackStore()
        // (w22 CH) And the free chat.
        self.chat = ChatStore()
        TalkClock.set(config.clock)
        switch config.input {
        case .file(let url): inputName = "file:" + url.lastPathComponent
        case .microphone: inputName = AudioCapture.microphoneName()
        }
        recordersObserver = NotificationCenter.default.addObserver(forName: Recorders.changed, object: nil,
                                                                   queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.countRecorders() }
        }
        phoneBusyObserver = NotificationCenter.default.addObserver(forName: PhoneBusy.changed, object: nil,
                                                                   queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.followPhoneBusy() }
        }
        ratingsObserver = NotificationCenter.default.addObserver(forName: LocalSession.ratingSettled, object: nil,
                                                                 queue: .main) { [weak self] note in
            guard let ref = note.userInfo?["ref"] as? String else { return }
            let sent = note.userInfo?["sent"] as? Bool ?? false
            let why = note.userInfo?["why"] as? String
            MainActor.assumeIsolated { self?.ratingSettled(ref, sent: sent, why: why) }
        }
        schedule.changed = { [weak self] in
            guard let self else { return }
            self.scheduleView.arrived(self.schedule.programme, now: TalkClock.now())
        }
        // (w16) His picks come first in the list, read only when it is drawn.
        scheduleView.picked = { [weak self] in self?.myDay.picked ?? [] }
        // (w16) And whether the rows draw their boxes: the column held while it is open.
        scheduleView.boxes = { [weak self] in self?.myDay.boxes ?? false }
        captainBox.confirmed = { [weak self] data in self?.feedbackNoted(data) }   // (w22 D3)
    }

    // MARK: (w22 CH) the free chat

    /// His words to the agent in the free chat (`POST /chat`), apart from the room and any session. False when nothing
    /// went (no words, or an answer is still awaited).
    @discardableResult
    func sendChat(_ text: String) -> Bool {
        chat.send(text, agent: agent, url: originURL("/chat"))
    }

    /// TRY AGAIN on a chat turn that got no answer.
    func retryChat() {
        chat.retry(agent: agent, url: originURL("/chat"))
    }

    // MARK: (w22 D3) feedback

    /// A line sent by a FEEDBACK key (the Menu's, or a card page's with that card): written on the phone and sent on a
    /// link of its own, so it goes on the record or off, with a session or none. `key`: the page's, which names an
    /// earlier session's card. The item's ref; nil when nothing was kept (no words, or the phone could not write it).
    @discardableResult
    func sendFeedback(_ text: String, about card: Card? = nil, on key: String? = nil) -> String? {
        let earlier = key.flatMap(Self.split)?.0
        return captainBox.save(text: text, about: card?.about, session: earlier ?? (screen == .live ? sessionID : nil),
                               server: server)?.ref
    }

    /// The server's "Noted for the Captain" card for such a line, which comes on that link: into the live session's
    /// feed, with no buzz (he has just sent it, or it went while the phone was in his pocket). With no session on screen
    /// the FEEDBACK sheet says it.
    private func feedbackNoted(_ data: Data) {
        guard screen == .live, !ending,
              let msg = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let id = msg["id"] as? String, !cards.contains(where: { $0.id == id }),
              let card = card(from: msg) else { return }
        raw[id] = String(decoding: data, as: UTF8.self)
        arrive(card)
    }

    // MARK: (w16) the Schedule

    /// Asks the server for the programme (`GET /schedule` on the origin of the session's server, the launch's with no
    /// session), with the version held: at launch, on each link that comes up, at the front, on a `status` that names
    /// another version.
    func fetchSchedule(_ why: String) {
        schedule.refresh(from: originURL("/schedule"), why: why)
    }

    /// The Schedule from a Menu: on today, at its resting place. *(w16)* With no programme held it asks for one (Merge's
    /// verifier, note 16), so the empty state does not wait for the next front or link; what comes is drawn.
    func openSchedule() {
        scheduleView.open(schedule.programme, now: TalkClock.now())
        drawer = .schedule
        if schedule.programme == nil { fetchSchedule("open") }
        syncMyDay("open")
    }

    /// (w16) His day (`/myday` on the same origin as `GET /schedule`, with or without a session): what waits is sent,
    /// else it is read. At launch and the front, on each link that comes up, when the Schedule opens.
    func syncMyDay(_ why: String) {
        myDay.sync(from: originURL("/myday"), why: why)
    }

    /// (w16) A tap on a row's My day box: the screen changes at once, and the change goes now and until the server
    /// has it. A pick empties every pick of the programme held that overlaps it.
    func tapMyDay(_ id: String) {
        myDay.tap(id, in: schedule.programme ?? scheduleView.drawn, from: originURL("/myday"))
    }

    /// A speaker's page over the Schedule, from the programme alone; their photo and dossier are asked for as a
    /// card's page asks (offline, the page shows without them).
    func openProgrammePerson(_ slug: String) {
        guard let card = programmeCard(slug) else { return }
        scheduleView.page = slug
        if photos[card.id] == nil { loadPhoto(card, key: card.id) }
        loadDossier(slug)
    }

    /// A speaker of the programme as a person card, for their page (`CardPage` with the card given); nil for a slug
    /// the programme has no speaker for.
    func programmeCard(_ slug: String) -> Card? {
        // Of the programme drawn first (its rows offered the name), then the newest: a programme that arrives without
        // that speaker must not leave an open page drawing nothing.
        guard let speaker = scheduleView.drawn?.speaker(slug) ?? schedule.programme?.speaker(slug) else { return nil }
        return Card(id: "schedule.\(slug)", kind: "person", text: "", emittedAt: .distantPast, person: speaker.card,
                    photoURL: speaker.photoURL.flatMap(originURL))
    }

    // MARK: (w21) notes on people

    /// NOTE on a person's card: the field opens over everything, with `prefill` (a CHAT note's words on a card offered
    /// to pick) in it.
    func openNote(_ person: Person, prefill: String = "") {
        noteTarget = NoteTarget(slug: person.slug, name: person.name, text: prefill)
    }

    /// SAVE: the note is kept on the phone, on their cards at once, and goes (`NoteStore`). False, and the field stays,
    /// when there are no words.
    @discardableResult
    func saveNote(_ text: String) -> Bool {
        guard let target = noteTarget else { return false }
        guard notes.save(slug: target.slug, name: target.name, text: text, server: server) != nil else {
            if notes.writeFailed { noteTarget?.failed = true }
            return false
        }
        noteTarget = nil
        return true
    }

    func cancelNote() { noteTarget = nil }

    /// A person's notes as their cards show them, newest first (the card's own, the newest known, his on the phone).
    func notesShown(_ person: Person) -> [PersonNote] {
        notes.notes(for: person.slug, card: person.notes)
    }

    /// How many notes there are on them in all.
    func notesCount(_ person: Person) -> Int {
        notes.count(for: person.slug, card: person.notesCount)
    }

    /// MORE under a card's notes: every note on them (`GET /people/<slug>/notes`).
    func readAllNotes(_ slug: String) {
        guard let path = slug.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) else { return }
        notes.readAll(slug, from: originURL("/people/\(path)/notes"))
    }

    /// The Menu's People: everyone met and everyone noted (`GET /people`, the phone's own list meanwhile).
    func openPeople() {
        peoplePage = nil
        drawer = .people
        notes.readPeople(originURL("/people"))
        loadResearch()
    }

    /// *(Dec 6)* ALL RESEARCH: the whole people file (`GET /people/all`), read once a process; the Menu's People row
    /// asks as it appears, so its value and the list are there by the time he taps.
    func loadResearch() {
        notes.readResearch(originURL("/people/all"))
    }

    /// A person's page over the People screen; their photo and dossier are asked for as a card's page asks.
    func openPeoplePerson(_ slug: String) {
        guard let card = peopleCard(slug) else { return }
        peoplePage = slug
        if photos[card.id] == nil { loadPhoto(card, key: card.id) }
        loadDossier(slug)
    }

    /// A person of the People screen as a person card, for their page: the card the phone last saw of them, else
    /// their name and line alone.
    func peopleCard(_ slug: String) -> Card? {
        let known = notes.known[slug] ?? notes.people.first(where: { $0.slug == slug })
        let found = notes.researched(slug)   // (Dec 6) the people file's own entry, when ALL RESEARCH has it
        guard known != nil || found != nil else { return nil }
        let raw = (known?.person ?? found?.person).flatMap { try? JSONSerialization.jsonObject(with: $0) }
        let person = Self.person(raw) ?? Person(slug: slug, name: known?.name ?? found?.name ?? slug,
                                               oneLine: known?.oneLine ?? found?.oneLine ?? "", lookFor: "",
                                               openers: [], photo: nil)
        return Card(id: "people.\(slug)", kind: "person", text: "", emittedAt: known?.metAt ?? .distantPast,
                    person: person, photoURL: (known?.photoURL ?? found?.photoURL).flatMap(originURL))
    }

    /// The Menu's Schedule row's value (never blank).
    var scheduleDoor: String {
        ScheduleBoard.door(schedule.programme, now: TalkClock.now(), zone: schedule.programme?.timeZone ?? .current)
    }

    /// (w16) The app went to the background (Control Center or an alert over it only make it inactive): an open
    /// Schedule is drawn again when it is back, and only then. *(w22 C2)* A conversation ends (`converse` off): a
    /// guest reads the answers on the screen, so one in a pocket is over, and the room's speech never becomes its turns.
    func backgrounded() {
        wasAway = true
        converse.end()
    }

    /// At launch: FAMILIAR_RESET, then sessions ended but not confirmed (each finishes in the background, w10), then
    /// a session the app was killed in while it recorded (*(w12)* shown with RESUME and END; the input never opens by
    /// itself), else FAMILIAR_AUTOSTART. Once per process:
    /// the root view's `.task` runs again when iOS rebuilds the app's window (a scene reconnected after the
    /// background), and a second run would resume the live session under a second engine on the same recording.
    func launched() {
        guard !didLaunch else { return }
        didLaunch = true
        LocalSession.keepRootOutOfBackup()   // the data folder never goes to iCloud Backup
        defer { LocalSession.keepRootOutOfBackup() }   // and again once FAMILIAR_RESET has done its work
        if config.reset {
            LocalSession.forgetAcked()
            BadgeDay.forget()   // (w15) a check's fresh start: the day's badges not yet confirmed
            // Settings too (FAMILIAR_RESET): a check starts with the energy readings on, as a new phone does.
            UserDefaults.standard.removeObject(forKey: Self.energyKey)
            energyWanted = true
            notes.forget()      // (w21) his notes on the phone and the people it knows, drafts included
            captainBox.forget()   // (w22 D3)
        }
        // The day's time is right from the first frame; the engine's counts take over from its start.
        if let day = Calendar.current.dateInterval(of: .day, for: Date()) {
            recorded = RecordedToday(day: day, others: LocalSession.recorded(in: day), mine: 0)
        }
        prepareWords()
        // (w13) A pending folder holding only a feed (an older build's write in the naming's gap) goes.
        LocalSession.dropOrphans()
        // (w12) A recording an engine in this process already holds is never taken up by a second one.
        for ended in LocalSession.ended() where Recorders.shared.holder(of: ended.recordingKey) == nil {
            finishEnded(ended)
        }
        if let open = LocalSession.unfinished() {
            if Recorders.shared.holder(of: open.recordingKey) == nil { showLeftOpen(open) }
        } else {
            // (F1, the verifier of train 112) No session left open: an earlier process's dead man (rungs still pending,
            // or shown) is no news on the start screen, so it goes. One left open keeps it until RESUME or END.
            alerts?.disarmDeadMan()
            if config.autostart { startSession() }
        }
        foregrounded()
    }

    /// The launch's config with the energy setting as it is now (w14): a session's `start` carries it.
    private var engineConfig: LaunchConfig {
        var launch = config
        launch.energy = energyWanted
        return launch
    }

    // MARK: actions

    /// *(w12)* The launch found `open`: its screen, with nothing opened (no engine, no input, no link).
    private func showLeftOpen(_ open: LocalSession) {
        let rate = AudioCapture.sampleRate
        leftOpen = LeftOpen(session: open, began: Clock.parse(open.meta.started_at),
                            recorded: Double(open.samplesWritten) / rate,
                            unsent: Double(open.samplesWritten - min(open.samplesAcked, open.samplesWritten)) / rate)
        screen = .leftOpen
    }

    /// *(w12)* RESUME: the session goes on as it was (the same recording and server session), and the input opens now.
    func resumeLeftOpen() {
        guard let open = leftOpen?.session, engine == nil else { return }
        leftOpen = nil
        resume(open)
    }

    /// *(w12)* END: the End is kept on disk at what the recording holds, and the session finishes in the background like
    /// any ended one (the rest of its audio, then `stop`); its input is never opened. Start is held as after any End.
    func endLeftOpen() {
        guard let open = leftOpen?.session else { return }
        leftOpen = nil
        open.markEnd(at: open.samplesWritten)
        if Recorders.shared.holder(of: open.recordingKey) == nil { finishEnded(open) }
        leaveForStart()
    }

    /// An ended session finishes in the background on an engine of its own, with (w13) the ratings its feed still has
    /// on their way: they go again with their refs from that session, and never from another.
    private func finishEnded(_ local: LocalSession) {
        let engine = SessionEngine(config: engineConfig, resuming: local, model: nil)
        engine.strikes(to: self)   // (d3; Astra on 9ea22921, item 5) a strike sent again on its resume strikes its copy
        for rating in LocalSession.ratingsOnTheirWay(in: local.id) { engine.react(rating) }
        finishInBackground(engine, start: true)
    }

    /// The start screen's Start: ignored for `startGuard` after a session leaves the screen.
    func tapStart() {
        guard startArmed else {
            startIgnored += 1
            return
        }
        startSession()
    }

    func startSession() {
        guard engine == nil else { return }
        // (w12) Never two live recorders: one still taking audio ends first, and finishes unseen like any ended one.
        endUnseen()
        resetSessionState()
        began = Date()
        // A Start opens the launch realm and (w13) its mode (*(w20)* casual, or FAMILIAR_MODE's), whatever an earlier
        // session (a resumed one, a viewer's switch) left.
        realm = config.realm ?? .personal
        mode = settings.mode
        startedTalk = nil
        var launch = engineConfig
        launch.agent = agent.rawValue
        server = config.server
        PhoneBusy.shared.clear(server)   // (w17) a Start anew: a refusal shows again if this start is refused
        followPhoneBusy()
        sessionBegan = Date()
        // (w13) The day's earlier sessions' cards stay in the feed, the newest in view under the line between them.
        loadEarlier(except: nil)
        surfaced = feed.first?.key
        let engine = SessionEngine(config: launch, realm: realm, mode: mode, model: self)
        self.engine = engine
        if settings.words == .off { engine.setWords(on: false) }
        sendPrefs(engine)   // (w18, w19) sent on each link
        inputName = engine.inputName
        screen = realm == .company ? .consent : .live
        badgeGate = config.badge && !BadgeDay.confirmedToday
        // (w15, 9:52 AM) Notifications never asked about: one line of why at this Start, after the badges' gate.
        alerts?.whenUndetermined { [weak self] in
            guard let self, self.screen == .live, !self.ending, self.engine != nil else { return }
            self.notifyGate = true
        }
        engine.start()
        alerts?.armDeadMan()   // (F6) as it starts: an input that never delivers audio still gets the notice
        updateIdle()
        // (battery warning) A Start at 10% or lower and not charging says so at once; each Start begins anew.
        batteryWarning = BatteryWarning()
        checkBattery()
    }

    /// *(battery warning)* The battery read once while a session is live (at its Start, and with the input's audio at
    /// most once every `DeadMan.every`, the screen locked included): at 10% and again at 5%, not charging, one notice.
    private func checkBattery() {
        guard engine != nil, !ending else { return }
        let now = battery()
        guard let percent = batteryWarning.reading(level: now.level, charging: now.charging) else { return }
        alerts?.postBattery(percent: percent)
    }

    private func resume(_ local: LocalSession) {
        resetSessionState()
        realm = Realm(rawValue: local.meta.realm) ?? .personal
        agent = local.meta.agent.flatMap(Agent.init(rawValue:)) ?? .gregorovich
        // The screen is as Atin left it, his unconfirmed taps included: a saved End, his mode, his gates.
        mode = local.modeNow
        startedTalk = local.startedTalk   // (w16) offline too, the talk he started is still his END
        startedFrom = local.startedFrom
        oneEnd = local.oneEnd
        awaitingModes = local.intents.filter { $0.type == "mode" }
            .map { SessionEngine.ModeTap(mode: $0.mode ?? "", at: $0.tapped_at) }
        lastModeTap = awaitingModes.compactMap { Clock.parse($0.at) }.max()   // (w16) his next tap is after these
        ending = local.endSample != nil
        sessionID = local.id
        startedAt = Clock.parse(local.meta.started_at)
        began = startedAt
        // The gates are as the app left them: a session still waiting for consent records nothing, one that was off
        // the record stays off.
        // An unknown gate (a session saved before gates were kept) shows Off until the server settles it. His newest
        // unconfirmed off or on is the gate shown.
        let off = local.pendingOut ?? local.offRecord
        onRecord = !off
        offSince = nil   // when it went off is not kept, so no duration is shown until a new switch
        if off, let leave = local.meta.no_ais { setNoAIs(leave) }   // (w15) why, as it was
        lines = LocalSession.lines(of: local.id)
        if let newest = lines.max(by: { $0.audioEnd < $1.audioEnd }) {
            words.cover(newest.text, until: newest.audioEnd)
        }
        reported = Set(lines.map(\.id))
        server = local.serverURL ?? config.server
        followPhoneBusy()
        sessionBegan = startedAt
        // (w13) Its cards as he left them, before the link: a card the server sends again is dropped by its id. The
        // newest is in view.
        // (w13) The questions on their way when the app went wait again, and go again with their refs.
        let kept = LocalSession.feed(of: local.id).asking ?? []
        let keeping = Set(kept.map(\.ref))
        loadEarlier(except: local.id, keeping: keeping)
        loadOwn(local.id, keeping: keeping)
        // (w16, CO5) When he pressed SAY IT, so a `speak` that comes now for a press long ago is still not said.
        pressedAt = (LocalSession.feed(of: local.id).pressed ?? [:]).mapValues { Date(timeIntervalSince1970: $0) }
        asking = kept.map { Asking(ref: $0.ref, key: $0.key, at: $0.at, say: $0.say) }
        for ask in asking {
            asked[ask.ref] = ask.key
            syncWait(ask.key)
        }
        // (w15) an ask left unanswered when it went off is closed, as at the time. After the questions on their way
        // are back (the Merge Captain, Dec 3, 2:14 PM): its save is the feed whole, and a crash before the next save
        // must not lose them. It touches only the ask cards, never `asking`.
        if off { dropAsks() }
        surfaced = feed.first?.key
        recorded.session = local.recordedInAll   // (w16, F65) its time goes on from where it stood, from the first frame
        let engine = SessionEngine(config: engineConfig, resuming: local, model: self)
        self.engine = engine
        if settings.words == .off { engine.setWords(on: false) }
        sendPrefs(engine)   // (w18, w19) sent on each link
        inputName = engine.inputName
        screen = local.consented ? .live : .consent
        for ask in asking { engine.say(ask.say, ref: ask.ref) }
        engine.start()
        if !ending { alerts?.armDeadMan() }   // (F6) as for a Start; an ended one finishing listens to nothing
        // Feedback that was on its way when the app went: it goes again with its ref, recorded once. (w13) This
        // session's only: an earlier session's goes with its own engine (`finishEnded`), never through this one.
        for (id, send) in sends where send.state == .sending && !isEarlier(id) {
            engine.react(["type": "react", "id": send.target.isEmpty ? id : send.target, "verdict": send.verdict.rawValue,
                          "via": "phone", "ref": send.ref])
        }
        updateIdle()
    }

    func confirmConsent(note: String? = nil) {
        engine?.consent(note: note)
        screen = .live
    }

    func toggleRecord() {
        guard !ending else { return }   // (w10) the moment after End: the ended session takes no more taps
        // (w15) Never locked: off for a speaker's request, the key is BACK ON THE RECORD's (it may ask first).
        if !onRecord, noAIs != nil {
            backTapped()
            return
        }
        setRecord(!onRecord)
    }

    /// His one-tap switch. *(w15)* `reason`: off for a speaker's request (his LEAVE on an ask card), sent and kept with
    /// the tap; with none, off is his own pause.
    private func setRecord(_ on: Bool, reason: NoAIsLeave? = nil) {
        guard on != onRecord else { return }
        onRecord = on
        offSince = onRecord ? nil : Date()
        if !onRecord {
            silence()
            dropWords("off the record")
            unpendAll("off the record")                  // (F60, J3)
            dropAsks()                                   // (w15) an ask he has not answered closes, nothing sent
        }
        setNoAIs(on ? nil : reason)                      // (w15) on, or off by his own tap: no speaker's reason
        engine?.setOnRecord(onRecord, reason: on ? nil : reason)
        if onRecord { recordBack() } else { refreshWaits() }
        updateIdle()
    }

    // MARK: (w15) the conference's rules

    /// *(Atin, Dec 3, 9:16 AM: "I'd rather those sorts of state change actions require user interface on a card")* A
    /// request for no AIs: heard in the phone's own words (the engine's watch, `by` phone, offline too) or a server's
    /// `no_ais_ask` event (`server`, `schedule`). On the record and not ending, one card of the phone's own comes into
    /// the feed as any card does, asking him to LEAVE or STAY, with a strong haptic. *(the Merge Captain's review of
    /// 49b7993, R6 and R7)* One request, one card: an ask that is the same request as one this session already raised
    /// (open, answered or closed; `NoAIsAsk.isSameRequest`: by when it was made, not when it arrived, or for the
    /// schedule by its talk) raises no card, haptic or notification, as the server's replay to a phone that resumes
    /// and the backlog's own reading of a request he answered. Nothing else changes: still on the record, still
    /// recording.
    func noAIsAsked(_ ask: NoAIsAsk) {
        guard onRecord, !ending, screen == .live else { return }
        if cards.contains(where: { $0.ask.map(ask.isSameRequest(as:)) ?? false }) { return }
        let now = Date()
        var id: String
        repeat {
            askCount += 1
            id = NoAIsAsk.idPrefix + String(askCount)
        } while cards.contains(where: { $0.id == id })
        var card = Card(id: id, kind: NoAIsAsk.kind, text: ask.text, emittedAt: now, person: nil, photoURL: nil)
        card.ask = ask
        raw[id] = Self.encode(ask.message(id: id, emittedAt: now))
        arrive(card)
        buzz()
        alerts?.post(ask, key: id, scope: alertScope)    // (w15, 9:52 AM) its notification, LEAVE its one action
    }

    /// LEAVE: his one-tap off the record, with the reason (`ai_out` `reason` no_ais and the ask's `by`, `heard`, `at`),
    /// so the band shows why and BACK ON THE RECORD may ask first once the talk's end is known. *(9:52 AM)* From the
    /// notification's LEAVE the same, with no feed guard (no card moved under his finger). *(the Captain's fix 3)* The
    /// card's own guard (rule 8, as ✕): a feed's move that left this card where it was never stops its LEAVE.
    func leaveForAsk(_ key: String, fromAlert: Bool = false) {
        guard fromAlert || !feedGuards(key), onRecord, !ending, let ask = answer(key, .left) else { return }
        setRecord(false, reason: ask.leave)
    }

    /// *(w15, the Familiar Captain, Dec 3, 9:52 AM)* His answer on an ask's notification, for this session only (an
    /// earlier session's, or one from before a relaunch, does nothing). LEAVE is the card's LEAVE; a tap on the
    /// notification brings the card into view, never under a page or the Menu. A card already answered or closed
    /// stays as it is.
    func askAlertAnswered(_ response: AskAlertResponse, key: String, scope: String) {
        guard scope == alertScope, screen == .live, cards.contains(where: { $0.id == key && $0.ask != nil }),
              !closed.contains(key) else { return }
        switch response {
        case .leave:
            leaveForAsk(key, fromAlert: true)
        case .open:
            page = nil
            drawer = nil
            if let current = surfaced, current != key { markRead(current) }
            surfaced = key
            if key == newest { missed = 0 }
        }
    }

    /// The one line of why read: the system's question, once. Whatever he answers, the card works as before.
    func askNotifications() {
        notifyGate = false
        alerts?.askPermission()
    }

    /// STAY (and ✕ on a card not yet answered): the card answered, `no_ais_stay` sent; still on the record. *(the
    /// Captain's fix 3)* The card's own guard, as LEAVE and ✕.
    func stayForAsk(_ key: String) {
        guard !feedGuards(key), !ending, let ask = answer(key, .stayed) else { return }
        engine?.sendStay(ask.fields)
    }

    /// The ask card `key` answered (once), kept with the feed.
    private func answer(_ key: String, _ answer: NoAIsAsk.Answer) -> NoAIsAsk? {
        guard let i = cards.firstIndex(where: { $0.id == key }), var ask = cards[i].ask, ask.answer == nil,
              !closed.contains(key) else { return nil }
        ask.answer = answer
        ask.answered_at = Clock.stamp()
        cards[i].ask = ask
        cards[i].read = true
        raw[key] = Self.encode(ask.message(id: key, emittedAt: cards[i].emittedAt))
        saveFeed()
        alerts?.remove(keys: [key], scope: alertScope)
        return ask
    }

    /// An ask card of this session still waiting for his answer: a page's bar and the Menu say so.
    var askWaiting: Bool {
        cards.contains { $0.ask != nil && $0.ask?.answer == nil && !closed.contains($0.id) }
    }

    /// Asks he has not answered close, nothing sent, when the session goes off the record another way or ends; the
    /// card in view moves as at ✕.
    private func dropAsks() {
        let open = cards.filter { $0.ask != nil && $0.ask?.answer == nil && !closed.contains($0.id) }.map(\.id)
        guard !open.isEmpty else { return }
        alerts?.remove(keys: open, scope: alertScope)
        let list = feed
        closed.formUnion(open)
        if let current = surfaced, open.contains(current), let i = list.firstIndex(where: { $0.key == current }) {
            let after = list[(i + 1)...].first { !closed.contains($0.key) }?.key
            surfaced = after ?? list[..<i].last { !closed.contains($0.key) }?.key
        }
        saveFeed()
    }

    /// The ask's strong haptic, in the foreground only.
    private func buzz() {
        askBuzzes += 1
        guard UIApplication.shared.applicationState == .active else { return }
        UINotificationFeedbackGenerator().notificationOccurred(.warning)
    }

    /// *(w18)* A new card came into the feed: one buzz, as `CardBuzz` says when (in front, behind or locked alike).
    private func buzzFor(_ card: Card) {
        guard settings.buzz == .on, !replaying, onRecord, !ending, screen == .live, engine != nil,
              card.kind != "said", !card.isPending, card.ask == nil,
              !card.isHighlightKept else { return }               // (w22) a press's confirmation is quiet
        guard cardBuzz.take() else {
            feedLog.notice("buzz: card \(card.id, privacy: .public) not buzzed, \(Int(CardBuzz.every)) s not yet past")
            return
        }
        cardBuzzes += 1
        vibrate()
        let state = UIApplication.shared.applicationState
        let place = state == .active ? "in front" : state == .background ? "in the background" : "inactive"
        feedLog.notice("buzz: card \(card.id, privacy: .public), the app \(place, privacy: .public)")
    }

    /// *(the Familiar Captain, Dec 3, 8:29 AM)* BACK ON THE RECORD, the one key back (the record key's tap is the
    /// same): before the talk's scheduled end it asks first (`NoAIsLeave.asksFirst`); with no talk known, or after
    /// its end, back on the record at once. Coming back is only ever this tap. *(the Merge Captain's review of 49b7993,
    /// R1)* The question is drawn in the hearing band, which a card's page covers (the record key is live there): a page
    /// and a drawer close first, as a tap on the ask's notification does, so it is asked where it can be seen.
    func backTapped() {
        guard !onRecord, !ending else { return }
        if let noAIs, noAIs.asksFirst(at: TalkClock.now()) {
            page = nil
            // (the Merge Captain's verification of ab32a745) The Menu closes as at its ✕: a card that came under it on
            // the listening page comes into view.
            if drawer != nil { closeMenu() }
            askingBack = true
            return
        }
        backOnRecord()
    }

    /// YES to the band's question, or BACK ON THE RECORD with nothing to ask: back on the record (`ai_in`).
    func backOnRecord() {
        askingBack = false
        guard !ending else { return }
        setRecord(true)
    }

    /// STAY OFF: the notice comes back, still off the record.
    func stayOff() {
        askingBack = false
    }

    /// One tap on the badges' gate: kept for the day, and sent to the session.
    func confirmBadges(shown: Bool) {
        BadgeDay.confirm()
        badgeGate = false
        engine?.sendBadge(shown: shown)
    }

    /// (w15) Why the session is off, as the session's engine reads it from the server: the echo of his LEAVE (its time,
    /// the request's and the talk's end), or a reconnect's `status` that finds it out for no AIs with no leave known
    /// (the reason with no time made up, until the leave's own `ai_out` brings it). Nothing is sealed: everything
    /// before it stays a normal recording. *(the Merge Captain's review of 49b7993, R8)* The engine alone reads it, as
    /// it alone reads the gate, since it alone knows which of his taps the server has not answered yet: an earlier
    /// LEAVE's echo never lands on a later pause. Taken only while the screen still shows what the engine had kept
    /// (`was`), so a tap of his since then wins; never put up on the record.
    func noAIsReported(was: NoAIsLeave?, now: NoAIsLeave?) {
        guard noAIs == was, now == nil || !onRecord else { return }
        setNoAIs(now)
    }

    /// Why the session is off (nil: on the record, or off by his own tap).
    private func setNoAIs(_ leave: NoAIsLeave?) {
        guard leave != noAIs else { return }
        noAIs = leave
        if leave == nil { askingBack = false }
    }

    /// (w14) SHARE MY CONTACT, or MY QR on a person's page (`person`): *(w13 My Card)* his contact card as a code, at
    /// once, from the card the phone keeps. On the record the card he left goes to this session's server on its own
    /// link, behind the audio before it, kept on the phone until answered (`SessionEngine.leave`); off the record,
    /// or with no session, nothing is.
    func openLeave(with person: String? = nil) {
        leave.open()
        if onRecord, !ending, let engine {
            engine.leave(ref: "card-\(UUID().uuidString.prefix(8).lowercased())-\(Int(Date().timeIntervalSince1970))",
                         at: Clock.stamp(), with: Self.person(person), tz: TimeZone.current.identifier)
        }
    }

    /// *(w13 My Card)* The cards he left this session the server has not answered yet (a Debug check reads it).
    var cardsLeftWaiting = 0

    private static func person(_ name: String?) -> String? {
        let trimmed = (name ?? "").split(whereSeparator: \.isWhitespace).joined(separator: " ")
        return trimmed.isEmpty ? nil : String(trimmed.prefix(120))
    }

    /// *(w13 My Card)* The card fetched in the background from the session's server (else the launch's), so the sheet
    /// never waits on the network: at launch, each time the app comes to the front, each time the link comes up.
    private func refreshCard() {
        leave.refresh(origin: originURL("/"))
    }

    /// Talk or casual. *(w16, talk signal)* From a card's START / END (`signalTalk`) the mode message names the talk
    /// (`talk`); from the Menu it names none. Talk mode with another talk than the one started (a START in talk mode,
    /// or the Menu's NEVER while a talk is started) goes as a mode tap too: the mode stays, `startedTalk` moves.
    func setMode(_ newMode: Mode, talk: String? = nil) {
        let moves = newMode == .talk && mode == .talk && talk != startedTalk
        guard newMode != mode || moves, !ending else { return }
        // A START remembers the mode it left (when none was started); its END (casual, naming the talk) shows that mode
        // again at once, NEVER's talk mode included, though its message says casual. As `LocalSession.addIntent`.
        let shown = newMode == .casual && talk != nil && !oneEnd ? startedFrom ?? .casual : newMode
        startedFrom = newMode == .talk && talk != nil ? (startedTalk == nil ? mode : startedFrom) : nil
        mode = shown
        startedTalk = newMode == .talk ? talk : nil
        // (w16) The tap's time: its `at` on the wire, how `status.mode_at` names it. Its one time, after his last
        // tap's however fast they come, so the store keeps it as it is and the screen waits by what the wire carries.
        let (at, tapped) = LocalSession.modeTime(Clock.stamp(), after: lastModeTap)
        lastModeTap = tapped ?? lastModeTap
        awaitingModes.append(SessionEngine.ModeTap(mode: newMode.rawValue, at: at))
        if newMode == .talk {
            silence()   // talk mode is silent at once, mid-sentence included
            proposals = []   // (w13) NEVER takes any waiting ask off the screen
        }
        engine?.setMode(newMode, talk: talk, at: at)
    }

    /// *(w22)* HIGHLIGHT: keeps what just caught his eye. The press goes with its time and its place in the recording
    /// (kept until the server has it), the key reads KEPT for `Highlight.keptFor`, and the phone taps once. Nothing off
    /// the record, once the session ends, or while the key still reads KEPT (a double tap is one press). True when
    /// kept.
    @discardableResult
    func highlight(via: Highlight.Via = .phone, now: Date = Date()) -> Bool {
        guard let engine, screen == .live, onRecord, !ending, keptHighlight(at: now) == nil else { return false }
        let press = Highlight.Press(id: Highlight.newID(), at: now, session: ObjectIdentifier(engine))
        lastHighlight = press
        engine.highlight(press.id, at: Clock.stamp(now), via: via.rawValue)
        highlightHaptic()
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(Highlight.keptFor))
            if self?.lastHighlight == press { self?.lastHighlight = nil }
        }
        return true
    }

    /// *(w22)* The press the key still reads KEPT for at `now`: this session's, less than `Highlight.keptFor` old.
    func keptHighlight(at now: Date = Date()) -> Highlight.Press? {
        guard let press = lastHighlight, let engine, press.session == ObjectIdentifier(engine),
              now.timeIntervalSince(press.at) < Highlight.keptFor else { return nil }
        return press
    }

    /// (w16, talk signal) What a card's talk row reads.
    enum SignalState: String {
        /// The talk can be started (value `start`).
        case start
        /// It is the talk started, in talk mode (value `end`).
        case end
        /// Over: more than `TalkSignal.grace` past its end on the talk clock, and not the talk started (value `over`).
        case over
    }

    /// (w16, talk signal) The row on the card `key` (its feed key) that carries `signal`, or nil for none: none with no
    /// live session, none on an earlier session's card. END in talk mode on the talk started (however late); else START
    /// until `TalkSignal.grace` past the talk's end on the talk clock (`talkEnd`; always when its end is not known);
    /// else OVER.
    func signalState(_ signal: TalkSignal, key: String, now: Date = TalkClock.now()) -> SignalState? {
        guard engine != nil, screen == .live, !isEarlier(key) else { return nil }
        if mode == .talk, let started = startedTalk, signal.talk == started { return .end }
        guard let end = talkEnd(signal) else { return .start }
        return now <= end.addingTimeInterval(TalkSignal.grace) ? .start : .over
    }

    /// (w16, talk signal; Astra 8) When the talk ends: as the phone's copy of the programme has it when it holds the
    /// talk (a talk the programme extended runs on), else as the card said.
    private func talkEnd(_ signal: TalkSignal) -> Date? {
        guard !signal.talk.isEmpty, let held = schedule.programme?.sessions.first(where: { $0.id == signal.talk }) else {
            return signal.endsAt
        }
        return held.until
    }

    /// (w16, talk signal) His tap of the row on the card `key`, in the feed or on its page (`onPage`): END sends casual,
    /// START talk (in talk mode too: the mode stays and the talk started moves), each naming the card's talk; OVER
    /// does nothing. Rule 8, as the rating keys keep it: in the feed nothing for `feedGuard` after the feed moved the
    /// card by itself; on a page nothing for `feedGuard` after a card took the place of the page's. Nor when the row
    /// reads otherwise now than as it was drawn (`drawn`; a `status` turned START into END under his finger). A signal
    /// with no talk id names none.
    func signalTalk(_ signal: TalkSignal, key: String, onPage: Bool, drawn: SignalState) {
        guard let state = signalState(signal, key: key), state == drawn, state != .over else { return }
        if onPage ? pageGuarded : feedGuards(key) { return }
        setMode(state == .end ? .casual : .talk, talk: signal.talk.isEmpty ? nil : signal.talk)
    }

    // MARK: (w13) the Menu's settings

    /// Spoken lines: the conversation's, kept on the phone, and sent at once while the conversation is live (`prefs`
    /// `spoken`). *(w20)* It no longer switches the session's mode: START TALK and END do (Merge's train 54 follow-up
    /// 2 had NEVER put the session in talk mode). Talk mode never asks to speak, whatever it says.
    func setSpoken(_ spoken: Settings.Spoken) {
        editLevers(.casual) { $0.spoken = spoken }
    }

    /// Words as you speak: off stops the phone's recognizer now and its words leave the screen; on lets the next
    /// chunk start a run.
    func setWords(_ words: Settings.Words) {
        settings.words = words
        guard config.words != .off else { return }
        if words == .off {
            dropWords("turned off in the Menu")
            wordsStatus = .offInMenu
        } else if case .offInMenu = wordsStatus {
            wordsStatus = wordsProblem.map { .unavailable($0) } ?? .starting
        }
        engine?.setWords(on: words == .on)
    }

    func setScreen(_ screen: Settings.Screen) {
        settings.screen = screen
        updateIdle()
    }

    /// *(w18)* NEW CARDS' Vibrate: kept on the phone; the next card reads it.
    func setBuzz(_ buzz: Settings.Buzz) {
        settings.buzz = buzz
    }

    /// *(w18)* NEW CARDS' How many: kept on the phone, and in a live session sent to its server at once (`prefs`).
    /// *(w20)* The live mode's (the Mixer's Quick cards); Card spacing follows it again.
    func setVolume(_ volume: Settings.Volume) {
        editLevers(leverMode) { $0.cards = volume; $0.spacing = nil }
    }

    /// *(w19)* NEW CARDS' Deeper cards: kept on the phone, and in a live session sent to its server at once (`prefs`
    /// `deep`, beside `cards`). *(w20)* The live mode's.
    func setDeep(_ deep: Settings.Deep) {
        editLevers(leverMode) { $0.deep = deep }
    }

    /// *(w18)* His `prefs` (*(w20)* the live mode's levers whole, and the `decide` its gate asks for) to `engine`, which
    /// sends them on each link and on each change.
    private func sendPrefs(_ engine: SessionEngine?) {
        guard let engine else { return }
        let sent = settings.sent(mode)
        engine.setLevers(prefs: sent.prefs, decide: sent.decide)
    }

    // MARK: (w20) the Mixer

    /// The mode whose levers are live: the session's, or with none the mode a Start opens in.
    var leverMode: Mode { engine != nil ? mode : settings.mode }

    /// The levers in force: the live mode's set.
    var liveLevers: Levers { settings.levers(leverMode) }

    /// The mode the Mixer edits ahead of time when he tapped the other mode's cell; nil edits the live one. Cleared
    /// when the Mixer opens and when the mode changes.
    var mixerEdit: Mode?

    /// The mode whose set the Mixer shows and edits.
    var mixerMode: Mode { mixerEdit ?? leverMode }

    /// A tap on a mode's cell: the live mode's edits the live set, the other's that mode's ahead of time.
    func editMixer(_ mode: Mode) {
        mixerEdit = mode == leverMode ? nil : mode
    }

    /// Opens the Mixer in the Menu's place, at the live mode's set.
    func openMixer() {
        mixerEdit = nil
        drawer = .mixer
    }

    /// Changes `mode`'s set and keeps it; the session's server hears it at once when it is the live set, else when
    /// that mode goes live.
    func editLevers(_ mode: Mode, _ change: (inout Levers) -> Void) {
        let before = settings.sent(self.mode)
        settings.edit(mode, change)
        // *(w21, Merge's follow-up on train 56)* The other mode's set changes what the live one sends too, the first
        // time he sets a writer or a gate in either set (`Settings.sent`): the live set goes at once then as well.
        if mode == self.mode || settings.sent(self.mode) != before { sendPrefs(engine) }
    }

    // MARK: (w18) the talk key

    /// The talk key shows: a live session that is not ending.
    var talkKeyShown: Bool { engine != nil && screen == .live && !ending }

    /// A tap that lands this soon after his last on the key is the second of a double tap: nothing.
    static let talkGuard: TimeInterval = 1

    /// *(w18, Atin, Dec 3: "I should be able to mark when a talk starts and ends")* The talk key in the hearing band:
    /// START TALK puts the session in talk mode with no talk named (`mode` `talk`, no `talk`); in talk mode END sends
    /// `casual`, naming the talk a card's START started when there is one (as that card's END does). Each tap has one
    /// time (`setMode`, as a card's START and END). Nothing for `talkGuard` after his last tap on it, nor for the
    /// sheet's close guard after the Menu or a card's page closed over it (a double tap on a bar tag at the right).
    /// *(w22 T2)* Nor for `feedGuard` after the room changed the mode (rule 8): a tap aimed at START TALK must not end
    /// the talk mode the room has just switched on, nor one aimed at END start it again.
    func tapTalk(now: Date = Date()) {
        guard talkKeyShown else { return }
        if now.timeIntervalSince(talkTappedAt) < Self.talkGuard {
            feedLog.notice("talk key ignored: inside its guard")
            return
        }
        if now.timeIntervalSince(max(menuClosedAt, pageClosedAt)) < SheetMotion.closeGuard {
            feedLog.notice("talk key ignored: a sheet or page just closed over it")
            return
        }
        if now.timeIntervalSince(roomMovedModeAt) < Self.feedGuard {
            feedLog.notice("talk key ignored: the room just changed the mode")
            return
        }
        talkTappedAt = now
        if mode == .talk {
            feedLog.notice("talk key: end")
            setMode(.casual, talk: startedTalk)
        } else {
            feedLog.notice("talk key: start")
            setMode(.talk)
        }
    }

    /// The agent the next Start opens, remembered.
    func setAgent(_ agent: Agent) {
        self.agent = agent
        settings.agent = agent
    }

    /// The screen stays awake only while Screen is STAYS ON, the live screen shows, and the session records.
    func updateIdle() {
        let awake = settings.screen == .on && screen == .live && engine != nil && onRecord && !ending
        if UIApplication.shared.isIdleTimerDisabled != awake { UIApplication.shared.isIdleTimerDisabled = awake }
    }

    /// The build as the Menu's last line names it: `FAMILIAR 0.8 (1)`.
    var build: String {
        let info = Bundle.main.infoDictionary
        let version = info?["CFBundleShortVersionString"] as? String ?? "?"
        let number = info?["CFBundleVersion"] as? String ?? "?"
        return "Familiar \(version) (\(number))"
    }

    /// The server as the Menu's last line names it: its first host label and port, `ATLAS :8795`.
    var serverShort: String {
        let host = server.host()?.split(separator: ".").first.map(String.init) ?? serverName
        return server.port.map { "\(host) :\($0)" } ?? host
    }

    /// Feedback on a card, proposal or spoken line, sent once (w7). A reason sends at once (`react` with the reason's
    /// verdict, its side implied); a side alone waits `sendPause` for its reason, and a second tap on it sends it now;
    /// the other side in that wait replaces it. Once sent (or on its way), every key is locked. Nothing on screen moves.
    func give(_ item: Feedback, on id: String) {
        if isEarlier(id) || Self.isLocal(id) { return }
        // (w13) A tap that names a card another has taken the place of (drawn a frame late) rates nothing: the words
        // he aimed at are gone. (F60) Nor does one on a pending card, which has no keys.
        if replaced[id] != nil || card(for: id)?.isPending == true { return }
        // Rule 8: for 0.8 s after the feed moved a card into view by itself, a rating on a card it moved does nothing
        // (on a page the feed never moves), a reason for its waiting side included; (w13) nor on a page whose card
        // another just took the place of. A card the move left where it was takes his tap (RF1).
        if page == nil, feedGuards(id), cards.contains(where: { $0.id == id }) { return }
        if page == id, pageGuarded { return }
        if let send = sends[id], send.state != .choosing { return }
        if let i = cards.firstIndex(where: { $0.id == id }) { cards[i].read = true }
        guard Feedback.sides.contains(item) else {
            feedback[id] = item
            commit(id)
            return
        }
        // A second tap sends the side now; so does the first once the session is ending, which waits for nothing more.
        if feedback[id] == item || ending {
            feedback[id] = item
            commit(id)
            return
        }
        feedback[id] = item
        let until = Date().addingTimeInterval(config.sendPause)
        sends[id] = FeedbackSend(state: .choosing, verdict: item, until: until)
        let session = epoch
        let pause = config.sendPause
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(pause))
            guard let self, self.epoch == session, let send = self.sends[id], send.state == .choosing,
                  send.until == until else { return }
            self.commit(id)
        }
    }

    /// The choice on `id` goes to the server, with a ref of its own: the engine sends it until the server answers it.
    /// (w13) Then a card held back while he chose takes its place.
    private func commit(_ id: String) {
        defer { releaseHeld(id) }
        let state: FeedbackSend.State = sends[id]?.state ?? .choosing
        guard let verdict = feedback[id], state == .choosing else { return }
        let ref = "f" + UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        sends[id] = FeedbackSend(state: .sending, verdict: verdict, ref: ref, target: id)
        engine?.react(["type": "react", "id": id, "verdict": verdict.rawValue, "via": "phone", "ref": ref])
        saveFeed()
    }

    /// The feedback with this ref went out on the link. With no answer in `answerWait` from its first time out on this
    /// link, its card says so (the engine goes on sending it).
    func feedbackWent(_ ref: String) {
        guard let id = sends.first(where: { $0.value.ref == ref && $0.value.state == .sending })?.key,
              sends[id]?.went == nil else { return }
        let went = Date()
        sends[id]?.went = went
        let session = epoch
        let wait = answerWait
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(wait))
            guard let self, self.epoch == session else { return }
            let id = self.current(id)
            guard let send = self.sends[id], send.state == .sending, send.went == went else { return }
            self.sends[id]?.unanswered = true
        }
    }

    /// A `react` event: the server recorded one. When it is the one this phone sent (its ref; from a server before w7,
    /// which echoes no ref, the same verdict via phone), that feedback shows as sent.
    private func reactRecorded(_ msg: [String: Any]) {
        // (w13) A rating sent with the id of a card another has since taken the place of is that card's.
        guard let target = msg["target_id"] as? String else { return }
        let id = current(target)
        guard var send = sends[id], send.state == .sending else { return }
        if let ref = msg["ref"] as? String {
            guard ref == send.ref else { return }
        } else {
            guard msg["verdict"] as? String == send.verdict.rawValue, msg["via"] as? String == "phone" else { return }
        }
        send.state = .sent
        sends[id] = send
    }

    /// An `error` naming a ref this phone sent: that feedback could not be sent, and the card says why.
    private func reactRefused(_ msg: [String: Any]) {
        guard let ref = msg["ref"] as? String,
              let id = sends.first(where: { $0.value.ref == ref && $0.value.state == .sending })?.key else { return }
        sends[id]?.state = .failed
        sends[id]?.why = (msg["message"] as? String) ?? (msg["code"] as? String) ?? "refused"
    }

    /// (w13) A rating's answer, as its own session's engine heard and kept it (`LocalSession.settleRating`): after End
    /// that engine reports to no screen, so the card that holds the rating, this session's or an earlier one's, shows
    /// it from here.
    private func ratingSettled(_ ref: String, sent: Bool, why: String?) {
        guard let key = sends.first(where: { $0.value.ref == ref && $0.value.state == .sending })?.key else { return }
        sends[key]?.state = sent ? .sent : .failed
        if !sent { sends[key]?.why = why ?? "refused" }
        keep(key)
    }

    /// (w7) The line under the feedback keys: what was sent, what waits, or why it could not go; and its state for
    /// `feedback.<id>.state` (`open`, `choosing`, `sending`, `sent`, `failed`).
    func feedbackLine(_ id: String, at now: Date) -> (text: String, state: String) {
        guard let send = sends[id] else { return ("", "open") }
        switch send.state {
        case .choosing:
            let left = max(1, Int((send.until ?? now).timeIntervalSince(now).rounded(.up)))
            return ("\(send.words) · sends in \(left) s, or tap why", "choosing")
        case .sending:
            if link != .live { return ("Not sent yet: no link. It goes when the link is back", "sending") }
            if send.unanswered { return ("Not sent yet: no answer from the server", "sending") }
            return ("Sending: \(send.words)", "sending")
        case .sent:
            return ("Sent: \(send.words)", "sent")
        case .failed:
            return ("Not sent: \(send.why)", "failed")
        }
    }

    /// True once the feedback on `id` is on its way or sent: its keys take no more taps.
    func feedbackLocked(_ id: String) -> Bool {
        if isEarlier(id) { return true }   // (w13) an earlier session's card shows what was sent, locked
        guard let send = sends[id] else { return false }
        return send.state != .choosing
    }

    /// How long feedback on a live link may go unanswered before its card says so (a probe shortens it).
    var answerWait = SessionEngine.answerWait

    /// True once card, proposal or spoken line `id` is answered: a reason given, or its feedback on its way or sent
    /// (w7: a side alone counts once it goes).
    func reasonGiven(_ id: String) -> Bool {
        guard let given = feedback[id] else { return false }
        return !Feedback.sides.contains(given) || feedbackLocked(id)
    }

    /// SAY OUT LOUD: the accept of a line the agent asks to say aloud (`react` keep; `dismiss` is no longer offered),
    /// and the only way speech starts (F61, Atin, Dec 3: "Only whenever that's pressed does that happen"). The key turns
    /// to STOP at the press, not at the first sound. The proposal stays on screen until the server closes it or it
    /// expires; once its `speak` arrives the stage keeps it (`sayingOffers`) until its line ends.
    func answer(_ id: String, accept: Bool) {
        guard let i = proposals.firstIndex(where: { $0.id == id }), proposals[i].answer == nil else { return }
        // (SA1, Astra's check of d8e8ed5e) SAY OUT LOUD on any offer takes no tap for `stopGuard` after a stop, as on a
        // card: STOP on the newest offer takes it off the stage, and the older one drops into its place under the finger.
        if accept, let lastStop, Date().timeIntervalSince(lastStop) < Self.stopGuard { return }
        // (N1) Nor, on the stage, for `feedGuard` after an offer below it left: it dropped into that one's place.
        if accept, page == nil, let moved = stageMovedAt[id], Date().timeIntervalSince(moved) < Self.feedGuard { return }
        proposals[i].answer = accept
        guard accept else {
            engine?.send(["type": "react", "id": id, "verdict": "dismiss", "via": "phone"])
            return
        }
        engine?.sendKeep(id)
        pressedAt[id] = Date()
        saveFeed()   // (w16, CO5) the press time outlives a relaunch
        // (w16, CO1) Speech in the room cannot be taken back: a keep still unsent after `keepWait` (the link down) is
        // taken back, so the line is never voiced long after his press, and the key reads SAY OUT LOUD again.
        let session = epoch
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(self?.keepWait ?? Self.keepWaitDefault))
            guard let self, self.epoch == session else { return }
            self.engine?.withdraw(keep: id)
        }
    }

    /// (w16, CO1) How long SAY OUT LOUD's keep may wait unsent before it is taken back: the room's own offer life,
    /// as the hello says it (`SessionEngine.keepWait`).
    static let keepWaitDefault: TimeInterval = SessionEngine.keepWait
    var keepWait: TimeInterval = AppModel.keepWaitDefault
    /// (w16, CO5) How much later than `keepWait` a line whose SAY OUT LOUD he pressed may still be said: past it, its `speak`
    /// is not voiced (a keep sent at 19 s and then owed on, or one already in a socket as the link stalled).
    static let keepSlackDefault: TimeInterval = 5
    var keepSlack: TimeInterval = AppModel.keepSlackDefault
    /// (w16, CO5) When SAY OUT LOUD was pressed, by proposal id, in this session.
    private var pressedAt: [String: Date] = [:]

    /// (w16, CO5) Whether proposal `id`'s SAY OUT LOUD was pressed too long ago for its line to be said now.
    private func pressedTooLongAgo(_ id: String) -> Bool {
        guard let pressed = pressedAt[id] else { return false }   // accepted elsewhere (the glasses): said as ever
        let since = Date().timeIntervalSince(pressed)
        return since < 0 || since > keepWait + keepSlack          // a clock stepped back since the press: too long ago
    }

    /// (w16, CO1) The engine took back SAY OUT LOUD's unsent keep: the offer waits for a press again, if it is still
    /// open, and a STOP pressed before the sound goes with the keep (F61).
    func keepWithdrawn(_ id: String) {
        // (F61) A card's unsent `say_aloud`, by its ref: the key reads SAY OUT LOUD again.
        if let card = cardsSaying.first(where: { $0.value.ref == id && $0.value.line == nil })?.key {
            cardsSaying[card] = nil
            feedLog.notice("say out loud on card \(card, privacy: .public) taken back: unsent after \(Int(self.keepWait)) s")
            return
        }
        guard let i = proposals.firstIndex(where: { $0.id == id }), proposals[i].answer == true else { return }
        proposals[i].answer = nil
        stoppedBeforeSound.remove(id)
        pressedAt[id] = nil
        saveFeed()
        feedLog.notice("say out loud on \(id, privacy: .public) taken back: unsent after \(Int(self.keepWait)) s")
    }

    /// (F61) Offers whose `speak` came, by id: the stage keeps each at its foot while its line waits for the voice or
    /// is said, its key reading STOP (the design keeper, Dec 3: the large STOP is wanted then), and lets it go when the
    /// line ends or is stopped.
    private var spokenOffers: [String: Proposal] = [:] { didSet { noteStage() } }
    /// (F61) Offers he stopped after the press and before their `speak` came: the line, when it comes, is not voiced.
    private var stoppedBeforeSound: Set<String> = [] { didSet { noteStage() } }
    /// (SA1, N1: the Merge Captain's verifiers on d8e8ed5e) The stage's offers at the last look, and when each last moved:
    /// offers sit oldest first at the stage's foot, so when one leaves (stopped, its line ended, closed or run out) the
    /// older ones above it drop down, an older SAY OUT LOUD landing under his finger. (Astra on 49bf0977) Only those
    /// move: an offer below the one that left keeps its key where it was, and takes his press at once.
    @ObservationIgnored private var stageIDs: [String] = []
    @ObservationIgnored private var stageMovedAt: [String: Date] = [:]
    private func noteStage() {
        if stageIDs.isEmpty, proposals.isEmpty, spokenOffers.isEmpty { return }
        let now = stageOffers.map(\.id)
        guard now != stageIDs else { return }
        if let lowest = stageIDs.lastIndex(where: { !now.contains($0) }) {
            let at = Date()
            for id in stageIDs[..<lowest] where now.contains(id) { stageMovedAt[id] = at }
        }
        stageMovedAt = stageMovedAt.filter { now.contains($0.key) }
        stageIDs = now
    }

    /// (F61) The offers he pressed that left the open asks while their lines wait for the voice or are said, or (A3)
    /// before their lines came, oldest first.
    var sayingOffers: [Proposal] {
        spokenOffers.values
            .filter { offer in
                // (Astra on 49bf0977) Its line's card through any replace: a card replaced while said is not "awaiting".
                guard let line = cards.first(where: { $0.id == current(offer.id) }) else { return !stoppedBeforeSound.contains(offer.id) }
                return line.speech == .waiting || line.speech == .speaking
            }
            .sorted { $0.emittedAt < $1.emittedAt }
    }

    /// The stage's offers, as drawn: each in its own slot, oldest first, so an offer whose line comes keeps its place
    /// and another ask's key never moves under the finger (SA1, the Merge Captain's review of 42381db2).
    var stageOffers: [Proposal] {
        (sayingOffers + proposals).sorted { ($0.emittedAt, $0.id) < ($1.emittedAt, $1.id) }
    }

    /// (F61; A3 at efc47d15 and 488807b5) The server closed offer `id`: it leaves the open asks. One he pressed that it
    /// closed `accepted` (its line is coming: its `speak` held on the way, or owed until a resume) stays on the stage and
    /// its page with STOP in its key until the line comes, or until the press's bound, past which the line is never said
    /// (CO5). Closed any other way (`expired`: his keep never reached it), no line comes, and it is over at once.
    private func offerClosed(_ id: String, reason: String?) {
        if reason == "accepted", let offer = proposals.first(where: { $0.id == id && $0.answer == true }) {
            spokenOffers[id] = offer
            let session = epoch
            let wait = max(0, (pressedAt[id] ?? Date()).addingTimeInterval(keepWait + keepSlack).timeIntervalSinceNow)
            Task { [weak self] in
                try? await Task.sleep(for: .seconds(wait))
                guard let self, self.epoch == session, !self.cards.contains(where: { $0.id == self.current(id) }) else { return }
                self.spokenOffers[id] = nil
                self.stoppedBeforeSound.remove(id)
                feedLog.notice("offer \(id, privacy: .public) left: its line never came")
            }
        }
        proposals.removeAll { $0.id == id }
    }

    /// (F61) Whether offer `id` was pressed and closed before its line came (A3).
    private func offerAwaitingLine(_ id: String) -> Bool {
        spokenOffers[id] != nil && !cards.contains { $0.id == current(id) }
    }

    /// (F61) STOP in an offer's own key. Pressed before the sound (accepted, its `speak` not yet here): the line is kept
    /// from starting. Once it waits for the voice or is said: what STOP always does (`stopSpeech`). (SA1) For
    /// `pressGuard` after the press it takes no tap: the second tap of a double tap on SAY OUT LOUD.
    func stopOffer(_ id: String) {
        if let pressed = pressedAt[id], Date().timeIntervalSince(pressed) < Self.pressGuard { return }
        if voiced.contains(id) {
            stopSpeech()
        } else if proposals.contains(where: { $0.id == id && $0.answer == true }) || offerAwaitingLine(id) {
            stoppedBeforeSound.insert(id)
        } else {
            return
        }
        lastStop = Date()   // (SA1) before the sound too: SAY OUT LOUD on any offer then takes no tap for `stopGuard`
    }

    /// (F61) Whether the key of offer `id` reads STOP: pressed, or its line waits for the voice or is said, and not
    /// stopped before the sound.
    func offerSaying(_ id: String) -> Bool {
        if stoppedBeforeSound.contains(id) { return false }
        if proposals.contains(where: { $0.id == id && $0.answer == true }) || offerAwaitingLine(id) { return true }
        return cards.contains { $0.id == current(id) && ($0.speech == .waiting || $0.speech == .speaking) }
    }

    // MARK: (F61, the second step) SAY OUT LOUD on any card

    /// (F61) The server says a card's own text aloud on his press (`status.say_cards`, FAMILIAR_SAY_CARDS); off, no
    /// card has the key.
    var sayCards = false
    /// (d3) The server strikes a span at his word (`status.strike`): its `strike` event is acted on only then, and only
    /// then does an offer have its STRIKE key.
    private(set) var strikeOn = false
    /// (F61) The cards whose text is a sentence for the room (`protocol.ALOUD_KINDS`): not a person's card, a notice, a
    /// card of the day, a help answer or a card that waits.
    static let aloudKinds: Set<String> = ["fact", "question", "comment", "remember", "answer"]

    /// (F61) A card's SAY OUT LOUD from his press until its line ends or is stopped: the press's `ref`, when it was
    /// pressed, and the line's id once its `speak` came.
    struct CardSaying: Equatable {
        let ref: String
        let pressedAt: Date
        var line: String? = nil
    }
    /// (F61) The cards whose key reads STOP, by card id.
    private(set) var cardsSaying: [String: CardSaying] = [:]

    /// (F61) Whether this session's card `card` has SAY OUT LOUD: the server says cards aloud and the card is a
    /// sentence for the room, whatever Spoken lines is: a press is an ask (the Captain, Dec 3, 2:05 PM, F63: Atin
    /// found no key on an answer card).
    func aloud(_ card: Card) -> Bool {
        sayCards && card.person == nil && !card.isOwn && card.ask == nil
            && Self.aloudKinds.contains(card.kind)
            && !card.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    /// (SA4, the Merge Captain's review of 42381db2; the Captain: part of F63) The card id of a reply on a page that has
    /// SAY OUT LOUD, or nil: an answer of this session to his CHAT, on a card's page or his own, that is a sentence for
    /// the room, as `aloud` says for a card. It never enters the feed, so the key is under it in the conversation.
    func aloudReply(_ message: ChatMessage) -> String? {
        guard sayCards, message.role == .agent, message.offer == nil, let kind = message.kind,
              Self.aloudKinds.contains(kind), let parts = Self.split(message.id), parts.0 == sessionID,
              !message.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return nil }
        return parts.1
    }

    /// (SA4) This session's reply, in any page's conversation, whose card id is `id`.
    private func reply(_ id: String) -> ChatMessage? {
        guard let sessionID else { return nil }
        let key = Self.key(sessionID, id)
        return threads.values.lazy.compactMap { $0.messages.first { $0.id == key } }.first
    }

    /// (F61) Whether card `id`'s key reads STOP: from the press until its line ends or is stopped.
    func cardSaying(_ id: String) -> Bool { cardsSaying[id] != nil }

    /// (F61) His press of SAY OUT LOUD on card `id`: STOP at once, and `say_aloud` goes in order like any tap. Unsent
    /// after `keepWait`, it is taken back and the key reads SAY OUT LOUD again; a line that has not come `keepWait` and
    /// `keepSlack` after the press is never said (CO5's bound, as for an offer).
    func sayCard(_ id: String) {
        let card = cards.first { $0.id == id }
        // A card in the feed, or (SA4) a reply to his CHAT in a page's conversation.
        let eligible = card.map(aloud) ?? (reply(id).flatMap(aloudReply) == id)
        guard cardsSaying[id] == nil, onRecord, !ending, let engine, eligible else { return }
        // (SA1) For `stopGuard` after a stop it takes no press: the second tap of a double tap on STOP in its place.
        if let lastStop, Date().timeIntervalSince(lastStop) < Self.stopGuard { return }
        // (SA3, Rule 8) As every other key: none on a card the feed just moved, nor on a page whose card another just
        // took the place of (its replies included). Its words are said into the room, so a tap aimed at another card
        // must never land here.
        if page == nil, feedGuards(id) { return }
        if page != nil, pageGuarded, page == id || card == nil { return }
        let ref = "aloud-\(UUID().uuidString.prefix(8))"
        cardsSaying[id] = CardSaying(ref: ref, pressedAt: Date())
        engine.sendAloud(id, ref: ref)
        feedLog.notice("say out loud on card \(id, privacy: .public) (\(ref, privacy: .public))")
        let session = epoch
        let (wait, bound) = (keepWait, keepWait + keepSlack)
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(wait))
            guard let self, self.epoch == session else { return }
            self.engine?.withdraw(keep: ref)
            try? await Task.sleep(for: .seconds(bound - wait))
            // (SA5, Astra's check of d8e8ed5e) Found by its press, not its card: a card replaced meanwhile carries the
            // press under its new id, and its key reads SAY OUT LOUD again at the bound like any other.
            guard self.epoch == session, let press = self.cardsSaying.first(where: { $0.value.ref == ref }),
                  press.value.line == nil else { return }
            self.cardsSaying[press.key] = nil
            feedLog.notice("say out loud on card \(press.key, privacy: .public): no line came within \(Int(bound)) s")
        }
    }

    /// (F61) STOP in a card's own key (`endCard`). (SA1) For `pressGuard` after the press it takes no tap: the second
    /// tap of a double tap on SAY OUT LOUD.
    func stopCard(_ id: String) {
        if let saying = cardsSaying[id], Date().timeIntervalSince(saying.pressedAt) < Self.pressGuard { return }
        endCard(id)
    }

    /// (F61) Card `id`'s line stops, from its key or anywhere else (the state line's STOP, a tap on the card, its ✕,
    /// off the record, an end): before the sound, the press is taken back (an unsent `say_aloud` never goes, a line
    /// that comes later is not said); once said, the voice stops. The key reads SAY OUT LOUD again.
    private func endCard(_ id: String) {
        guard let saying = cardsSaying.removeValue(forKey: id) else { return }
        if let line = saying.line {
            voice.stop(line)
        } else {
            engine?.withdraw(keep: saying.ref)
        }
        lastStop = Date()
        feedLog.notice("stop on card \(id, privacy: .public)")
    }

    /// (F61) A card's own line (`speak` with `card`): said only for the press that waits for it, inside its bound.
    /// (SA5) The press goes with a card that took the place of the one pressed, and STOP with it.
    private func sayCardLine(_ line: String, card pressed: String, ref: String?, text: String, agent: Agent) {
        let id = current(pressed)
        let since = cardsSaying[id].map { Date().timeIntervalSince($0.pressedAt) } ?? -1
        guard let ref, var saying = cardsSaying[id], saying.ref == ref, saying.line == nil,
              since >= 0, since <= keepWait + keepSlack else {
            feedLog.notice("speak \(line, privacy: .public) on card \(id, privacy: .public) not voiced: no press waits for it")
            return
        }
        saying.line = line
        cardsSaying[id] = saying
        let session = epoch
        // (SA5) Each callback finds the card by its line: a card may take the place of this one while it is said.
        voice.say(line, text, agent: agent, started: { [weak self] in
            Task { [weak self] in
                try? await Task.sleep(for: .seconds(Self.speakingLimit))
                guard let self, self.epoch == session, let id = self.card(saying: line) else { return }
                self.voice.stop(line)
                self.cardsSaying[id] = nil
            }
        }, finished: { [weak self, weak engine] (spoken: Voice.Spoken) in
            engine?.send(["type": "spoken", "id": spoken.id, "started_at": Clock.stamp(spoken.startedAt),
                          "ended_at": Clock.stamp(spoken.endedAt)])
            guard let self, self.epoch == session, let id = self.card(saying: line) else { return }
            self.cardsSaying[id] = nil
        }, cut: { [weak self] in
            guard let self, self.epoch == session, let id = self.card(saying: line) else { return }
            self.cardsSaying[id] = nil
        })
    }

    /// (F61) The card whose line `line` is.
    private func card(saying line: String) -> String? { cardsSaying.first { $0.value.line == line }?.key }

    /// (F61) A `say_aloud` the server refused (FAMILIAR_SAY_CARDS off, off the record, ...), or (SA7) an `error` that
    /// names a press's ref (a session the server no longer holds): the key reads SAY OUT LOUD again. By the ref, so a
    /// card that took the place of the one pressed is found too.
    private func aloudRefused(_ msg: [String: Any]) {
        guard let ref = msg["ref"] as? String,
              let id = cardsSaying.first(where: { $0.value.ref == ref && $0.value.line == nil })?.key else { return }
        cardsSaying[id] = nil
        let why = msg["error"] as? String ?? msg["code"] as? String ?? ""
        feedLog.notice("say out loud on card \(id, privacy: .public) refused: \(why, privacy: .public)")
    }

    /// (w16) Where a line offered on a page stands.
    enum OfferState: Equatable {
        /// Its proposal is open and not pressed: SAY OUT LOUD.
        case waiting(Proposal)
        /// (F61) Pressed, its line waiting for the voice or being said: STOP in the key's place.
        case saying
        case said
        case stopped
        /// Closed unsaid: expired, the record paused, or the session ended.
        case over
    }

    /// (w16) What became of the line a page's message offers (its `offer`), or nil for a message that offers none. Its
    /// spoken line is a card of the session that answered (this one, or an earlier one of the day after a relaunch).
    func offerState(_ message: ChatMessage) -> OfferState? {
        guard let id = message.offer else { return nil }
        let session = Self.split(message.id)?.0
        let current = session == nil || session == (sessionID ?? "")   // as `fileAnswer` keys it
        if current, let proposal = proposals.first(where: { $0.id == id }) {
            guard proposal.answer == true else { return .waiting(proposal) }
            return stoppedBeforeSound.contains(id) ? .stopped : .saying
        }
        if current, offerAwaitingLine(id) { return stoppedBeforeSound.contains(id) ? .stopped : .saying }   // (A3)
        let line = current ? cards.first { $0.id == id } : session.flatMap { earlierCards[$0]?.first { $0.id == id } }
        switch line?.speech {
        case .waiting?, .speaking?: return .saying
        case .said?: return .said
        case .stopped?: return .stopped
        case nil: return .over
        }
    }

    /// (w16, CO2) The proposals a page draws open in its conversation, by id: only this session's, since proposal ids
    /// start again at p1 in every session (`offerState` holds them by session), so an earlier session's p1 on the page
    /// is never taken for a new p1 the room offers.
    func openOffers(_ messages: [ChatMessage]) -> Set<String> {
        Set(messages.compactMap { message in
            guard let id = message.offer else { return nil }
            switch offerState(message) {
            case .waiting?, .saying?: return id
            default: return nil
            }
        })
    }

    /// (w16, CO2) Whether a proposal waits that a page with these messages does not draw: its bar then shows `ASK
    /// WAITING · CLOSE`.
    func asksElsewhere(_ messages: [ChatMessage]) -> Bool {
        let here = openOffers(messages)
        return proposals.contains { !here.contains($0.id) }
    }

    /// *(w14)* The reading to show: the newest, while the server reads energy for this session and it is on the record.
    var energyShown: EnergyReading? { energyState == .on && onRecord ? energy : nil }

    /// *(w14)* His answer to the reading shown: the room had more or less energy than it said. One answer per reading:
    /// the keys hold it and take no tap until the next reading. It goes as card feedback does (w7), with a ref of its
    /// own, again on every new link and after every `answerWait` until the server answers it.
    func answerEnergy(_ feedback: EnergyFeedback) {
        guard let reading = energyShown, energyAnswers[reading.id] == nil, !ending, let engine else { return }
        energyAnswers[reading.id] = feedback.rawValue
        let ref = "n" + UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        energyRefs[ref] = reading.id
        engine.react(["type": "energy_feedback", "id": reading.id, "feedback": feedback.rawValue, "ref": ref])
    }

    /// *(w14)* The switch in Tech: kept on the phone for every later session, and made true of the session on screen.
    func setEnergy(_ on: Bool) {
        energyWanted = on
        UserDefaults.standard.set(on, forKey: Self.energyKey)
        energySwitchSent = nil
        reconcileEnergy()
    }

    /// *(w14)* The phone's setting is the session's: whenever a `status` disagrees with it (his tap, a session started
    /// offline or before the change, a switch lost with the link), `energy_switch` goes, again at most every
    /// `energySwitchAgain` until a status agrees. A server that reads no energy is sent nothing.
    private func reconcileEnergy(now: Date = Date()) {
        guard energyState != .unavailable else { return }
        guard (energyState == .on) != energyWanted else {
            energySwitchSent = nil
            return
        }
        guard !ending, let engine else { return }
        if let sent = energySwitchSent, now.timeIntervalSince(sent) < Self.energySwitchAgain { return }
        energySwitchSent = now
        engine.switchEnergy(energyWanted)
    }

    /// *(w14)* An `error` naming an energy answer's ref: nothing was kept, so the reading takes an answer again.
    private func energyRefused(_ msg: [String: Any]) {
        guard let ref = msg["ref"] as? String, let id = energyRefs.removeValue(forKey: ref) else { return }
        energyAnswers[id] = nil
    }

    /// *(w14)* The technical view's line on the readings: who read the newest and how, or why there is none.
    var energyDetail: String {
        if energyState == .unavailable { return "not on this server" }
        return energy?.detail ?? "no reading yet"
    }

    /// *(w14)* An `energy` message: kept unless the reading held is as new or newer by `emitted_at` (the reading sent
    /// again on return may cross a live one).
    private func energyRead(_ msg: [String: Any]) {
        guard let reading = EnergyReading(msg) else { return }
        if let held = energy, held.id == reading.id || reading.emittedAt < held.emittedAt { return }
        energy = reading
    }

    /// True while a line is being said or waits to be.
    var speechOn: Bool { cards.contains { $0.speech == .speaking || $0.speech == .waiting } || !cardsSaying.isEmpty }

    /// Atin's tap on a line, or on the STOP key: the voice stops at once and drops what waits, every such line shows
    /// as stopped, and the server hears `react` stop for each. None was said in full, so no `spoken` follows.
    func stopSpeech() {
        for id in Array(cardsSaying.keys) { endCard(id) }   // (F61) a card's own line, or its press
        let lines = cards.indices.filter { cards[$0].speech == .speaking || cards[$0].speech == .waiting }
        guard !lines.isEmpty else { return }
        voice.stop()
        lastStop = Date()
        for i in lines {
            cards[i].speech = .stopped
            engine?.send(["type": "react", "id": cards[i].id, "verdict": "stop", "via": "phone"])
        }
    }

    /// Silences the voice (off the record, talk mode, an end): every line being spoken or waiting shows as stopped.
    private func silence() {
        for id in Array(cardsSaying.keys) { endCard(id) }   // (F61)
        voice.stop()
        for i in cards.indices where cards[i].speech == .speaking || cards[i].speech == .waiting {
            cards[i].speech = .stopped
        }
    }

    /// When the last stop tap came: a second quick tap on the same spot (a card moving into place) does nothing.
    private var lastStop: Date?
    static let stopGuard: TimeInterval = 0.8
    /// (SA1) How long STOP in a key's place takes no tap after the press that put it there: a double tap is over by
    /// then, and a STOP that looks live must answer a deliberate tap at once (the design keeper, Dec 3, 2:55 PM: the
    /// Menu's `closeGuard`). SAY OUT LOUD after a stop keeps `stopGuard`.
    static let pressGuard: TimeInterval = SheetMotion.closeGuard
    /// A line still speaking after this long is taken as cut off (iOS stopped it without telling).
    private static let speakingLimit: TimeInterval = 60

    /// True while a listener request is in flight (its `thinking` came, its `done` has not).
    func thinking(at now: Date) -> Bool {
        requests.contains { $0.inFlight(at: now) }
    }

    /// Whether this phone has reported message `id` as rendered (the probes read it).
    func hasReported(_ id: String) -> Bool { reported.contains(id) }

    /// The phone has drawn message `id` (a transcript line in its transcript, a card or proposal on screen).
    func rendered(_ id: String) {
        guard !reported.contains(id) else { return }
        reported.insert(id)
        engine?.send(["type": "rendered", "id": id])
    }

    /// (w13) A person card's photo starts loading when the card comes, so it has drawn by the time he sees it; after
    /// `photoWait` it is left out and the card shows without it. Keyed by the card's key.
    func loadPhoto(_ card: Card, key: String) {
        guard photos[key] == nil else { return }
        guard let url = card.photoURL else {
            photoSettled(key, nil)
            return
        }
        photos[key] = .loading
        let session = epoch
        let load = Task { [weak self] in
            let image = await Self.fetchPhoto(url, timeout: Self.photoWait)
            guard let self, self.epoch == session, case .loading? = self.photos[key] else { return }
            self.photoSettled(key, image)
        }
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(Self.photoWait))
            guard let self, self.epoch == session, case .loading? = self.photos[key] else { return }
            load.cancel()
            self.photoSettled(key, nil)
        }
    }

    private func photoSettled(_ key: String, _ image: UIImage?) {
        photos[key] = image.map { CardPhoto.drawn($0) } ?? CardPhoto.none
        if renderWhenDrawn.remove(key) != nil { rendered(key) }
    }

    nonisolated private static func fetchPhoto(_ url: URL, timeout: TimeInterval) async -> UIImage? {
        var request = URLRequest(url: url)
        request.timeoutInterval = timeout
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              (response as? HTTPURLResponse)?.statusCode == 200,
              let image = UIImage(data: data) else { return nil }
        return await image.byPreparingForDisplay()
    }

    /// A photo that has not drawn by then is left out: the card shows without it.
    nonisolated private static let photoWait: TimeInterval = 3

    /// A path (`photo_url`, w7 the dossier) on the server's own origin: `wss` is `https`, `ws` is `http`.
    private func originURL(_ path: String) -> URL? {
        guard var origin = URLComponents(url: server, resolvingAgainstBaseURL: false) else { return nil }
        origin.scheme = origin.scheme == "ws" ? "http" : origin.scheme == "wss" ? "https" : origin.scheme
        origin.path = "/"
        origin.query = nil
        origin.fragment = nil
        return origin.url.flatMap { URL(string: path, relativeTo: $0)?.absoluteURL }
    }

    // MARK: (w13) the feed

    /// (w13) The Transcript's rows: the lines heard, and this session's conversations, in order of time.
    var transcriptRows: [TranscriptRow] {
        var rows: [TranscriptRow] = []
        var last: String?                 // the voice of the line before; nil when none was told for it
        for (index, line) in lines.enumerated() {
            var row = TranscriptRow(id: line.id, at: line.emittedAt, text: line.text)
            row.name = line.speakerName
            if let name = line.speakerName {
                if index == 0 || line.speaker != last {
                    row.speaker = line.speaker == "atin" ? "You" : name
                    row.isAtin = line.speaker == "atin"
                }
            } else if last != nil {
                // (W13 Diarization) A line whose voice was not told, after one whose voice was: it says so, so
                // it is not read as the voice above. The next line with a voice names it again.
                row.speaker = "Unsure"
                row.unsure = true
            }
            last = line.speakerName == nil ? nil : line.speaker
            rows.append(row)
        }
        let who = agent.displayName
        let since = sessionBegan ?? .distantPast
        for thread in threads.values {
            for message in thread.messages where message.at >= since {
                // (w13) The agent kept with the message, else the one on screen.
                let name = message.author?.displayName ?? who
                rows.append(TranscriptRow(id: "chat." + message.id, at: message.at, text: message.text,
                                          tag: message.role == .you ? "You → \(name)" : name))
            }
        }
        return rows.sorted { $0.at < $1.at }
    }

    /// The day's cards he has not closed, newest first: this session's, then each earlier session's, the line between
    /// two sessions over the newest card of the one that ended. Answers filed in a card's conversation are not here.
    var feed: [FeedEntry] {
        var out = cards.reversed().filter { !closed.contains($0.id) }.map { FeedEntry(key: $0.id, card: $0, session: nil) }
        for (i, session) in earlier.enumerated().reversed() {
            let shown = (earlierCards[session.id] ?? []).reversed().filter { !closed.contains(Self.key(session.id, $0.id)) }
            guard !shown.isEmpty else { continue }
            var entries = shown.map { FeedEntry(key: Self.key(session.id, $0.id), card: $0, session: session.id) }
            let next = i + 1 < earlier.count ? earlier[i + 1].startedAt : sessionBegan
            entries[0].mark = Self.mark(ended: session.endedAt, next: next)
            out += entries
        }
        return out
    }

    /// The feed's newest card, by key.
    var newest: String? { feed.first?.key }

    /// An earlier session's card's key.
    static func key(_ session: String, _ id: String) -> String { "\(session)/\(id)" }

    /// `SESSION ENDED 14:31 · NEW SESSION 14:35`, the end left out when the phone does not have it.
    static func mark(ended: Date?, next: Date?) -> String {
        let parts = [ended.map { "Session ended \(Clock.hm($0))" }, next.map { "New session \(Clock.hm($0))" }]
        return parts.compactMap { $0 }.joined(separator: " · ").uppercased()
    }

    /// The card with this key, this session's or an earlier one's.
    func card(for key: String) -> Card? {
        if let card = cards.first(where: { $0.id == key }) { return card }
        guard let (session, id) = Self.split(key) else { return nil }
        return earlierCards[session]?.first { $0.id == id }
    }

    /// An earlier session's key as its session and card id; nil for this session's.
    static func split(_ key: String) -> (String, String)? {
        guard let slash = key.firstIndex(of: "/") else { return nil }
        return (String(key[..<slash]), String(key[key.index(after: slash)...]))
    }

    /// True for an earlier session's card: read only where the server is concerned.
    func isEarlier(_ key: String) -> Bool { Self.split(key) != nil }

    /// A card of his own conversation begun on the listening page, *(w15)* an ask for no AIs, or *(w22 D3)* a FEEDBACK
    /// key's confirmation (`fb-<ref>`, no card of the session's): never rated, never reported rendered.
    static func isLocal(_ id: String) -> Bool {
        id.hasPrefix("y") || id.hasPrefix("fb-") || id.hasPrefix(NoAIsAsk.idPrefix)
    }

    /// No animation under Reduce Motion or FAMILIAR_STILL.
    var still: Bool { config.still || UIAccessibility.isReduceMotionEnabled }

    /// True for `feedGuard` after the feed moved a card into view by itself (a card or a line arriving): a tap aimed
    /// at the card that was there never lands on the one that took its place. His own ✕, UNDO and LATEST set none.
    var feedGuarded: Bool {
        feedMovedAt.map { Date().timeIntervalSince($0) < Self.feedGuard } ?? false
    }

    /// (w13, RF1) Rule 8 for a tap on `key`'s card: inside the guard, unless the move left that card where it was.
    func feedGuards(_ key: String) -> Bool {
        guard feedGuarded else { return false }
        guard let still = feedStill, still.at == feedMovedAt else { return true }
        return !still.keys.contains(key)
    }
    static let feedGuard: TimeInterval = 0.8

    /// A card came (rules 6, 7 and 10): at the newest end it comes into view at the top and the earlier cards move
    /// down; moved back, or with a side waiting for its reason on the card in view, nothing moves and LATEST counts
    /// it. A line about to be said always comes into view.
    private func arrive(_ card: Card, spoken: Bool = false) {
        // (w22) A card about a press goes under that press's `mark` card, while the feed still holds it.
        if !card.isHighlightKept, let press = card.highlight,
           let mark = cards.firstIndex(where: { $0.isHighlightKept && $0.highlight == press }),
           !closed.contains(cards[mark].id) {
            thread(card, under: mark)
            return
        }
        let atEnd = surfaced == nil || surfaced == newest
        let waiting = surfaced.map { sends[$0]?.state == .choosing } ?? false
        lastCardAt = Date()
        // Under a card's page nothing in the feed moves: CLOSE returns to the card he opened. (w13) Nor under the Menu's
        // sheet, which covers the whole screen as a page does (spec 731fcb0).
        guard page == nil, drawer == nil, spoken || (atEnd && !waiting) else {
            cards.append(card)
            missed += 1
            saveFeed()
            return
        }
        let change = {
            if let current = self.surfaced { self.markRead(current) }
            self.cards.append(card)
            self.surfaced = card.id
            self.missed = 0
            self.feedMovedAt = Date()
            self.feedStill = nil   // (RF2) every card moved
        }
        // From the listening page it is simply there.
        if surfaced != nil && !still { withAnimation(.easeOut(duration: 0.2)) { change() } } else { change() }
        saveFeed()
    }

    /// *(w22)* A card about a HIGHLIGHT press takes its place right under the press's `mark` card (`cards[mark]`), after
    /// any already there: before it in `cards`, which run oldest first. The card in view stays in view; from the
    /// listening page the `mark` card comes into view with it. LATEST counts it only when it went in over the card in
    /// view. A tap on a card it moved down waits, as after any move (rule 8).
    private func thread(_ card: Card, under mark: Int) {
        var at = mark
        while at > 0, cards[at - 1].highlight == cards[mark].highlight { at -= 1 }
        let head = cards[mark].id
        let view = surfaced.flatMap { key in feed.firstIndex { $0.key == key } }
        lastCardAt = Date()
        cards.insert(card, at: at)
        let place = feed.firstIndex { $0.key == card.id } ?? 0
        if page == nil, drawer == nil {
            if surfaced == nil {
                surfaced = head
                feedMovedAt = Date()
                feedStill = nil
            } else if let view, view < place {
                // The cards under its place moved down; those over it stayed where they were.
                var stayed = Set(feed.prefix(place).map(\.key))
                if feedGuarded { stayed.formIntersection(feedStill.flatMap { $0.at == feedMovedAt ? $0.keys : nil } ?? []) }
                let now = Date()
                feedMovedAt = now
                feedStill = (now, stayed)
            }
        }
        if let view, place <= view { missed += 1 }
        feedLog.notice("threaded \(card.id, privacy: .public) under \(head, privacy: .public)")
        saveFeed()
    }

    /// The feed came to rest by his hand on `key` (nil: the listening page): the card he left is read.
    func feedRested(_ key: String?) {
        feedLog.notice("rested \(key ?? "listening", privacy: .public) over \(self.surfaced ?? "listening", privacy: .public)")
        guard key != surfaced else { return }
        if let current = surfaced { markRead(current) }
        surfaced = key
        if key == nil || key == newest { missed = 0 }
    }

    /// `feed.latest`'s words (rule 9): `↑ LATEST` while a card other than the newest is in view, `↑ 2 NEW` when cards
    /// came meanwhile (`←` with the cards sideways); *(the Merge Captain's review of 49b7993, R9)* `↑ LEAVE?` while an
    /// ask he has not answered waits above the card in view.
    var latestLabel: String {
        let arrow = settings.cards == .sideways ? "←" : "↑"
        if askAbove != nil { return "\(arrow) \(RulesText.askAbove)".uppercased() }
        return "\(arrow) \(missed > 0 ? "\(missed) new" : "Latest")".uppercased()
    }

    /// *(w15, R9)* This session's newest ask he has not answered, when it lies above the card in view (newer, so out
    /// of view): moved back when it came, nothing in the feed moved (rules 6 and 7), so LATEST says it and lands on it.
    var askAbove: String? {
        guard let surfaced, surfaced != newest else { return nil }
        let list = feed
        guard let here = list.firstIndex(where: { $0.key == surfaced }) else { return nil }
        return list[..<here].first { $0.card.ask != nil && $0.card.ask?.answer == nil && !isEarlier($0.key) }?.key
    }

    /// (w13) ✕ CLOSE or a drag up on the Menu's sheet. A card that came under it waits on LATEST, which the listening
    /// page has no place for: closed there, the newest comes into view, as it would have with the sheet away.
    func closeMenu() {
        drawer = nil
        if page == nil, surfaced == nil, missed > 0 { jumpToLatest() }
    }

    /// (w16) A tap on what it hears (Atin, Thu Dec 3, 10:09 AM: "Tap the words at the top that are appearing to have
    /// it slide down and show me a transcript"): the Transcript, in the Menu's sheet, straight from the live screen.
    /// The recording and the feed are left as they are. *(w15)* Never while the band's face is the no-AIs notice
    /// (`NoAIsFace`): that face has no words to tap, and its keys are his answer, never the Transcript.
    func openTranscriptFromWords() {
        guard drawer == nil, page == nil, !leave.isOpen, onRecord || noAIs == nil else { return }
        feedLog.notice("words tapped: the transcript opens")
        drawer = .transcript
    }

    /// LATEST: to the newest card; *(w15, R9)* to an ask he has not answered first, while one waits above the card in
    /// view (the cards after it are still counted).
    func jumpToLatest() {
        if let ask = askAbove {
            if let current = surfaced { markRead(current) }
            surfaced = ask
            missed = min(missed, feed.firstIndex { $0.key == ask } ?? 0)
            return
        }
        guard let target = newest, target != surfaced else { return }
        if let current = surfaced { markRead(current) }
        surfaced = target
        missed = 0
    }

    /// A card whole on screen in the feed with nothing over the stage, or its page open: read unless it is the card in
    /// view; this session's is `rendered`, a person's once its photo has drawn or its wait is out (an earlier
    /// session's never: the server has had it).
    func seen(_ key: String) {
        if card(for: key)?.isPending == true { return }   // (w13, F60) no card of the server's: nothing to report
        if key != surfaced { markRead(key) }
        guard let card = card(for: key) else { return }
        guard !isEarlier(key), !Self.isLocal(key) else {
            if card.person != nil { loadPhoto(card, key: key) }
            return
        }
        guard card.person != nil else {
            rendered(key)
            return
        }
        switch photos[key] {
        case nil:
            renderWhenDrawn.insert(key)
            loadPhoto(card, key: key)
        case .loading?:
            renderWhenDrawn.insert(key)
        default:
            rendered(key)
        }
    }

    func markRead(_ key: String) {
        if let i = cards.firstIndex(where: { $0.id == key }) {
            guard !cards[i].read else { return }
            cards[i].read = true
            saveFeed()
        } else if let (session, id) = Self.split(key), let i = earlierCards[session]?.firstIndex(where: { $0.id == id }) {
            guard earlierCards[session]?[i].read == false else { return }
            earlierCards[session]?[i].read = true
            saveEarlier(session)
        }
    }

    /// A tap on a card in the feed: a line being said stops; any other card opens its page.
    func tapCard(_ key: String) {
        if card(for: key)?.isPending == true { return }   // (w13, F60) a pending card has no page
        if let lastStop, Date().timeIntervalSince(lastStop) < Self.stopGuard { return }
        if card(for: key)?.ask != nil { return }   // (w15) an ask card has no page: a tap off its keys does nothing
        if let card = card(for: key), card.speech == .speaking || card.speech == .waiting, !isEarlier(key) {
            stopSpeech()
            return
        }
        // (SA2) A card whose own line he pressed, waits or is said: the tap stops it, as on a spoken line, and opens
        // nothing.
        if cardsSaying[key] != nil, !isEarlier(key) {
            endCard(key)
            return
        }
        guard !feedGuards(key) else { return }
        openPage(key)
    }

    /// ✕: the card leaves the feed and nothing is sent about it; the next earlier card takes its place (the next newer
    /// when there is none, else the listening page). UNDO shows for `undoFor`. A line being said stops. No guard
    /// after it: clearing several is tap, tap, tap.
    func close(_ key: String) {
        guard !feedGuards(key), card(for: key)?.isPending != true else { return }   // (w13, F60) a pending card has no ✕
        // (w15) ✕ on an ask not yet answered is STAY; answered, it closes as any card.
        if let ask = card(for: key)?.ask, ask.answer == nil, !isEarlier(key) {
            stayForAsk(key)
            return
        }
        let list = feed
        guard let i = list.firstIndex(where: { $0.key == key }) else { return }
        if let card = card(for: key), card.speech == .speaking || card.speech == .waiting, !isEarlier(key) {
            stopSpeech()
        }
        if !isEarlier(key) { endCard(key) }   // (SA2) its own line, pressed or said, stops with it
        closed.insert(key)
        markRead(key)
        if surfaced == key {
            surfaced = i + 1 < list.count ? list[i + 1].key : i > 0 ? list[i - 1].key : nil
        }
        feedLog.notice("closed \(key, privacy: .public); in view \(self.surfaced ?? "listening", privacy: .public)")
        undo = key
        let session = epoch
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(Self.undoFor))
            guard let self, self.epoch == session, self.undo == self.current(key) else { return }
            self.undo = nil
        }
        keep(key)
    }
    static let undoFor: TimeInterval = 5

    /// UNDO: the card just closed is back, and in view.
    func undoClose() {
        guard let key = undo else { return }
        undo = nil
        closed.remove(key)
        if let current = surfaced, current != key { markRead(current) }
        surfaced = key
        if key == newest { missed = 0 }
        keep(key)
    }

    /// (w13) A card takes the place of this session's card at `i` (`card.replaces`, Jev's writer's card after the quick
    /// one), in place: the same place in the feed, no card added, nothing counted on LATEST, the card in view the same.
    /// What he did to the old card stays with the new one: closed, his rating (with the old card's id, the one it went
    /// with: it was given to its words; a side waiting for its reason holds the new card back until it goes), its
    /// conversation and a question on its way, a draft, UNDO, and its page, which shows the new card. The new words are
    /// unread unless its page is open; the old card's MORE is dropped and asked again for the new one. Only the new
    /// card is kept on the phone.
    private func replace(at i: Int, with card: Card) {
        let old = cards[i].id, new = card.id
        if cards[i].isPending {                           // (w13, F60) the first card of the moment: QUIET starts again
            lastCardAt = Date()
            countedPending.remove(cards[i].id)            // (J5) LATEST's count is the new card's now
        }
        var card = card
        card.read = page == old && cards[i].read
        cards[i] = card
        raw[old] = nil
        replaced[old] = new
        func move<Value>(_ map: inout [String: Value]) {
            if let value = map.removeValue(forKey: old) { map[new] = value }
        }
        move(&feedback)
        move(&sends)
        move(&threads)
        move(&drafts)
        // (w22 D3) Where the draft is going goes with it: FEEDBACK stays on under his words on the new card's page.
        if draftsForCaptain.remove(old) != nil { draftsForCaptain.insert(new) }
        move(&cardsSaying)   // (SA5) a press or a line being said keeps STOP under the new words
        if case .coming? = mores.removeValue(forKey: old) { engine?.forget(more: old) }
        photos[old] = nil
        renderWhenDrawn.remove(old)
        if closed.remove(old) != nil { closed.insert(new) }
        if undo == old { undo = new }
        for (ref, key) in asked where key == old { asked[ref] = new }
        asking = asking.map { $0.key == old ? Asking(ref: $0.ref, key: new, at: $0.at, say: $0.say, out: $0.out,
                                                     clock: $0.clock) : $0 }
        // Rule 8: a tap aimed at the old card, or at one below it that its new height moved, never lands on the new
        // one or on another card; nor on the page's keys when its words change under them. (RF1) The cards over it
        // stay where they were when it is the card in view or under it; over the card in view, the feed may hold
        // that card and move the others, so every card is taken as moved.
        if page == nil, !closed.contains(new) {
            let held = surfaced.map { s in s == old ? i : cards.firstIndex { $0.id == s } ?? -1 } ?? cards.count
            var stayed: Set<String> = i <= held ? Set(cards[(i + 1)...].map(\.id)) : []
            // (RF2) Inside a guard still running, a card the earlier move moved stays guarded: only the cards both
            // moves left where they were take a tap (after an arrival or a spoken line, none).
            if feedGuarded { stayed.formIntersection(feedStill.flatMap { $0.at == feedMovedAt ? $0.keys : nil } ?? []) }
            let at = Date()
            feedMovedAt = at
            feedStill = (at, stayed)
        }
        if surfaced == old {
            surfaced = new
            // In view with nothing over the stage, the new card is drawn where the old one was.
            if page == nil, drawer == nil { seen(new) }
        }
        if page == old {
            page = new
            pageChangedAt = Date()
            seen(new)
            askMore(new)
        }
        feedLog.notice("replaced \(old, privacy: .public) by \(new, privacy: .public) in place")
        saveFeed()
    }

    /// (w13, F60) Jev's gate opened and its request is being written: a card waits at the newest end, as any card comes
    /// (in view at the newest end; moved back, or under a page, LATEST counts it), until a card takes its place
    /// (`replaces` naming the request) or the request ends with none. Never twice, never once a card took its place,
    /// never while the session ends, and never longer than the server's own bound (`pendingFor`).
    private func pend(_ id: String, at: Date, jev: JevMoment) {
        // A reconnect brings the `thinking` of each request still under way again (`listener_state`): after a relaunch
        // `replaced` is empty, but the card kept on the phone still names the request it took the place of.
        // Only a gate makes one, in either mode (talk is the Menu's Spoken lines NEVER, where Jev's cards come too);
        // never off the record.
        guard !ending, onRecord else { return }
        guard !cards.contains(where: { $0.id == id || $0.replaces == id }), replaced[id] == nil else { return }
        var card = Card(id: id, kind: Card.pending, text: Self.jevQuestion, emittedAt: at, person: nil, photoURL: nil)
        card.jev = jev
        feedLog.notice("pending \(id, privacy: .public): Jev's gate opened")
        let quiet = lastCardAt
        let before = missed
        arrive(card)
        if missed > before { countedPending.insert(id) }   // (J5) LATEST counts it
        lastCardAt = quiet   // the top line's QUIET counts from the last card of the day
        let session = epoch
        let limit = pendingFor
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(limit))
            guard let self, self.epoch == session else { return }
            self.unpend(id, why: "its time ran out")
        }
    }
    static let jevQuestion = "Which of these just happened?"
    /// How long a pending card waits with no card in its place and no word. A gate request with no typed line ends
    /// within the writer's bound: the research deadline (`research.DEADLINE`, 20 s) and a 3 s stall past it (J4, the
    /// review of a28a3f6; it would not hold were the research deadline raised past about 26 s). A probe shortens it.
    var pendingFor: TimeInterval = 30

    /// (w13, F60) The gate request ended with no card in the pending card's place, or its time ran out: the card goes
    /// as a closed card goes, with no UNDO, and leaves nothing. In view, the next earlier card takes its place (rule 8's
    /// guard after it); (J5) LATEST counts one less only if it counted this one.
    private func unpend(_ id: String, why: String = "its request ended with no card") {
        guard let i = cards.firstIndex(where: { $0.id == id && $0.isPending }) else { return }
        let list = feed
        if surfaced == id, let j = list.firstIndex(where: { $0.key == id }) {
            surfaced = j + 1 < list.count ? list[j + 1].key : j > 0 ? list[j - 1].key : nil
            if page == nil { feedMovedAt = Date() }
        }
        if countedPending.remove(id) != nil, missed > 0 { missed -= 1 }
        cards.remove(at: i)
        // (J1) A new chat's own card goes in where the newest card was when its page opened: one fewer now.
        if let base = newChatBase, i < base { newChatBase = base - 1 }
        wentByItself.insert(id)
        feedLog.notice("pending \(id, privacy: .public) gone: \(why, privacy: .public)")
    }

    /// (w13, F60, J3) Off the record, no card waits: every pending card goes at once.
    private func unpendAll(_ why: String) {
        for id in cards.filter(\.isPending).map(\.id) { unpend(id, why: why) }
    }

    /// (w13, F60, J2) A card that left the feed by itself (a pending card), not by his ✕: the feed's view never takes
    /// a drag or a fling from him for it.
    func leftByItself(_ key: String) -> Bool { wentByItself.contains(key) }
    @ObservationIgnored private var wentByItself: Set<String> = []

    /// The cards of the day so far, for a count: (w13, F60) a pending card is none.
    var cardCount: Int { cards.reduce(0) { $0 + ($1.isPending ? 0 : 1) } }

    /// (w13) The card held back while he chose a reason on `old` takes its place, now that his choice has settled.
    private func releaseHeld(_ old: String) {
        guard let card = held.removeValue(forKey: old), let i = cards.firstIndex(where: { $0.id == old }) else { return }
        replace(at: i, with: card)
    }

    /// (w13) True for `feedGuard` after a card took the place of the one whose page is open.
    var pageGuarded: Bool {
        pageChangedAt.map { Date().timeIntervalSince($0) < Self.feedGuard } ?? false
    }

    /// (w13) The id a card of this session has now: that of the card that took its place, if one did.
    private func current(_ id: String) -> String { replaced[id].map(current) ?? id }

    // MARK: (w13) a card's page

    /// The card whose page is open, if it is a card.
    var pageCard: Card? { page.flatMap { $0 == Self.newChat ? nil : card(for: $0) } }

    /// *(w22)* The page the band's CHAT key opened: it was opened to type, so its keyboard comes up with it. A page
    /// opened by a tap on its card, or by READ ALL, is opened to be read.
    @ObservationIgnored var typingPage: String?

    /// *(w22)* The band's CHAT key: the page of the card in view (on the listening page, a page of its own), to type.
    func openChat() {
        openPage(surfaced)
        typingPage = page
    }

    /// A card's page over the whole screen (nil: CHAT on the listening page, a conversation of its own): it is read,
    /// rendered, its conversation's replies seen; a person's dossier and a card of words' MORE are asked for.
    func openPage(_ key: String?) {
        typingPage = nil
        drawer = nil
        // (w15) An ask card has no page: CHAT with it in view opens a conversation of his own. (w13, F60) Nor has a
        // pending card: CHAT over it opens a page of its own, as on the listening page (a tap on it does nothing,
        // `tapCard`).
        let key = key.flatMap { k in card(for: k)?.ask == nil && card(for: k)?.isPending != true ? k : nil }
        guard let key else {
            page = Self.newChat
            // (J6) over the newest card of the day, not a pending card: what takes a pending card's place came after
            // the page opened, so it stays above his chat and LATEST counts it
            newChatBase = (cards.lastIndex(where: { !$0.isPending }) ?? -1) + 1
            return
        }
        guard let card = card(for: key) else { return }
        page = key
        seen(key)
        markRead(key)
        if threads[key]?.fresh == true {
            threads[key]?.fresh = false
            keep(key)
        }
        renderReplies(key)
        if let slug = card.person?.slug { loadDossier(slug) }
        if card.person != nil, photos[key] == nil { loadPhoto(card, key: key) }
        askMore(key)
    }

    func closePage() {
        if page != nil { pageClosedAt = Date() }
        page = nil
    }

    /// The replies on a page that is open are rendered (the answers this session's server sent).
    private func renderReplies(_ key: String) {
        guard let sessionID, let messages = threads[key]?.messages else { return }
        for message in messages where message.role != .you && message.id.hasPrefix(sessionID + "/") {
            rendered(String(message.id.dropFirst(sessionID.count + 1)))
        }
    }

    /// A question on a card's page (nil: on the listening page, where his words become a card of their own, the
    /// newest when the page opened; a card that came while it was open stays above it and is counted on LATEST, as
    /// under any page): a `say` with its ref and the card as its subject. True when it went out; off the record nothing is
    /// sent and the caller keeps the draft. *(w16)* A key with no card (a person's page from the Schedule: ASK FAMILIAR on
    /// a named work there) has no conversation to file it in: it goes as that page's box sends a line (`askAbout`), the
    /// newest card, and the page and the Schedule give way to its conversation (Fable's review of f1b11ca, 1).
    @discardableResult
    func ask(_ text: String, on key: String?) -> Bool {
        if let key, card(for: key) == nil { return askAbout("", text) }
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, onRecord, !ending, let engine else { return false }
        let ref = "q" + UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        var message: [String: Any] = ["type": "say", "text": trimmed, "ref": ref]
        let target: String
        if let key, let card = card(for: key) {
            target = key
            message["about"] = card.about
        } else {
            ownCount += 1
            let id = "y\(ownCount)"
            let own = Card(id: id, kind: "chat", text: trimmed, emittedAt: Date(), person: nil, photoURL: nil, read: true)
            raw[id] = Self.encode(["type": "card", "id": id, "kind": "chat", "text": trimmed,
                                   "emitted_at": Clock.stamp(own.emittedAt)])
            if let current = surfaced { markRead(current) }
            let at = min(newChatBase ?? cards.count, cards.count)
            cards.insert(own, at: at)
            newChatBase = nil
            surfaced = id
            missed = cards.count - 1 - at
            countedPending = Set(cards[(at + 1)...].filter(\.isPending).map(\.id))   // (J5) counted above his chat
            target = id
            page = id
        }
        drafts[key ?? Self.newChat] = nil
        // (w13) Kept by its ref until something settles it, with the feed, and sent by the engine on this link or the
        // next. Its time starts when it has gone out on a live link (`sayWent`).
        let say = Self.encode(message)
        asking.append(Asking(ref: ref, key: target, at: Date(), say: say))
        var thread = threads[target] ?? ChatThread()
        thread.messages.append(ChatMessage(id: ref, role: .you, text: trimmed, at: Date(), agent: agent.rawValue))
        threads[target] = thread
        asked[ref] = target
        syncWait(target)
        engine.say(say, ref: ref)
        keep([target])
        return true
    }

    /// (w16) A line typed on a person's page opened from the Schedule. It belongs to no card, so it goes as CHAT's
    /// own line (`ask` with no card) and says whose page it was typed on: `About June Abernathy-Qi: <his words>`,
    /// shown that way in CHAT (the design keeper, Thu Dec 3). Its conversation's page then shows in the feed's place,
    /// so the person's page and the Schedule give way to it, and opens with the keyboard down (its SEND put it down so
    /// the answer has room). False when nothing went (off the record, no session, nothing typed): the page stays, with
    /// what he typed. `person` empty: the line goes as typed (ASK FAMILIAR's question already names whose page it was).
    @discardableResult
    func askAbout(_ person: String, _ text: String) -> Bool {
        let typed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let name = person.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !typed.isEmpty else { return false }
        // CHAT's own unsent draft is not this line's to clear, and its card is the newest in the feed wherever CHAT's
        // empty page last stood.
        let unsent = drafts[Self.newChat], base = newChatBase
        newChatBase = nil
        guard ask(name.isEmpty ? typed : "About \(name): \(typed)", on: nil) else {
            newChatBase = base
            return false
        }
        drafts[Self.newChat] = unsent
        scheduleView.page = nil
        drawer = nil
        quietPage = page
        return true
    }

    /// A card or proposal that settles a question asked on a page (its `ref`): it goes in that card's conversation,
    /// never in the feed. True when it was one.
    /// (w13) One answer may settle questions asked on several pages (its `ref` and `refs`): it goes in each of their
    /// conversations, once, and settles each. (w16) `offer`: it is a proposal, whose SAY IT the page draws under it.
    private func fileAnswer(_ msg: [String: Any], id: String, text: String, notice: Bool, offer: Bool = false) -> Bool {
        let refs = SessionEngine.refs(msg).filter { asked[$0] != nil }
        guard !refs.isEmpty else { return false }
        let qualified = Self.key(sessionID ?? "", id)
        var keys: [String] = []
        for ref in refs where !keys.contains(asked[ref]!) { keys.append(asked[ref]!) }
        for key in keys {
            var thread = threads[key] ?? ChatThread()
            guard !thread.messages.contains(where: { $0.id == qualified }) else { continue }
            let mine = refs.filter { asked[$0] == key }
            let asker = thread.messages.last { $0.role == .you && mine.contains($0.id) }?.agent
            thread.messages.append(ChatMessage(id: qualified, role: notice ? .notice : .agent, text: text,
                                               at: Self.date(msg["emitted_at"]), replyTo: mine.last,
                                               agent: msg["agent"] as? String ?? asker ?? agent.rawValue,
                                               offer: offer ? id : nil,
                                               kind: offer || notice ? nil : msg["kind"] as? String,   // (SA4)
                                               person: Self.person(msg["person"]).map {   // (w21) a person answered
                                                   ChatPerson(slug: $0.slug, name: $0.name, oneLine: RichText.plain($0.oneLine))
                                               },
                                               strike: notice ? StrikeOffer(msg["strike"]) : nil))   // (d3) typed ask
            thread.fresh = page != key
            threads[key] = thread
            replied(key)
        }
        settle(refs)
        for key in keys { syncWait(key) }   // each waits for the newest question it still has on its way, if any
        if let page, keys.contains(page) { rendered(id) }
        keep(Set(keys))
        return true
    }

    /// (w13) How long a question out on a live link, on the record, waits for its answer before his card says none
    /// came, with ASK AGAIN (a probe shortens it). 45 s: the server gives up at its own deadline (25 s,
    /// FAMILIAR_ANSWER_DEADLINE) and settles the question with a notice; this is for the answer or notice that never
    /// reached the phone, with room for the server's close and a slow link, and it is MORE's wait too.
    var chatWait: TimeInterval = 45

    /// (w13) The refs of the questions the engine keeps to send again (the probes read it).
    var saysWaiting: [String] { engine?.saysWaiting ?? [] }

    /// (w13) What the question on the open page (or the newest one) is doing, in a word.
    var waitWord: String { waitWord(for: page.flatMap { threads[$0]?.waiting } ?? asking.last?.ref) }

    /// (w13) `waiting for the link` (none, or not named yet), `paused` (off the record), `sending` (live, not out yet),
    /// or `thinking`.
    func waitWord(for ref: String?) -> String {
        if link != .live { return "waiting for the link" }
        if !onRecord { return "paused" }
        if let ref, let ask = asking.first(where: { $0.ref == ref }), !ask.out { return "sending" }
        return "thinking"
    }

    /// (w13) The question with this ref went out on the link there is now: its time runs (on the record).
    func sayWent(_ ref: String) {
        guard let i = asking.firstIndex(where: { $0.ref == ref }), !asking[i].out else { return }
        asking[i].out = true
        refreshWaits()
    }

    /// (w13) These questions are settled: the engine sends them no more, and each card waits for the newest left.
    private func settle(_ refs: [String]) {
        let gone = asking.filter { refs.contains($0.ref) }
        guard !gone.isEmpty else { return }
        asking.removeAll { refs.contains($0.ref) }
        for ask in gone { engine?.forget(say: ask.ref) }
        for key in Set(gone.map(\.key)) { syncWait(key) }
        scheduleDeadline()
    }

    /// (w13) No answer will come: his card says why under the question, with ASK AGAIN, and it is never sent again.
    /// While the session goes on (`replied`), its card comes back if he closed it, as for an answer.
    private func giveUp(_ ref: String, why: String, over: Bool = false) {
        guard let ask = asking.first(where: { $0.ref == ref }) else { return }
        var thread = threads[ask.key] ?? ChatThread()
        let asker = thread.messages.first { $0.id == ref }?.agent
        thread.messages.append(ChatMessage(id: "phone/" + ref, role: .notice, text: why, at: Date(), replyTo: ref,
                                           agent: asker ?? agent.rawValue))
        thread.fresh = page != ask.key
        threads[ask.key] = thread
        if !over { replied(ask.key) }
        settle([ref])
        keep([ask.key])
    }

    /// (w13) Every question still on its way, given up (End, or the session's end from the server): a card he closed
    /// stays closed, the session being over.
    private func giveUpAll(_ why: String) {
        for ask in asking { giveUp(ask.ref, why: why, over: true) }
    }

    /// (w13) A reply to his question came (an answer, or why none will): with its page closed the card is unread, and
    /// one he closed while the question waited comes back into the feed where it was, UNDO gone. The feed does not
    /// move; LATEST counts it when it is above the card in view (the spec's card page: a reply "marks the card unread").
    private func replied(_ key: String) {
        if page != key { markUnread(key) }
        guard closed.remove(key) != nil else { return }
        if undo == key { undo = nil }
        let list = feed
        if let current = surfaced, let back = list.firstIndex(where: { $0.key == key }),
           let shown = list.firstIndex(where: { $0.key == current }), back < shown {
            missed += 1
        }
        feedLog.notice("back \(key, privacy: .public) on its reply; in view \(self.surfaced ?? "listening", privacy: .public)")
    }

    private func markUnread(_ key: String) {
        if let i = cards.firstIndex(where: { $0.id == key }) {
            cards[i].read = false
        } else if let (session, id) = Self.split(key), let i = earlierCards[session]?.firstIndex(where: { $0.id == id }) {
            earlierCards[session]?[i].read = false
        }
    }

    /// (w13) An `error` with a question's ref: the server will not answer it, and his card says why.
    private func sayRefused(_ msg: [String: Any]) {
        guard let ref = msg["ref"] as? String, asking.contains(where: { $0.ref == ref }) else { return }
        let why = (msg["message"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? (msg["code"] as? String)?.replacingOccurrences(of: "_", with: " ") ?? "the server refused it"
        giveUp(ref, why: why)
    }

    /// (w13) A card's conversation waits for the newest of its questions still on their way, and shows that one's time.
    private func syncWait(_ key: String) {
        guard threads[key] != nil else { return }
        let newest = asking.last { $0.key == key }
        if threads[key]?.waiting != newest?.ref { threads[key]?.waiting = newest?.ref }
        if threads[key]?.since != newest?.clock { threads[key]?.since = newest?.clock }
    }

    /// (w13) A question's time runs only while it is out on a live link, on the record, in a session not ending: it
    /// stops when the link drops (and starts again when the question goes again) or he goes off the record.
    private func refreshWaits() {
        let runs = link == .live && onRecord && !ending
        let now = Date()
        for i in asking.indices {
            if runs && asking[i].out {
                if asking[i].clock == nil { asking[i].clock = now }
            } else if asking[i].clock != nil {
                asking[i].clock = nil
            }
        }
        for key in Set(asking.map(\.key)) { syncWait(key) }
        scheduleDeadline()
    }

    /// (w13) Wakes when the first running question's time is up, and gives up every one whose time is.
    private func scheduleDeadline() {
        askClock?.cancel()
        askClock = nil
        guard let first = asking.compactMap(\.clock).min() else { return }
        let wait = max(0, first.addingTimeInterval(chatWait).timeIntervalSinceNow) + 0.05
        let session = epoch
        askClock = Task { [weak self] in
            try? await Task.sleep(for: .seconds(wait))
            guard !Task.isCancelled, let self, self.epoch == session else { return }
            let now = Date()
            for ask in self.asking where ask.clock.map({ now.timeIntervalSince($0) >= self.chatWait }) ?? false {
                self.giveUp(ask.ref, why: Self.tooLong)
            }
            self.scheduleDeadline()
        }
    }

    /// (w13) What his card says under a question no answer came for (`No answer: …`).
    static let tooLong = "it took too long"
    static let sessionOver = "the session ended"
    static let lostOnClose = "it was lost when the app closed"

    /// (w13) Back on the record (his key or a viewer's): MORE on the open page is asked, if it is not here or on its way.
    private func recordBack() {
        refreshWaits()
        if let page, page != Self.newChat { askMore(page) }
    }

    /// ASK AGAIN under a question that got no answer.
    func askAgain(_ key: String) {
        guard let last = threads[key]?.messages.last(where: { $0.role == .you }) else { return }
        ask(last.text, on: key)
    }

    /// MORE on a card of the agent's words: asked once, the first time its page opens, and kept with the card. A card
    /// of an earlier session shows the MORE it has and asks for none.
    private func askMore(_ key: String) {
        guard !isEarlier(key), let card = card(for: key), card.hasMore else { return }
        switch mores[key] {
        case .here?: return
        case .coming(_, let since)? where Date().timeIntervalSince(since) < moreWait: return
        default: break
        }
        guard onRecord, !ending, let engine else { return }
        let since = Date()
        mores[key] = .coming(ref: key, since: since)
        // (w13) A quick card a writer's card may still take the place of: its MORE waits for the writer's (whose page
        // asks for its own) or the end of the writer's time, so it is not paid for twice. It shows as coming meanwhile.
        let left = min(writerWithin, writerWithin - Date().timeIntervalSince(card.emittedAt))
        if card.quick, left > 0 {
            let session = epoch
            Task { [weak self] in
                try? await Task.sleep(for: .seconds(left))
                guard let self, self.epoch == session, self.mores[key] == .coming(ref: key, since: since) else { return }
                self.mores[key] = nil
                self.askMore(key)
            }
            return
        }
        // (w13) Kept by the engine until its answer comes, and sent again on each new link: a drop loses the answer.
        let id = card.id
        engine.more(Self.encode(["type": "more", "id": id]), id: id)
        let session = epoch
        let wait = moreWait
        Task { [weak self, weak engine] in
            try? await Task.sleep(for: .seconds(wait))
            guard let self, self.epoch == session, self.mores[key] == .coming(ref: key, since: since) else { return }
            self.mores[key] = .failed("no answer from the server")
            engine?.forget(more: id)   // given up: never sent again
        }
    }
    /// How long MORE may take before its place says it did not come (the server's own deadline is shorter; a probe
    /// shortens it).
    var moreWait: TimeInterval = 45
    /// (w13) How long after a quick card a writer's card may still take its place: WRITE_WITHIN_S (12 s) when the
    /// writer cannot look things up, but (J4) a writer that researches runs to the research deadline
    /// (`research.DEADLINE`, 20 s from the request's start) and a 3 s stall, and the phone cannot tell which. A probe
    /// shortens it.
    var writerWithin: TimeInterval = 23

    private func moreArrived(_ msg: [String: Any]) {
        guard let id = msg["id"] as? String, cards.contains(where: { $0.id == id }) else { return }
        if let text = msg["text"] as? String, !text.isEmpty {
            mores[id] = .here(text)
            keep(id)
        } else if case .coming? = mores[id] {
            let reason = msg["error"] as? String ?? "error"
            mores[id] = .failed(Self.noMore[reason] ?? reason.replacingOccurrences(of: "_", with: " "))
        }
    }

    /// Why MORE did not come, in words.
    private static let noMore = ["off_record": "off the record: nothing is asked", "late": "it took too long",
                                 "stopped": "the session ended", "error": "the agent could not be reached"]

    /// A message the phone builds, as the link sends it.
    static func encode(_ object: [String: Any]) -> String {
        guard let data = try? JSONSerialization.data(withJSONObject: object, options: [.sortedKeys]) else { return "{}" }
        return String(decoding: data, as: UTF8.self)
    }

    /// *(w22 C2)* Conversation mode's messages, on the session's engine: a turn (`turn`, its ref) as a `say`, kept and
    /// sent again on each new link until a card or `error` with its ref settles it, and only on the record; anything
    /// else (`converse` on or off) once, in order. False with no session or once it is ending: nothing is sent.
    func converseSend(_ message: [String: Any], turn ref: String? = nil) -> Bool {
        guard let engine, !ending else { return false }
        let text = Self.encode(message)
        if let ref {
            guard onRecord else { return false }
            engine.say(text, ref: ref)
        } else {
            engine.send(encoded: text)
        }
        return true
    }

    /// *(w22 C2)* Turns of a conversation that ended unanswered: never sent again.
    func converseForget(_ refs: [String]) {
        for ref in refs { engine?.forget(say: ref) }
    }

    // MARK: (w13) the day on the phone

    /// The day's earlier sessions and their cards, from the phone's own folders (this session's left out).
    private func loadEarlier(except current: String?, keeping: Set<String> = []) {
        earlier = []
        earlierCards = [:]
        earlierRaw = [:]
        earlierStruck = [:]
        guard let day = Calendar.current.dateInterval(of: .day, for: Date()) else { return }
        LocalSession.flushFeeds()
        for session in LocalSession.sessions(on: day, except: current) {
            earlier.append(session)
            readEarlier(session.id, keeping: keeping)
        }
    }

    /// (w13) An earlier session's cards, from its feed on the phone, keyed `<session>/<id>`.
    private func readEarlier(_ id: String, keeping: Set<String> = []) {
        let file = LocalSession.feed(of: id)
        var list: [Card] = []
        var rawCards: [String: String] = [:]
        for stored in file.cards {
            guard let card = restore(stored, key: { Self.key(id, $0) }, keeping: keeping) else { continue }
            // (w15) An ask its session never answered is over with it: closed, as at its end.
            if let ask = card.ask, ask.answer == nil { closed.insert(Self.key(id, card.id)) }
            list.append(card)
            rawCards[card.id] = stored.msg
        }
        earlierCards[id] = list
        earlierRaw[id] = rawCards
        earlierStruck[id] = Set(file.struck ?? [])            // (d3; Astra on a1ea8994, item 1)
        // (w13) A question it left waiting now ends in a notice, kept so.
        if file.cards.contains(where: { $0.thread?.waiting.map { !keeping.contains($0) } ?? false }) {
            saveEarlier(id)
        }
    }

    /// A resumed session's own cards, as he left them.
    private func loadOwn(_ id: String, keeping: Set<String>) {
        let file = LocalSession.feed(of: id)
        struckEvents = Set(file.struck ?? [])                 // (d3; Astra on a1ea8994, item 1)
        for stored in file.cards {
            guard let card = restore(stored, key: { $0 }, keeping: keeping, lost: Self.lostOnClose) else { continue }
            cards.append(card)
            raw[card.id] = stored.msg
            if let old = card.replaces { replaced[old] = card.id }   // (w13) the old card is dropped if sent again
            reported.insert(card.id)   // rendered before the relaunch, or seen now: not sent again
            if card.id.hasPrefix("y") { ownCount = max(ownCount, Int(card.id.dropFirst()) ?? 0) }
            if card.ask != nil { askCount = max(askCount, Int(card.id.dropFirst(NoAIsAsk.idPrefix.count)) ?? 0) }
        }
        lastCardAt = cards.last.map { _ in Date() }
    }

    /// One stored card back, with what he did to it, keyed by `key(id)`.
    private func restore(_ stored: LocalSession.StoredCard, key: (String) -> String, keeping: Set<String> = [],
                         lost: String = AppModel.sessionOver) -> Card? {
        guard let msg = (try? JSONSerialization.jsonObject(with: Data(stored.msg.utf8))) as? [String: Any],
              var card = card(from: msg) else { return nil }
        let k = key(card.id)
        card.read = stored.read
        card.speech = stored.speech.flatMap(Card.Speech.init(rawValue:))
        if card.speech == .speaking || card.speech == .waiting { card.speech = .stopped }
        if stored.closed { closed.insert(k) }
        if let verdict = stored.verdict.flatMap(Feedback.init(rawValue:)) {
            feedback[k] = verdict
            let state = stored.sendState.flatMap(FeedbackSend.State.init(rawValue:)) ?? .sent
            sends[k] = FeedbackSend(state: state == .choosing ? .sent : state, verdict: verdict, ref: stored.sendRef ?? "",
                                    target: stored.sendTarget ?? card.id, why: stored.sendWhy ?? "")
        }
        if let thread = stored.thread {
            var kept = thread
            // (w13) A question its session still keeps (`keeping`) waits again once the screen has it back; any other
            // is owed by a session that is over, and his card says no answer came, with ASK AGAIN.
            if let ref = kept.waiting, !keeping.contains(ref) {
                let asker = kept.messages.first { $0.id == ref }?.agent
                kept.messages.append(ChatMessage(id: "phone/" + ref, role: .notice, text: lost, at: Date(),
                                                 replyTo: ref, agent: asker))
            }
            kept.waiting = nil
            kept.since = nil
            threads[k] = kept
            for message in thread.messages where message.role == .you { asked[message.id] = k }
        }
        if let more = stored.more { mores[k] = .here(more) }
        return card
    }

    /// What he did to card `key` is kept with its session's cards.
    private func keep(_ key: String) {
        if let (session, _) = Self.split(key) { saveEarlier(session) } else { saveFeed() }
    }

    /// (w13) What changed on these cards is kept with their sessions' cards, and this session's feed with the
    /// questions on their way, whichever card they were asked on.
    private func keep(_ keys: Set<String>) {
        for session in Set(keys.compactMap { Self.split($0)?.0 }) { saveEarlier(session) }
        saveFeed()
    }

    /// This session's cards, kept on the phone as they stand, with (w13) the questions on their way: from the first
    /// question, in the folder of a session the server has not named yet too (`localID`), so a relaunch has them.
    private func saveFeed() {
        guard let id = sessionID ?? engine?.localID else { return }
        var kept = file(cards, raw: raw, key: { $0 })
        kept.asking = asking.map(\.stored)
        kept.pressed = pressedAt.isEmpty ? nil : pressedAt.mapValues(\.timeIntervalSince1970)   // (w16, CO5)
        kept.struck = struckEvents.isEmpty ? nil : struckEvents.sorted()   // (d3; Astra on a1ea8994, item 1)
        LocalSession.keepFeed(kept, in: id)
    }

    private func saveEarlier(_ session: String) {
        guard let list = earlierCards[session] else { return }
        var kept = file(list, raw: earlierRaw[session] ?? [:], key: { Self.key(session, $0) })
        if let taken = earlierStruck[session], !taken.isEmpty { kept.struck = taken.sorted() }   // (d3; a1ea8994, 1)
        LocalSession.keepFeed(kept, in: session)
    }

    private func file(_ list: [Card], raw: [String: String], key: (String) -> String) -> LocalSession.FeedFile {
        var file = LocalSession.FeedFile()
        for card in list {
            guard let msg = raw[card.id] else { continue }
            let k = key(card.id)
            var stored = LocalSession.StoredCard(msg: msg, closed: closed.contains(k), read: card.read)
            if let send = sends[k], send.state != .choosing {
                stored.verdict = send.verdict.rawValue
                stored.sendState = send.state.rawValue
                stored.sendRef = send.ref
                if !send.target.isEmpty, send.target != card.id { stored.sendTarget = send.target }
                if send.state == .failed { stored.sendWhy = send.why }
            }
            stored.speech = card.speech?.rawValue
            stored.thread = threads[k]
            if case .here(let text)? = mores[k] { stored.more = text }
            file.cards.append(stored)
        }
        return file
    }

    /// A card from a server's `card` message (or one the phone wrote: a line said aloud, his own conversation).
    private func card(from msg: [String: Any]) -> Card? {
        guard let id = msg["id"] as? String else { return nil }
        let kind = msg["kind"] as? String ?? "comment"
        // (w21) His notes ride in `person`; a card that carries them beside it is read the same.
        var person = Self.person(msg["person"])
        if person?.notes.isEmpty == true, msg["notes"] != nil {
            let notes = PersonNote.list(msg["notes"])
            person?.notes = notes
            person?.notesCount = max((msg["notes_count"] as? NSNumber)?.intValue ?? 0, notes.count)
        }
        var card = Card(id: id, kind: kind, text: msg["text"] as? String ?? "", emittedAt: Self.date(msg["emitted_at"]),
                        person: person, photoURL: (msg["photo_url"] as? String).flatMap(originURL),
                        heardAs: (msg["heard_as"] as? String).flatMap { $0.isEmpty ? nil : $0 },
                        heard: msg["heard"] as? String,
                        agent: (msg["agent"] as? String).flatMap(Agent.init(rawValue:)))
        card.page = PageRef.parse(msg["page"], origin: originURL)           // (w14) a talk page's keys
        if kind == NoAIsAsk.kind, Self.isLocal(id) { card.ask = NoAIsAsk.stored(msg["ask"]) }   // (w15) the phone's own
        card.replaces = (msg["replaces"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        card.quick = msg["quick"] as? Bool ?? false
        card.signal = TalkSignal(msg["signal"])                              // (w16) START / END for a talk
        card.highlight = (msg["highlight"] as? String).flatMap { $0.isEmpty ? nil : $0 }   // (w22) its press
        card.notePick = ((msg["note_pick"] as? [String: Any])?["text"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        card.wouldSay = msg["would_say"] as? Bool ?? false                  // (D2) TO SAY
        if kind == "notice" { card.strike = StrikeOffer(msg["strike"]) }    // (d3) STRIKE on an offer
        // A server's card is never the phone's pending card, whatever its kind says.
        guard !card.isPending else { return nil }
        return card
    }

    /// Fetches `GET /people/<slug>/dossier` once (again after a miss): shown, or none when the server has none or
    /// cannot be reached.
    private func loadDossier(_ slug: String) {
        switch dossiers[slug] {
        case .loading?, .shown?: return
        default: break
        }
        guard let path = slug.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed),
              let url = originURL("/people/\(path)/dossier") else {
            dossiers[slug] = DossierState.none
            return
        }
        dossiers[slug] = .loading
        let session = epoch
        Task { [weak self] in
            var request = URLRequest(url: url)
            request.timeoutInterval = 8
            var state = DossierState.none
            if let (data, response) = try? await URLSession.shared.data(for: request),
               (response as? HTTPURLResponse)?.statusCode == 200,
               let body = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] {
                let paragraphs = (body["paragraphs"] as? [String] ?? []).filter { !$0.isEmpty }
                if !paragraphs.isEmpty {
                    state = .shown(section: body["section"] as? String ?? "", paragraphs: paragraphs)
                }
            }
            guard let self, self.epoch == session else { return }
            self.dossiers[slug] = state
        }
    }

    /// (w7) A person's photo for the full card, when the card's own did not draw. It keeps a place of its own there,
    /// so it may take longer than `photoWait`.
    nonisolated static func photo(at url: URL) async -> UIImage? {
        await fetchPhoto(url, timeout: 20)
    }

    /// End. *(w10)* The End is on disk when this returns, and the start screen shows on the next turn of the main
    /// queue, once what the engine reported before End has reached this screen (a transcript line kept, a card's
    /// `rendered` sent back through it): the session then finishes on its own engine (the rest of its audio, then
    /// `stop`), unseen, however long its server takes, so a new Start never waits for it (Familiar Captain, Dec 1: "at
    /// the conference, with no signal, he must always be able to start again"). Its time stays in the day's.
    ///
    /// *(w12)* End ends every recorder in the process still taking audio, on screen or not, and works with no session
    /// on screen or one whose End already went, so no recorder outlives an End.
    func endSession() {
        endUnseen()
        guard let engine else {
            if screen == .leftOpen {
                endLeftOpen()
            } else if screen != .start {
                leaveForStart()
            }
            return
        }
        guard !ending else {
            // End already went to this session and the start screen has not come: it comes now (the session ends
            // first if it is somehow still taking audio).
            if Recorders.shared.recording.contains(where: { $0 === engine }) { finishInBackground(engine, start: false) }
            DispatchQueue.main.async { [weak self] in self?.showStart(after: engine) }
            return
        }
        endShown(engine)
    }

    /// *(w12)* The server asked for the End of the session on screen (`end`, from `familiar stop`), and its engine has
    /// ended it: the screen goes to the start screen as at End, and the session finishes unseen. No other recorder ends.
    func endedByServer() {
        guard let engine, !ending else { return }
        endShown(engine)
    }

    /// The session on screen ends: it finishes unseen on its engine, and the start screen shows on the next turn of the
    /// main queue.
    private func endShown(_ engine: SessionEngine) {
        // (w7) A side still waiting for its reason goes now, before the end.
        for (id, send) in sends where send.state == .choosing { commit(id) }
        // (w13) An ended session asks nothing more: a question with no answer yet says so on its card, with ASK AGAIN.
        giveUpAll(Self.sessionOver)
        dropAsks()   // (w15) an ask he has not answered closes with the session, nothing sent
        alerts?.disarmDeadMan()   // (T4) End: he stopped it, so its silence is no news
        ending = true
        leave.close()
        converse.sessionOver()   // (w22 C2)
        silence()   // what an ended session had queued is not said, in this session or the next
        dropWords("the session ended")
        saveFeed()
        updateIdle()
        finishInBackground(engine, start: false)
        DispatchQueue.main.async { [weak self] in self?.showStart(after: engine) }
    }

    /// The start screen after End, unless a new session already took the screen.
    private func showStart(after ended: SessionEngine) {
        guard engine === ended else { return }
        leaveForStart()
    }

    /// The start screen, with Start held for `startGuard`.
    private func leaveForStart() {
        engine = nil
        alerts?.disarmDeadMan()   // (T4) the start screen listens to nothing
        noteBehind(0)   // (w16) the ended session's BEHIND goes with it (End, the server's end, `stopped`)
        noteTrip(nil)   // (w16, F64) and its round trip
        // From the files: every sample the ended session kept is on disk now, whatever its last report said.
        if let day = Calendar.current.dateInterval(of: .day, for: Date()) {
            recorded = RecordedToday(day: day, others: LocalSession.recorded(in: day), mine: 0)
        }
        ending = false
        capturing = false
        link = .offline
        screen = .start
        page = nil
        closeSchedule()
        updateIdle()
        holdStart()
        countRecorders()
    }

    /// *(w16)* A Schedule open over the session, and a person's page on it, go with it: the start screen shows, not the
    /// Schedule over it (Fable's review of f1b11ca, 2). Its Menu opens the Schedule again on its list.
    private func closeSchedule() {
        scheduleView.page = nil
        drawer = nil
    }

    /// *(w12)* Start takes no tap for `startGuard` from now.
    private func holdStart() {
        guards += 1
        let mine = guards
        startArmed = false
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(Self.startGuard))
            guard let self, self.guards == mine else { return }
            self.startArmed = true
        }
    }

    /// *(w12)* Ends every recorder still taking audio that is not the session on screen: each finishes unseen, as an
    /// ended session does (the start screen counts them while they send their end).
    func endUnseen() {
        for other in Recorders.shared.recording where other !== engine {
            finishInBackground(other, start: false)
        }
        countRecorders()
    }

    /// *(w12)* At launch and whenever the app comes to the front: every recorder in the process is accounted for. One
    /// this screen does not show is counted (`unseenRecorders`: a strip on the start screen, a line on the live one,
    /// each with End); a screen left on a session whose engine has finished returns to the start screen.
    func foregrounded() {
        if let engine, !ending, !Recorders.shared.holds(engine) {
            sessionEnded()
        } else if engine == nil, screen == .live || screen == .consent {
            leaveForStart()
        }
        countRecorders()
        // (w16) The programme is asked for at launch and at each return to the front. An open Schedule is drawn again
        // only after the background: back from inactive alone (Control Center, an alert) the list must not move.
        fetchSchedule("front")
        syncMyDay("front")
        notes.flush(server, why: "front")                     // (w21) and his notes waiting, at launch too
        captainBox.flush(server, why: "front")                // (w22 D3)
        if wasAway, drawer == .schedule { scheduleView.redraw(schedule.programme, now: TalkClock.now()) }
        wasAway = false
        refreshCard()
    }

    /// *(w12)* The live screen's `SINCE 11:33 PM`: when the session began, in the phone's zone; the day too when it
    /// was not today (`SINCE WED 11:33 PM`).
    nonisolated static func since(_ began: Date, now: Date, zone: TimeZone = .current) -> String {
        "SINCE \(beganAt(began, now: now, zone: zone))"
    }

    /// *(w12)* The time alone, `11:33 PM` (`WED 11:33 PM` when not today), where a label already says Began.
    nonisolated static func beganAt(_ began: Date, now: Date, zone: TimeZone = .current) -> String {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        let clock = TalkTime.clock(began, zone: zone)
        guard !calendar.isDate(began, inSameDayAs: now) else { return clock.uppercased() }
        let weekday = DateFormatter()
        weekday.locale = Locale(identifier: "en_US_POSIX")
        weekday.calendar = calendar
        weekday.timeZone = zone
        weekday.dateFormat = "EEE"
        let day = weekday.string(from: began)
        return "\(day) \(clock)".uppercased()
    }

    private func countRecorders() {
        let unseen = Recorders.shared.recording.filter { $0 !== engine }.count
        if unseen != unseenRecorders { unseenRecorders = unseen }
    }

    /// An ended session's engine finishes unseen: it lets the screen go (ending it first unless it was resumed
    /// already ended), holds a background task until the server confirms, and leaves `finishing` then.
    private func finishInBackground(_ engine: SessionEngine, start: Bool) {
        finishing.append(engine)
        let giveBack = background?.begin("Familiar: finishing an ended session")
        let done: @MainActor @Sendable () -> Void = { [weak self, weak engine] in
            giveBack?()
            guard let self else { return }
            self.finishing.removeAll { $0 === engine }
        }
        if start {
            engine.release(then: done)
            engine.start()
        } else {
            engine.end(then: done)
        }
    }

    /// Whether `source` is the engine of the session on screen: reports from any other are not shown.
    func isLive(_ source: ObjectIdentifier) -> Bool {
        engine.map { ObjectIdentifier($0) == source } ?? false
    }

    // MARK: from the engine

    func linkChanged(_ state: LinkState) {
        let was = link
        link = state
        // (w16) Each link that comes up asks for the programme (a 304 when it is the one held), 5 s apart at least.
        if state == .live, was != .live {
            schedule.linkUp(from: originURL("/schedule"))
            syncMyDay("link")
            notes.flush(server, why: "link")                  // (w21) the server is there: his notes waiting go
            captainBox.flush(server, why: "link")             // (w22 D3)
        }
        if state == .live { refreshCard() }   // (w13 My Card) the card kept fresh while the server is there
        // (w13) A question out on the link that dropped goes again on the next one: its time stops until then.
        if state != .live {
            for i in asking.indices where asking[i].out { asking[i].out = false }
            noteTrip(nil)   // (w16, F64) a reading from before the drop is not this link's: `—` until the next line
            if !strikesOut.isEmpty { strikesOut = [] }        // (d3) a STRIKE out on it: his to tap again
        }
        refreshWaits()
        if state != .live {
            // What went out on that link and was not answered waits to go again.
            for (id, send) in sends where send.state == .sending && send.went != nil {
                sends[id]?.went = nil
                sends[id]?.unanswered = false
            }
        }
    }

    /// The input is delivering audio, under this name (the live route's, which follows a plug or unplug).
    func captureChanged(_ on: Bool, input name: String) {
        capturing = on
        inputName = name
        if on { problem = nil }
    }

    /// *(T4)* The live session's input delivered audio (at most once every `DeadMan.every`, on or off the record): the
    /// dead man's notifications are set `DeadMan.rungs` from now. Not once End has gone: End takes them away.
    func inputHeard() {
        guard engine != nil, !ending else { return }
        alerts?.armDeadMan()
        checkBattery()   // (battery warning) the same beat reads the battery
    }

    /// The input did not start: the screen says so instead of listening.
    func captureFailed(_ text: String) {
        capturing = false
        problem = text
    }

    func problem(_ text: String) {
        problem = text
    }

    /// *(w17)* The refusal's words for this screen's server, as `PhoneBusy` holds them now.
    private func followPhoneBusy() {
        let words = PhoneBusy.shared.words(for: server)
        if words != phoneBusyWords { phoneBusyWords = words }
    }

    /// The day's recording time from the live session's engine; a report from an engine already ended is ignored.
    func recordedChanged(_ value: RecordedToday, from source: ObjectIdentifier) {
        guard let engine, ObjectIdentifier(engine) == source else { return }
        recorded = value
    }

    /// *(w16)* How far the server is behind the live session's recording, from its engine.
    func behindChanged(_ seconds: Int, from source: ObjectIdentifier) {
        guard let engine, ObjectIdentifier(engine) == source else { return }
        noteBehind(seconds)
    }

    /// *(w16, F64)* A round trip the live session's engine just measured.
    func tripChanged(_ seconds: TimeInterval, from source: ObjectIdentifier) {
        guard let engine, ObjectIdentifier(engine) == source else { return }
        noteTrip(seconds)
    }

    func sessionEnded() {
        giveUpAll(Self.sessionOver)   // (w13) the server ended it: no answer still owed will come
        dropAsks()                    // (w15) and no ask is answered now: closed, nothing sent
        alerts?.disarmDeadMan()       // (T4) a stopped session is not listening: nothing to warn of
        silence()
        leave.close()
        converse.sessionOver()        // (w22 C2)
        // The ended session's time stays in the day's: the next session's engine counts it among the others.
        recorded = RecordedToday(day: recorded.day, others: recorded.others + recorded.mine, mine: 0)
        noteBehind(0)
        noteTrip(nil)
        engine = nil
        ending = false
        capturing = false
        link = .offline
        screen = .start
        page = nil
        closeSchedule()
        updateIdle()
        holdStart()
        countRecorders()
    }

    func received(_ data: Data) {
        guard let msg = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let type = msg["type"] as? String else { return }
        keepRaw(type, data)
        switch type {
        case "started":
            sessionID = msg["session_id"] as? String
            startedAt = Date()
            replaying = true                                  // (w18) a repeated start's catch-up buzzes nothing
            // (w13) The feed under its name: a write to the folder it had before may have crossed the rename.
            saveFeed()
        case "resumed":
            catchingUp = []
            replaying = true                                  // (w18) nor a resume's
        case "transcript":
            guard let id = msg["id"] as? String, let text = msg["text"] as? String,
                  !lines.contains(where: { $0.id == id }) else { return }
            let line = TranscriptLine(id: id, text: text, audioStart: Self.number(msg["audio_start"]),
                                      audioEnd: Self.number(msg["audio_end"]), emittedAt: Self.date(msg["emitted_at"]),
                                      speaker: msg["speaker"] as? String, speakerName: msg["speaker_name"] as? String)
            lines.append(line)
            // Atlas's line takes the place of the phone's words for the same speech.
            words.cover(text, until: line.audioEnd)
            if let sessionID { LocalSession.keep(line, in: sessionID) }
            rendered(id)
        case "card":
            // (w22 C2) A conversation's card is the guest screen's, never the feed's; `rendered` once taken (shown, or
            // dropped as another conversation's), so the server holds it no longer.
            if converse.card(msg) {
                if let id = msg["id"] as? String { rendered(id) }
                return
            }
            // (w21) A person met or noted is kept for People, with the notes the card carries, whatever comes of it;
            // *(d3; Astra on 1a756d96, item 6)* by the card it came on, which a strike may take.
            if msg["person"] != nil || msg["met"] != nil {
                notes.saw(msg, card: (msg["id"] as? String).map { Self.key(sessionID ?? "", $0) })
            }
            guard let id = msg["id"] as? String, !cards.contains(where: { $0.id == id }), replaced[id] == nil,
                  !held.values.contains(where: { $0.id == id }), let card = card(from: msg) else { return }
            // (w13) The answer to a question asked on a card's page goes in its conversation.
            if fileAnswer(msg, id: id, text: card.text, notice: card.kind == "notice") { return }
            raw[id] = String(decoding: data, as: UTF8.self)
            if card.person != nil { loadPhoto(card, key: id) }
            // (w13) A card that takes the place of one of this session's goes where it is, once his choice of a reason
            // on it settles; naming any other, it comes as any card does.
            if let old = card.replaces, let i = cards.firstIndex(where: { $0.id == old }) {
                let waited = cards[i].isPending                // (w18) the moment's first card: it buzzes
                defer { if waited { buzzFor(card) } }
                if sends[old]?.state == .choosing {
                    // A second card naming the one held (the server sends none today): the newest takes the place, and
                    // the one it passes over is dropped as a replaced card, so a repeat of it adds nothing.
                    if let passed = held[old] {
                        raw[passed.id] = nil
                        photos[passed.id] = nil
                        replaced[passed.id] = card.id
                    }
                    held[old] = card
                } else {
                    replace(at: i, with: card)
                }
            } else {
                arrive(card)
                buzzFor(card)                                 // (w18)
            }
        case "proposal":
            guard let id = msg["id"] as? String else { return }
            catchingUp?.insert(id)
            guard !proposals.contains(where: { $0.id == id }) else { return }
            // (w16, CO5; the Merge Captain's follow-up) Offered again and not held here: the keep of a press saved
            // before a relaunch never reached the server (an accepted offer is never offered again), so the press is
            // forgotten: a press here is a press again, and an accept on the glasses is said as ever.
            if pressedAt.removeValue(forKey: id) != nil { saveFeed() }
            // (w13) A line it asks to say in answer to a question on a page: said there too, and offered as ever.
            // (w16) On that page with its own SAY IT, where his line was (Atin, Dec 3: "when you say say it, I don't
            // see tap say it"); the stage under the page offers it too.
            _ = fileAnswer(msg, id: id, text: msg["text"] as? String ?? "", notice: false, offer: true)
            let proposal = Proposal(id: id, agent: msg["agent"] as? String ?? "gregorovich",
                                    text: msg["text"] as? String ?? "", emittedAt: Self.date(msg["emitted_at"]),
                                    expiresAt: Self.date(msg["expires_at"]))
            guard proposal.expiresAt > Date() else { return }
            proposals.append(proposal)
            let session = epoch
            Task { [weak self] in
                try? await Task.sleep(for: .seconds(max(0, proposal.expiresAt.timeIntervalSinceNow)))
                guard let self, self.epoch == session else { return }
                self.proposals.removeAll { $0.id == id && $0.expiresAt == proposal.expiresAt }
            }
        case "speak":
            guard let id = msg["id"] as? String, let text = msg["text"] as? String, !voiced.contains(id) else { return }
            if let card = msg["card"] as? String {           // (F61) a card's own text, on his press: talk mode too
                guard onRecord, !ending, engine != nil else { return }
                voiced.insert(id)
                sayCardLine(id, card: card, ref: msg["ref"] as? String, text: text,
                            agent: (msg["agent"] as? String).flatMap(Agent.init(rawValue:)) ?? .gregorovich)
                return
            }
            // A speak that crossed a switch to talk or off the record, or reached a session already ending, stays unsaid.
            guard mode == .casual, onRecord, !ending, engine != nil else { return }
            voiced.insert(id)
            // (w16, CO5) Speech in the room cannot be taken back: a line whose SAY OUT LOUD he pressed longer ago than
            // the keep may wait, and a little more, is never said; its offer reads NOT SAID.
            if pressedTooLongAgo(id) {
                proposals.removeAll { $0.id == id }
                spokenOffers[id] = nil
                stoppedBeforeSound.remove(id)
                feedLog.notice("speak \(id, privacy: .public) not voiced: pressed more than \(Int(self.keepWait + self.keepSlack)) s ago")
                return
            }
            // The receipt goes to the session that asked for the speech, never to one started since.
            let speaker = (msg["agent"] as? String).flatMap(Agent.init(rawValue:)) ?? .gregorovich
            let session = epoch
            // The line shows while it waits and while it is said (a tap stops it), then rests like a card. (F61) Its
            // proposal leaves the open asks, and the stage keeps it with STOP while its line is said.
            if let offer = proposals.first(where: { $0.id == id }) { spokenOffers[id] = offer }
            proposals.removeAll { $0.id == id }
            let stopped = stoppedBeforeSound.remove(id) != nil
            if !cards.contains(where: { $0.id == id }) {
                let said = Card(id: id, kind: "said", text: text, emittedAt: Date(), person: nil, photoURL: nil,
                                agent: speaker, speech: stopped ? .stopped : .waiting)
                raw[id] = Self.encode(["type": "card", "id": id, "kind": "said", "text": text,
                                       "emitted_at": Clock.stamp(said.emittedAt), "agent": speaker.rawValue])
                arrive(said, spoken: true)
            }
            if stopped {
                // (F61) STOP pressed before the sound: never voiced, and the server hears the stop as for any line
                // stopped while it waited.
                engine?.send(["type": "react", "id": id, "verdict": "stop", "via": "phone"])
                return
            }
            voice.say(id, text, agent: speaker, started: { [weak self] in
                guard let self, self.epoch == session else { return }
                self.setSpeech(id, .speaking, from: [.waiting])
                Task { [weak self] in
                    try? await Task.sleep(for: .seconds(Self.speakingLimit))
                    guard let self, self.epoch == session,
                          self.cards.first(where: { $0.id == id })?.speech == .speaking else { return }
                    self.voice.stop(id)
                    self.setSpeech(id, .stopped, from: [.speaking])
                }
            }, finished: { [weak self, weak engine] (spoken: Voice.Spoken) in
                engine?.send(["type": "spoken", "id": spoken.id, "started_at": Clock.stamp(spoken.startedAt),
                              "ended_at": Clock.stamp(spoken.endedAt)])
                guard let self, self.epoch == session else { return }
                self.setSpeech(spoken.id, .said, from: [.speaking, .waiting])
            }, cut: { [weak self] in
                // Cut off or paused by the system (a call, another app's audio): not said in full.
                guard let self, self.epoch == session else { return }
                self.setSpeech(id, .stopped, from: [.speaking, .waiting])
            })
        case "event":
            switch msg["kind"] as? String {
            case NoAIsAsk.kind:
                // (w15, Atin, Dec 3, 9:16 AM) The server heard a request, or a talk without AIs is under way: a card asks.
                if let ask = NoAIsAsk.from(event: msg) { noAIsAsked(ask) }
            case "proposal_closed":
                if let id = msg["proposal_id"] as? String { offerClosed(id, reason: msg["reason"] as? String) }
            case "mode":
                modeReported(msg["mode"], modeAt: confirmsByTap ? SessionEngine.namesNoTap : nil, by: msg["by"])
            case "react":
                reactRecorded(msg)
                if let id = msg["target_id"] as? String { keep(id) }
            case "speakers":
                speakersChanged(msg)
            case "strike":
                struck(msg)                                   // (d3) a span struck at his word
            case "energy_feedback":
                // Whoever gave it (this phone, a viewer, a launch before this one): the reading is answered.
                if let id = msg["reading_id"] as? String, let feedback = msg["feedback"] as? String {
                    energyAnswers[id] = feedback
                }
                if let ref = msg["ref"] as? String { energyRefs[ref] = nil }
            default:
                break
            }
        case "energy":
            energyRead(msg)
        case "error":
            reactRefused(msg)
            energyRefused(msg)
            sayRefused(msg)
            aloudRefused(msg)                                 // (SA7) a press refused by `error`
            converse.refused(msg)                             // (w22 C2) a turn refused, or `converse` unknown
        case "say_aloud":
            aloudRefused(msg)                                 // (F61) the only `say_aloud` a server sends: a refusal
        case "more":
            moreArrived(msg)
        case "converse":
            converse.serverSaid(msg)                          // (w22 C2) the server opened or closed a conversation
        case "listener":
            listenerReported(msg)
        case "status":
            let usd = Self.number(msg["spend_usd"])
            if usd != spend { spend = usd }
            // (w20) The Mixer's foot: the session's spend and its rate, from a server with FAMILIAR_MIXER on.
            let given = (msg["spend"] as? [String: Any]).map {
                ServerSpend(usd: Self.number($0["usd"]), perHour: Self.number($0["usd_per_hour"]))
            }
            if given != serverSpend { serverSpend = given }
            if mixerOnServer != (given != nil) { mixerOnServer = given != nil }
            let speaker = msg["speaker"] as? Bool                  // (D2) false: the Mixer has no Spoken lines
            if speaker != speakerOnServer { speakerOnServer = speaker }
            let by = msg["decide_by"] as? String
            if by != decideBy { decideBy = by }
            energyState = (msg["energy"] as? String).flatMap(EnergyState.init(rawValue:)) ?? .unavailable
            reconcileEnergy()
            let strike = msg["strike"] as? Bool ?? false       // (d3) absent (off, or an older server): never struck
            if strike != strikeOn {
                strikeOn = strike
                // (d3, Rule 8, as SA3) STRIKE comes onto or leaves every offer, and what is under it moves: no tap
                // lands on a moved card, nor on a page's keys, for the guard.
                if cards.contains(where: { $0.strike != nil })
                    || threads.values.contains(where: { $0.messages.contains { $0.strike != nil } }) {
                    let at = Date()
                    feedMovedAt = at
                    feedStill = nil
                    if page != nil { pageChangedAt = at }
                }
            }
            let says = msg["say_cards"] as? Bool ?? false      // (F61) absent (an older server): no key on a card
            if says != sayCards {
                sayCards = says
                // (SA3, Rule 8) The key comes onto or leaves every card it fits, and the cards under them move (after a
                // relaunch, the first `status` grows the restored cards): no tap lands on a moved card, nor on a page's
                // keys, for the guard.
                let at = Date()
                feedMovedAt = at
                feedStill = nil
                if page != nil { pageChangedAt = at }
            }
            if let open = catchingUp {
                // The catch-up after a resume is complete: what it did not re-send closed while this phone was away.
                catchingUp = nil
                proposals.removeAll { !open.contains($0.id) }
            }
            replaying = false                                 // (w18) from here a card is news: it may buzz
            confirmsByTap = msg.keys.contains("mode_at")
            oneEnd = msg.keys.contains("mode_by")             // (w22 T2)
            modeReported(msg["mode"], talk: SessionEngine.reported("talk", in: msg),
                         modeAt: SessionEngine.reported("mode_at", in: msg), by: msg["mode_by"])
            // (w16) The programme's version on the server: another than the one held is fetched; null keeps the copy.
            schedule.heard(msg["schedule"] as? String, from: originURL("/schedule"))
            // (w16) A change of his day still waiting goes again (paced).
            myDay.heard(from: originURL("/myday"))
        default:
            break
        }
    }

    /// (w13) A `speakers` event: the lines it moves to another voice (`lines`: line id to voice id), then every
    /// line's name as the event's `names` (voice id to name) give it. Kept, so a relaunch shows the same.
    /// (d3) The server struck a span at his word ("Hey Familiar, delete that."): its lines and its cards go from the
    /// screen and from this phone's own files, with what hangs on a card (its MORE, its chat, its place in view), the
    /// questions he typed in it (and *(d3, item 5)* CHAT's own card of one, and the answers in any conversation), and
    /// the words on screen. The engine silences the phone's own recording of it. Acted
    /// on only while the server says it strikes (`status.strike`).
    ///
    /// *(d3; Astra on 9ea22921, item 5)* `ended`: a session the screen no longer holds as its own (a `strike` that came
    /// after End, `struckAfterEnd`), whose cards are among the day's earlier ones by `<session>/<id>` and whose lines
    /// are only in its file. The same rules strike it there, and its files on the phone are written again; its engine
    /// read the switch on its own link.
    private func struck(_ msg: [String: Any], ended: String? = nil) {
        let here = ended == nil
        guard here ? strikeOn : true else { return }
        let session = ended ?? sessionID ?? ""
        // (d3; Astra on a1ea8994, item 1) Each strike event once: a resume sends them all again, and one taken already
        // would take what came after it (a MORE asked again on a card it kept, by the card's id).
        let event = msg["id"] as? String
        if let event, (here ? struckEvents : earlierStruck[session] ?? []).contains(event) { return }
        let from = Self.number(msg["from"]), to = Self.number(msg["to"])
        let lineIDs = Set(msg["lines"] as? [String] ?? [])
        var cardIDs = Set(msg["cards"] as? [String] ?? [])
        let refs = msg["refs"] as? [String] ?? []
        // A card's key as the screen holds it: this session's by its id, an earlier one's `<session>/<id>`.
        let key: (String) -> String = { here ? $0 : Self.key(session, $0) }
        let list = here ? cards : earlierCards[session] ?? []
        // (d3; Astra's item 3) A conversation on an earlier session's card is kept with that session's cards, not this
        // session's feed: as they stood before the strike, so each one it changes (an answer, his question or its wait
        // taken out) is written there too, never left on the phone to come back at the next launch.
        let before = threads
        // (d3; the verifier's item 5) CHAT's copies: a question he typed on the listening page is also a card of his
        // own (`yN`, its first line), which goes whole with its conversation; and an answer is a message
        // `<session>/<card>` in a conversation, which goes with its card.
        let own = Set(list.filter { Self.isLocal($0.id) && $0.kind == "chat" }
            .filter { threads[key($0.id)]?.messages.first.map { $0.role == .you && refs.contains($0.id) } ?? false }
            .map(\.id))
        let ownKeys = Set(own.map(key))
        let answers = Set((msg["cards"] as? [String] ?? []).map { Self.key(session, $0) })
        var chatGone = 0
        for k in Array(threads.keys) where !ownKeys.contains(k) {
            let count = threads[k]?.messages.count ?? 0
            threads[k]?.messages.removeAll { answers.contains($0.id) }
            chatGone += count - (threads[k]?.messages.count ?? 0)
        }
        let ownRefs = own.flatMap { threads[key($0)]?.messages.filter { $0.role == .you }.map(\.id) ?? [] }
        if let page, ownKeys.contains(page) { closePage() }
        cardIDs.formUnion(own)
        let had = here ? lines : LocalSession.lines(of: session)   // (item 5) an ended session's: its file alone
        let kept = had.filter { !lineIDs.contains($0.id) && !(to > from && $0.audioEnd > from && $0.audioStart < to) }
        let linesGone = had.count - kept.count
        if linesGone > 0 {
            if here { lines = kept }
            if !session.isEmpty { LocalSession.rewrite(kept, in: session) }
        }
        let cardsGone = list.filter { cardIDs.contains($0.id) }.count
        if cardsGone > 0 {
            let keys = Set(cardIDs.map(key))
            if let s = surfaced, keys.contains(s) {           // the card in view goes: its neighbour comes into view
                let order = feed.map(\.key)
                let j = order.firstIndex(of: s) ?? 0
                surfaced = order[j...].first { !keys.contains($0) } ?? order[..<j].last { !keys.contains($0) }
                if page == nil { feedMovedAt = Date() }
            }
            if here {
                for id in cardIDs {
                    if countedPending.remove(id) != nil, missed > 0 { missed -= 1 }
                    raw[id] = nil
                    held[id] = nil
                }
                cards.removeAll { cardIDs.contains($0.id) }
            } else {
                earlierCards[session]?.removeAll { cardIDs.contains($0.id) }
                for id in cardIDs { earlierRaw[session]?[id] = nil }
            }
            for k in keys {
                mores[k] = nil
                threads[k] = nil
                closed.remove(k)
            }
        }
        // (d3; Merge's verifier N3g) A MORE answer the strike took from a card it kept (MORE asked of an earlier card
        // while the span was under way: the server read the span for it): `mores`, its cards' ids (none from an older
        // server). It leaves the card's page and the feed the phone keeps; the page may ask again.
        var moresGone = 0
        for id in msg["mores"] as? [String] ?? [] where mores[key(id)] != nil {
            mores[key(id)] = nil
            moresGone += 1
        }
        if !refs.isEmpty || !ownRefs.isEmpty {                // the questions he typed in it: asked no more, unshown
            settle(refs + ownRefs)
            // (item 5) With the phone's own notice that no answer came to one (End gives up on each question waiting).
            for k in Array(threads.keys) {
                threads[k]?.messages.removeAll { m in
                    refs.contains(m.id) || (m.id.hasPrefix("phone/") && m.replyTo.map { refs.contains($0) } == true)
                }
            }
        }
        if here {
            rawEvents.removeAll()                             // the Tech view's last messages may quote it
            words.clear()
        }
        // (d3; Astra on 1a756d96, item 6) His notes on the phone (People, notes.json): a note he typed in CHAT as a line
        // it struck (`notes`, none from an older server), and the person a card it took brought, go there too.
        let notesGone = notes.struck(cards: Set(cardIDs.map { Self.key(session, $0) }),
                                     notes: Set(msg["notes"] as? [String] ?? []))
        if let event {                                        // (Astra on a1ea8994, item 1) kept with the feed
            if here { struckEvents.insert(event) } else { earlierStruck[session, default: []].insert(event) }
        }
        let changed = Set(before.keys).filter { threads[$0] != before[$0] }
        let mine = here ? cardsGone > 0 || moresGone > 0 || !refs.isEmpty || chatGone > 0 || event != nil
            : changed.contains { Self.split($0) == nil }
        if mine { saveFeed() }
        var sessions = Set(changed.compactMap { Self.split($0)?.0 })
        if !here, cardsGone > 0 || moresGone > 0 || event != nil { sessions.insert(session) }
        for other in sessions { saveEarlier(other) }
        if here {
            for (id, offer) in strikesTapped where offer.spans(from, to) { strikesDone.insert(id) }   // its key: STRUCK
        }
        let after = here ? "" : " (after End)"
        feedLog.notice("strike: \(linesGone, privacy: .public) lines, \(cardsGone, privacy: .public) cards, \(chatGone, privacy: .public) answers in conversations, \(moresGone, privacy: .public) MORE, \(notesGone, privacy: .public) notes gone\(after, privacy: .public)")
    }

    /// *(d3; Astra on 9ea22921, item 5)* A `strike` event that came to `session`'s engine once the screen had let it
    /// go: his STRIKE tap was still out when he ended the session, or the event was sent again to an ended session
    /// finishing after a relaunch. The server's files are struck by then, and the phone's copy is struck here by the
    /// same rules (`struck`): the session's own state while the screen still holds it (End under way, or the start
    /// screen after it), else its cards among the day's earlier ones, read from the phone's files when the screen has
    /// not read them (after a relaunch). Nothing waits for it: End never does, and a strike that never comes changes
    /// nothing.
    func struckAfterEnd(_ data: Data, session: String) {
        guard let msg = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              msg["type"] as? String == "event", msg["kind"] as? String == "strike" else { return }
        if session == sessionID {
            struck(msg)
            return
        }
        // The day, as Start reads it, with no session on screen (after a relaunch): never the session left open, whose
        // questions on their way RESUME sends again (read as an earlier one, they would end as "the session ended").
        if earlierCards[session] == nil, engine == nil { loadEarlier(except: sessionID ?? leftOpen?.session.id) }
        if earlierCards[session] == nil {                     // another day's: its own cards alone, out of the feed
            LocalSession.flushFeeds()
            readEarlier(session)
        }
        struck(msg, ended: session)
    }

    // MARK: (d3) STRIKE on an offer

    /// (d3) What an offer's STRIKE row reads (`strike.offer`'s value).
    enum StrikeState: String {
        /// STRIKE: his tap strikes the offer's span.
        case open
        /// Sent on the link: the strike has not come yet.
        case sent
        /// A `strike` event struck the offer's span.
        case struck
        /// Past the server's `strike.OFFER_S`: a tap would strike nothing.
        case lapsed
        /// No link: a tap would be kept nowhere (the offer lapses), so it takes none.
        case offline
    }

    /// (d3) The offers whose STRIKE he tapped in this session, by id: a `strike` event over one's span marks it struck.
    @ObservationIgnored private var strikesTapped: [String: StrikeOffer] = [:]
    /// (d3) The offers whose tap went on the link that is up; a link lost before their strike came gives them back to
    /// his tap (the server takes a second tap as nothing more).
    private(set) var strikesOut: Set<String> = []
    /// (d3) The offers whose span a `strike` event struck.
    private(set) var strikesDone: Set<String> = []
    /// (d3) The offers a tap found lapsed (drawn as STRIKE until then: the row has no clock of its own).
    private(set) var strikesLapsed: Set<String> = []

    /// (d3) The STRIKE row for an offer made at `emitted`, or nil for none: none while the server does not strike
    /// (`status.strike`), with no live session, or for an offer of an earlier session. `key` is the card's key in the
    /// feed, or a conversation's message id (`<session>/<card id>`): this session's either way, or an earlier one's.
    func strikeState(_ offer: StrikeOffer, key: String, emitted: Date, now: Date = Date()) -> StrikeState? {
        guard strikeOn, engine != nil, screen == .live, Self.split(key).map({ $0.0 == sessionID }) ?? true else {
            return nil
        }
        if strikesDone.contains(offer.id) { return .struck }
        if strikesOut.contains(offer.id) { return .sent }
        if strikesLapsed.contains(offer.id) || now.timeIntervalSince(emitted) > StrikeOffer.life { return .lapsed }
        return link == .live ? .open : .offline
    }

    /// (d3) His tap of STRIKE on an offer (`key` as `strikeState` takes it), in the feed or on a page (`onPage`):
    /// `strike` `{id}` goes once, on the link that is up, and the row reads STRIKING until the strike comes. Rule 8, as
    /// the rating keys keep it: in the feed
    /// nothing for `feedGuard` after the feed moved the card by itself; on a page nothing for `feedGuard` after a card
    /// took the page's place. Nor when the row reads otherwise now than as it was drawn (`drawn`). A tap past the
    /// offer's life sends nothing, and the row reads OFFER LAPSED.
    func strike(_ offer: StrikeOffer, key: String, emitted: Date, onPage: Bool, drawn: StrikeState) {
        guard drawn == .open, let state = strikeState(offer, key: key, emitted: emitted) else { return }
        if state == .lapsed { strikesLapsed.insert(offer.id) }
        guard state == .open, let engine else { return }
        if onPage ? pageGuarded : feedGuards(key) { return }
        strikesTapped[offer.id] = offer
        strikesOut.insert(offer.id)
        engine.strike(Self.encode(["type": "strike", "id": offer.id]), id: offer.id)
        feedLog.notice("strike: offer \(offer.id, privacy: .public) tapped")
    }

    /// (d3) The engine had no link for a STRIKE tap: nothing was kept to send, and the row takes a tap again.
    func strikeUnsent(_ id: String) {
        strikesOut.remove(id)
        feedLog.notice("strike: offer \(id, privacy: .public) not sent: no link")
    }

    private func speakersChanged(_ msg: [String: Any]) {
        let moved = msg["lines"] as? [String: String] ?? [:]
        let names = msg["names"] as? [String: String] ?? [:]
        var changed = false
        for i in lines.indices {
            var line = lines[i]
            if let voice = moved[line.id] { line.speaker = voice }
            if let voice = line.speaker, let name = names[voice] { line.speakerName = name }
            if line != lines[i] {
                lines[i] = line
                changed = true
            }
        }
        if changed, let sessionID { LocalSession.rewrite(lines, in: sessionID) }
    }

    /// The off-the-record gate as the engine reconciled it with the server: a relaunch's settled gate, or a switch a
    /// viewer made (the web panel, a lens). The answer to this phone's own switch never comes here.
    func gateChanged(on: Bool) {
        guard on != onRecord else { return }
        onRecord = on
        offSince = on ? nil : Date()
        if !on {
            silence()
            dropWords("off the record")
            unpendAll("off the record")   // (F60, J3)
            dropAsks()   // (w15) off another way: an ask he has not answered closes, nothing sent
        } else {
            setNoAIs(nil)
        }
        if on { recordBack() } else { refreshWaits() }
        updateIdle()
    }

    // MARK: the phone's own words

    /// The words to show while they are spoken: what the recognizer heard that Atlas's lines have not covered yet,
    /// final words first, then volatile ones; nil when there are none, or off the record.
    var heard: (settled: String, volatile: String)? {
        guard onRecord, wordsRun != nil else { return nil }
        let shown = words.shown
        guard !(shown.settled + shown.volatile).trimmingCharacters(in: .whitespaces).isEmpty else { return nil }
        return shown
    }

    /// At launch, the device's speech model is fetched if it is missing, so the first session's words need not wait
    /// for it; if it cannot be, the technical view says why until a run says otherwise.
    private func prepareWords() {
        guard config.words == .device else { return }
        Task { [weak self] in
            guard let why = await SpeechWords.prepare(), let self else { return }
            self.wordsProblem = why
            if self.wordsRun == nil { self.wordsStatus = .unavailable(why) }
        }
    }

    /// A recognizer run began (the engine says so before anything the run reports).
    func wordsStarted(_ run: Int) {
        wordsRun = onRecord ? run : nil
        words.clear()
    }

    /// What a run heard, to show. *(review)* A speaker's request never comes here: the engine reads every final
    /// result for it first, with the screen or without it.
    func wordsReported(_ event: WordsEvent, run: Int) {
        guard run == wordsRun else { return }
        switch event {
        case .status(let status):
            wordsStatus = status
        case .result(let result):
            converse.wordsHeard(result)                       // (w22 C2) the guest's words, read, never changed
            words.take(result)
            wordsExpiry?.cancel()
            wordsExpiry = Task { [weak self] in
                try? await Task.sleep(for: Self.wordsLinger)
                guard !Task.isCancelled, let self, self.wordsRun == run else { return }
                self.words.clear()
            }
        }
    }

    /// A run ended (off the record, an end): its words leave the screen at once.
    func wordsStopped(_ run: Int, why: String) {
        guard run == wordsRun else { return }
        dropWords(why)
    }

    /// The words leave the screen now; the run's later reports are ignored. A status that says the words cannot
    /// work stays, so the technical view keeps saying why.
    private func dropWords(_ why: String) {
        wordsRun = nil
        wordsExpiry?.cancel()
        words.clear()
        switch wordsStatus {
        case .unavailable, .off, .offInMenu: break
        default: wordsStatus = .paused(why)
        }
    }

    /// A `listener` message (seat W5 Server): `thinking` opens a request, `done` gives its outcome, calls and the
    /// session's spend. Unknown fields are ignored; a `done` with no `thinking` before it opens a row of its own.
    private func listenerReported(_ msg: [String: Any]) {
        guard let id = msg["id"] as? String else { return }
        let at = (msg["at"] as? String).flatMap(Clock.parse) ?? Date()
        let index = requests.firstIndex { $0.id == id }
        switch msg["state"] as? String {
        case "thinking":
            // A `thinking` for an id already shown (a restarted server reusing ids) starts that row afresh, on top.
            if let index { requests.remove(at: index) }
            requests.insert(ListenerRequest(id: id, startedAt: at, trigger: ListenerRequest.trigger(msg["trigger"])),
                            at: 0)
            // (w13, F60) Jev's gate opened: a card waits in the feed while it is written.
            if let jev = JevMoment(msg["jev"]) { pend(id, at: at, jev: jev) }
        case "done":
            unpend(id)   // (w13, F60) a gate request that ended with no card in its pending card's place
            if let index {
                requests[index].finish(msg, at: at)
            } else {
                var request = ListenerRequest(id: id)
                request.finish(msg, at: at)
                requests.insert(request, at: 0)
            }
            if let usd = msg["spend_usd"] as? NSNumber { spend = usd.doubleValue }
        default:
            return
        }
        if requests.count > Self.maxRequests { requests.removeLast(requests.count - Self.maxRequests) }
    }

    private func setSpeech(_ id: String, _ state: Card.Speech, from: Set<Card.Speech>) {
        guard let i = cards.firstIndex(where: { $0.id == id }), let now = cards[i].speech, from.contains(now) else { return }
        cards[i].speech = state
        saveFeed()
    }

    /// Keeps the message for the technical view; a `status` that follows a `status` folds into its row.
    private func keepRaw(_ type: String, _ data: Data) {
        let full = String(decoding: data, as: UTF8.self)
        let text = full.count > Self.rawCharacters ? String(full.prefix(Self.rawCharacters)) + "…" : full
        if type == "status", rawEvents.first?.type == "status" {
            rawEvents[0].text = text
            rawEvents[0].at = Date()
            rawEvents[0].count += 1
            return
        }
        rawCount += 1
        rawEvents.insert(RawEvent(id: rawCount, type: type, text: text, at: Date()), at: 0)
        if rawEvents.count > Self.maxRaw { rawEvents.removeLast(rawEvents.count - Self.maxRaw) }
    }

    private static let maxRequests = 60
    private static let maxRaw = 8
    private static let rawCharacters = 360

    // MARK: helpers

    /// The session's mode as the server reports it (a `mode` event or a `status`), which a viewer may have changed.
    /// *(w16, talk signal)* With it the talk started, from a `status` that has the key (`talk`; nil inside: JSON null):
    /// under the same rule, never while a tap of his waits; casual clears it; no key leaves it. His waiting taps are
    /// confirmed as the engine confirms them (`SessionEngine.confirmed`, `modeAt` as there): by mode alone, the report
    /// that confirms one is not followed; by time, the report that confirms the last is. *(w22 T2)* `by`: who set it
    /// (a `status`'s `mode_by`, a `mode` event's `by`); a change the room made (`room`) holds the talk key's taps for
    /// a moment (`tapTalk`). Nothing is sent for it: the mode is the server's already.
    private func modeReported(_ value: Any?, talk: String?? = nil, modeAt: String?? = nil, by: Any? = nil) {
        guard let raw = value as? String, let reported = Mode(rawValue: raw) else { return }
        if !awaitingModes.isEmpty {
            awaitingModes.removeFirst(SessionEngine.confirmed(awaitingModes, reported: raw, modeAt: modeAt))
            guard modeAt != nil, awaitingModes.isEmpty else { return }
        }
        let started: String? = reported == .casual ? nil : (talk ?? startedTalk)
        if started != startedTalk { startedTalk = started }
        if started == nil { startedFrom = nil }
        guard reported != mode else { return }
        mode = reported
        if by as? String == "room" {
            roomMovedModeAt = Date()
            feedLog.notice("mode \(raw, privacy: .public): set by the room")
        }
        if reported == .talk { silence() }
    }

    private func resetSessionState() {
        noteBehind(0)   // (w16) a new session starts caught up; its engine reports from there
        noteTrip(nil)   // (w16, F64) with no round trip yet
        voice.stop()
        wordsRun = nil
        wordsExpiry?.cancel()
        words = WordsOnScreen()
        wordsStatus = config.words == .off ? .off : settings.words == .off ? .offInMenu
            : wordsProblem.map { .unavailable($0) } ?? .starting
        feedback = [:]
        sends = [:]
        page = nil
        drawer = nil
        quietPage = nil
        drafts = [:]
        draftsForCaptain = []
        closed = []
        undo = nil
        missed = 0
        feedMovedAt = nil
        feedStill = nil
        wentByItself = []
        pageChangedAt = nil
        threads = [:]
        mores = [:]
        raw = [:]
        replaced = [:]
        held = [:]
        asked = [:]
        asking = []
        askClock?.cancel()
        askClock = nil
        renderWhenDrawn = []
        ownCount = 0
        sessionBegan = nil
        leave.close()
        dossiers = [:]
        requests = []
        rawEvents = []
        energy = nil
        energyState = .unavailable
        energyAnswers = [:]
        energyRefs = [:]
        energySwitchSent = nil
        capturing = false
        epoch += 1
        awaitingModes = []
        lastModeTap = nil
        confirmsByTap = false
        startedTalk = nil
        startedFrom = nil
        oneEnd = false
        catchingUp = nil
        replaying = false
        link = .offline
        onRecord = true
        offSince = nil
        startedAt = nil
        began = nil
        sessionID = nil
        spend = 0
        serverSpend = nil      // (w20)
        mixerOnServer = nil
        speakerOnServer = nil  // (D2)
        decideBy = nil
        mixerEdit = nil
        lines = []
        cards = []
        proposals = []
        surfaced = nil
        lastCardAt = nil
        photos = [:]
        ending = false
        problem = nil
        reported = []
        voiced = []
        spokenOffers = [:]
        stoppedBeforeSound = []
        pressedAt = [:]
        cardsSaying = [:]                                     // (F61)
        sayCards = false
        strikeOn = false                                      // (d3)
        struckEvents = []                                     // (d3; Astra on a1ea8994, item 1)
        strikesTapped = [:]
        strikesOut = []
        strikesDone = []
        strikesLapsed = []
        noAIs = nil
        askingBack = false
        badgeGate = false
        notifyGate = false
        askCount = 0
        // (w15, 9:52 AM) A new scope: an earlier session's notifications (or one from before a relaunch) do nothing,
        // and none of them is left on the lock screen.
        alertScope = String(UUID().uuidString.prefix(8))
        alerts?.clear()
    }

    private static func number(_ value: Any?) -> Double {
        (value as? NSNumber)?.doubleValue ?? 0
    }

    private static func date(_ value: Any?) -> Date {
        (value as? String).flatMap(Clock.parse) ?? Date()
    }

    /// A `person` as a card carries it; (w16) the programme's speakers are read the same way.
    nonisolated static func person(_ value: Any?) -> Person? {
        guard let p = value as? [String: Any], let slug = p["slug"] as? String else { return nil }
        let talks = (p["talks"] as? [[String: Any]] ?? []).compactMap { t -> Talk? in
            guard let start = (t["starts_at"] as? String).flatMap(Clock.parse) else { return nil }
            return Talk(startsAt: start, endsAt: (t["ends_at"] as? String).flatMap(Clock.parse),
                        stage: t["stage"] as? String ?? "", title: t["title"] as? String ?? "",
                        description: t["description"] as? String ?? "", url: t["url"] as? String ?? "")
        }
        let speaking = (p["speaking"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        var person = Person(slug: slug, name: p["name"] as? String ?? slug, oneLine: p["one_line"] as? String ?? "",
                            lookFor: p["look_for"] as? String ?? "", openers: p["openers"] as? [String] ?? [],
                            photo: p["photo"] as? String, speaking: speaking,
                            talks: talks.sorted { $0.startsAt < $1.startsAt })
        person.listedAs = p["listed_as"] as? String ?? ""
        person.track = p["track"] as? String ?? ""
        person.handles = p["handles"] as? String ?? ""
        person.lately = p["lately"] as? String ?? ""
        if let site = p["site_profile"] as? [String: Any] {
            // (w13) `line_md` and `about_md`, their own words with inline links, when the people file has them (set
            // only where a link exists); the plain ones otherwise.
            func words(_ key: String) -> String {
                let md = site[key + "_md"] as? String ?? ""
                return md.isEmpty ? site[key] as? String ?? "" : md
            }
            person.siteProfile = SiteProfile(line: words("line"), about: words("about"),
                                             links: site["links"] as? [String] ?? [], url: site["url"] as? String ?? "")
        }
        person.status = (p["status"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        person.statusNote = p["status_note"] as? String ?? ""
        person.links = (p["links"] as? [Any] ?? []).compactMap { item -> PersonLink? in
            guard let link = item as? [String: Any], let url = (link["url"] as? String).flatMap(PersonLinks.web) else { return nil }
            let kind = (link["kind"] as? String).flatMap(PersonLink.Kind.init(rawValue:)) ?? .other
            return PersonLink(kind: kind, url: url, label: link["label"] as? String ?? "")
        }
        person.xBio = p["x_bio"] as? String ?? ""
        person.kind = p["kind"] as? String ?? ""                              // (w21)
        person.notes = PersonNote.list(p["notes"])
        person.notesCount = max((p["notes_count"] as? NSNumber)?.intValue ?? 0, person.notes.count)
        return person
    }
}
