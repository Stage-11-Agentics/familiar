import Foundation
import Observation

/// *(w22 C2)* Conversation mode, the phone's side (PROTOCOL.md, "Day 2 (w22)", C): a guest talks with the session's
/// agent through his phone and reads its answers in large type on the guest screen (`ConverseView`). Nothing is spoken
/// (Atin, Sat Dec 5, 1:02 AM: guests read the answers).
///
/// - The Menu's last row opens it: `converse` `{id, on: true, agent, at}`. The server answers `converse`
///   `{id, state: "open" | "closed", reason?}`; turns go only once it says open.
/// - A turn is a `say` `{text, ref, converse, heard, at}`: the guest's words from the phone's own recognizer after
///   `pause` (1.5 s) with no new word (`heard: true`), or on SEND (what was typed, `heard: false`; with nothing typed,
///   the words heard so far). It goes by the engine's `say` path: kept, and sent again on each new link, until a card or
///   an `error` with its ref settles it.
/// - The words come from `AppModel.wordsReported`, the screen's own feed of the recognizer's results: this file reads
///   them and changes neither the audio session nor the recognizer. Recording goes on throughout.
/// - A card with `converse` (or answering one of its turns) is the guest screen's, never the feed's.
/// - It ends on END (`converse` `on: false`, and the screen goes at once), when the server closes it (a goodbye, 90 s
///   with no turn, off the record: the screen reads ENDED and goes by itself after `endedFor`), off the record, at the
///   session's end, and after `idleAfter` with no turn, answer or word (a link that never came back).
@MainActor
@Observable
final class Converse {
    /// Where the conversation stands.
    enum Phase: Equatable {
        /// No guest screen.
        case closed
        /// The guest screen is up and `converse` on has gone; the server has not opened it yet.
        case opening
        /// The server opened it: turns go.
        case open
        /// It ended (why, in words for the guest); the screen reads ENDED and goes by itself after `endedFor`.
        case ended(String)
    }

    /// One line of the conversation: the guest's turn, the agent's answer, or a notice (no answer, not sent).
    struct Line: Identifiable, Equatable {
        enum Who: String { case guest, agent, notice }
        let id: String
        let who: Who
        var text: String
        let at: Date
    }

    private(set) var phase: Phase = .closed
    /// The conversation's id (`v` and 16 hex digits), from its opening until the screen goes.
    private(set) var id: String?
    /// Who answers: the session's agent when it opened.
    private(set) var agent: Agent = .gregorovich
    private(set) var lines: [Line] = []
    /// The refs of the turns sent and not yet answered.
    private(set) var waiting: Set<String> = []
    /// The refs of turns refused (an `error` with the ref): their line reads NOT SENT.
    private(set) var notSent: Set<String> = []
    /// What the guest has typed, not yet sent.
    var draft = ""
    /// The keyboard is up: words heard are shown but go only on SEND, so a guest typing is never cut off.
    var typing = false

    /// The words heard since the last turn: final ones, then the volatile ones after them.
    private var settled: [HeardWord] = []
    private var volatile: [HeardWord] = []
    /// Session seconds up to which words are spoken for: sent in a turn, or heard before the screen opened.
    @ObservationIgnored private var cut = -Double.infinity
    /// The end of the newest result heard, whatever the screen was doing.
    @ObservationIgnored private var latestEnd = -Double.infinity
    /// The last turn sent from words heard, as keys, and when: a final result for the same speech that comes after it
    /// (its times earlier than the volatile estimate's) is not a second turn.
    @ObservationIgnored private var lastHeardTurn: (keys: Set<String>, at: Date)?
    /// The last turn, answer or word: the phone's own idle close counts from it.
    @ObservationIgnored private(set) var lastActivity = Date.distantPast
    @ObservationIgnored private weak var model: AppModel?
    @ObservationIgnored private var pauseTimer: Task<Void, Never>?
    @ObservationIgnored private var idleTimer: Task<Void, Never>?
    @ObservationIgnored private var openTimer: Task<Void, Never>?
    @ObservationIgnored private var endedTimer: Task<Void, Never>?

    /// Seconds with no new word that end a spoken turn (the ticket's 1.5 s).
    @ObservationIgnored var pause: TimeInterval = 1.5
    /// Seconds with no turn, answer or word after which the phone closes it itself; the server closes at 90 s, so this
    /// is for a link that is not there to say so.
    @ObservationIgnored var idleAfter: TimeInterval = 100
    /// Seconds the server has to open it before the screen says it could not.
    @ObservationIgnored var openWait: TimeInterval = 20
    /// Seconds ENDED stays on screen after the server closed it.
    @ObservationIgnored var endedFor: TimeInterval = 8
    /// A final result this soon after a heard turn, holding no word that turn lacked, is that turn's speech again.
    static let echoWindow: TimeInterval = 4

    /// The one line the screen opens with.
    static func notice(_ agent: Agent) -> String {
        "You're talking with \(agent.displayName), an AI, through Atin's phone. This is recorded."
    }

    var isOn: Bool { phase == .opening || phase == .open }
    var isEnded: Bool { if case .ended = phase { true } else { false } }
    /// A turn is out and its answer has not come.
    var thinking: Bool { !waiting.isEmpty }

    /// The words heard since the last turn, as the screen shows them: settled, then volatile.
    var heard: (settled: String, volatile: String) {
        (settled.map(\.text).joined(), volatile.map(\.text).joined())
    }

    /// The newest answer, for the large type.
    var answer: Line? { lines.last { $0.who == .agent } }

    // MARK: opening and ending

    /// The guest screen opens on the session on screen, on the record: `converse` on goes, and turns wait for the server
    /// to open it. False (nothing sent) with no live session, off the record, or one already on.
    @discardableResult
    func open(_ model: AppModel, now: Date = Date()) -> Bool {
        guard !isOn, model.screen == .live, model.onRecord, !model.ending else { return false }
        stopTimers()
        clear()
        let id = Self.newID()
        guard model.converseSend(["type": "converse", "id": id, "on": true, "agent": model.agent.rawValue,
                                  "at": Clock.stamp(now)]) else { return false }
        self.model = model
        self.id = id
        agent = model.agent
        // What was said before it opened is not the guest's.
        cut = latestEnd
        phase = .opening
        touch(now)
        openTimer = after(openWait) { me in
            if me.phase == .opening { me.finish("Familiar's server did not answer.", sendOff: true) }
        }
        feedLog.notice("converse \(id, privacy: .public) opening")
        return true
    }

    /// END: `converse` off goes, and the screen goes at once. On an ENDED screen it only closes it.
    func end() {
        if isOn { finish(nil, sendOff: true) }
        dismiss()
    }

    /// Off the record: off goes (the server closes it too), and the screen says why.
    func offRecord() {
        guard isOn else { return }
        finish("Off the record. Nothing more is sent.", sendOff: true)
    }

    /// The session ended (End, or the server's): the screen goes at once; nothing more can go. Its word times go with it
    /// (the next session's start at 0), whether or not a conversation was on.
    func sessionOver() {
        latestEnd = -.infinity
        cut = -.infinity
        guard phase != .closed else { return }
        if let model { model.converseForget(Array(waiting)) }
        dismiss()
    }

    /// The conversation is over: what waits is forgotten, and with a reason the screen reads ENDED for `endedFor`.
    private func finish(_ why: String?, sendOff: Bool) {
        guard let id else { return }
        if sendOff {
            _ = model?.converseSend(["type": "converse", "id": id, "on": false, "agent": agent.rawValue,
                                     "at": Clock.stamp()])
        }
        model?.converseForget(Array(waiting))
        waiting = []
        stopTimers()
        feedLog.notice("converse \(id, privacy: .public) ended: \(why ?? "END", privacy: .public)")
        guard let why else { return }
        phase = .ended(why)
        endedTimer = after(endedFor) { me in if me.isEnded { me.dismiss() } }
    }

    /// The guest screen goes.
    func dismiss() {
        stopTimers()
        clear()
        phase = .closed
    }

    private func clear() {
        id = nil
        lines = []
        waiting = []
        notSent = []
        draft = ""
        typing = false
        settled = []
        volatile = []
        lastHeardTurn = nil
    }

    private func stopTimers() {
        for timer in [pauseTimer, idleTimer, openTimer, endedTimer] { timer?.cancel() }
        pauseTimer = nil
        idleTimer = nil
        openTimer = nil
        endedTimer = nil
    }

    // MARK: the server

    /// The server's `converse`: open lets turns go (words already waiting go now); closed ends it with its reason.
    func serverSaid(_ msg: [String: Any]) {
        guard let said = msg["id"] as? String, said == id else { return }
        switch msg["state"] as? String {
        case "open":
            guard phase == .opening else { return }
            openTimer?.cancel()
            phase = .open
            touch()
            feedLog.notice("converse \(said, privacy: .public) open")
            if !typing, draft.isEmpty, pauseTimer == nil { pauseEnded() }
        case "closed":
            guard isOn else { return }
            finish(Self.words(reason: msg["reason"] as? String), sendOff: false)
        default:
            return
        }
    }

    /// What the guest screen says for a server's close.
    nonisolated static func words(reason: String?) -> String {
        switch reason {
        case "goodbye": "Goodbye."
        case "idle": "Ended after a quiet minute and a half."
        case "off_record": "Off the record. Nothing more is sent."
        case "stopped": "The session ended."
        case "off": "Conversation mode is off on Familiar's server."
        case "end": "Ended."
        default: "Ended."
        }
    }

    /// A card: the guest screen's when it names a conversation (`converse`) or answers one of this one's turns. A
    /// conversation's card is never the feed's, this one's or an earlier one's (a late answer is dropped). The guest's own
    /// turn written back (`who: guest`) is already on screen. One answer may settle several turns (`ref` the newest,
    /// `refs` all of them: turns taken while an answer was written). True when it was a conversation's.
    func card(_ msg: [String: Any]) -> Bool {
        let refs = SessionEngine.refs(msg)
        let named = msg["converse"] as? String
        guard named != nil || refs.contains(where: { lines.contains(id: $0, who: .guest) }) else { return false }
        guard named == nil || named == id, id != nil else { return true }
        guard msg["who"] as? String != "guest", let cardID = msg["id"] as? String, !lines.contains(id: cardID) else {
            return true
        }
        let notice = msg["kind"] as? String == "notice"
        let at = (msg["emitted_at"] as? String).flatMap(Clock.parse) ?? Date()
        lines.append(Line(id: cardID, who: notice ? .notice : .agent, text: msg["text"] as? String ?? "", at: at))
        waiting.subtract(refs)
        touch()
        return true
    }

    /// An `error`: a turn of this conversation's refused reads NOT SENT; a server that does not know `converse` (one
    /// before C1, or with it off) ends the opening.
    func refused(_ msg: [String: Any]) {
        if let ref = msg["ref"] as? String, lines.contains(id: ref, who: .guest) {
            waiting.remove(ref)
            notSent.insert(ref)
            if msg["code"] as? String == "converse_closed", isOn { finish(Self.words(reason: nil), sendOff: false) }
            return
        }
        if phase == .opening, msg["ref"] == nil, (msg["message"] as? String)?.contains("converse") == true {
            finish(Self.words(reason: "off"), sendOff: false)
        }
    }

    // MARK: the guest's words

    /// A result of the phone's own recognizer (every one the screen is given, on the record): while the screen is up,
    /// the words after `cut` are the guest's turn in the making; `pause` with no new word sends it.
    func wordsHeard(_ result: WordsResult, now: Date = Date()) {
        if result.end.isFinite { latestEnd = max(latestEnd, result.end) }
        guard isOn else { return }
        let fresh = result.words.filter { !$0.covered(by: cut) }
        // A result re-estimated after a turn went (final, or a volatile one whose range widened into the pause) can
        // carry its words again with later times: inside `echoWindow`, words that are all in that turn are dropped.
        if let last = lastHeardTurn, now.timeIntervalSince(last.at) < Self.echoWindow, !fresh.isEmpty,
           Set(HeardWord.keys(fresh.map(\.text).joined())).isSubset(of: last.keys) {
            volatile = []
            return
        }
        if result.final {
            volatile = []
            settled += fresh
        } else {
            volatile = fresh
        }
        guard !fresh.isEmpty else { return }
        touch(now)
        pauseTimer?.cancel()
        pauseTimer = after(pause) { me in
            me.pauseTimer = nil
            me.pauseEnded()
        }
    }

    /// `pause` passed with no new word: what was heard goes as a turn, unless the guest is typing (it waits for SEND).
    private func pauseEnded() {
        guard phase == .open, !typing, draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        sendHeard()
    }

    /// SEND: what was typed goes (the words heard meanwhile are dropped: the guest chose to type); with nothing typed,
    /// the words heard so far go now. False when nothing went.
    @discardableResult
    func send(now: Date = Date()) -> Bool {
        guard phase == .open else { return false }
        let typed = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !typed.isEmpty else { return sendHeard(now: now) }
        guard turn(typed, heard: false, upTo: latestEnd, now: now) else { return false }
        draft = ""
        return true
    }

    @discardableResult
    private func sendHeard(now: Date = Date()) -> Bool {
        let words = settled + volatile
        let text = words.map(\.text).joined().split(whereSeparator: \.isWhitespace).joined(separator: " ")
        guard text.contains(where: { $0.isLetter || $0.isNumber }) else { return false }
        guard turn(text, heard: true, upTo: words.map(\.end).max() ?? latestEnd, now: now) else { return false }
        lastHeardTurn = (Set(HeardWord.keys(text)), now)
        return true
    }

    /// One turn: a `say` with this conversation's id, on the guest screen at once.
    private func turn(_ text: String, heard: Bool, upTo end: Double, now: Date) -> Bool {
        guard let id, let model else { return false }
        let ref = "q" + Self.hex(16)
        let message: [String: Any] = ["type": "say", "text": String(text.prefix(2_000)), "ref": ref, "converse": id,
                                      "heard": heard, "at": Clock.stamp(now)]
        guard model.converseSend(message, turn: ref) else { return false }
        lines.append(Line(id: ref, who: .guest, text: text, at: now))
        waiting.insert(ref)
        cut = max(cut, end)
        settled = []
        volatile = []
        touch(now)
        return true
    }

    // MARK: time

    /// A turn, an answer or a word: the idle close counts from here.
    private func touch(_ now: Date = Date()) {
        lastActivity = now
        idleTimer?.cancel()
        idleTimer = after(idleAfter) { me in
            guard me.isOn else { return }
            me.finish(Self.words(reason: "idle"), sendOff: true)
        }
    }

    /// Runs `body` on the main actor after `seconds`, unless cancelled first.
    private func after(_ seconds: TimeInterval,
                       _ body: @escaping @MainActor @Sendable (Converse) -> Void) -> Task<Void, Never> {
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(seconds))
            guard !Task.isCancelled, let self else { return }
            body(self)
        }
    }

    nonisolated static func newID() -> String { "v" + hex(16) }

    nonisolated static func hex(_ count: Int) -> String {
        String(UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased().prefix(count))
    }
}

private extension Array where Element == Converse.Line {
    func contains(id: String, who: Converse.Line.Who? = nil) -> Bool {
        contains { $0.id == id && (who == nil || $0.who == who) }
    }
}

extension AppModel {
    /// *(w22 C2)* The Menu's TALK WITH row: the Menu goes and the guest screen comes. False (the Menu stays) when it
    /// cannot open: no live session, off the record.
    @discardableResult
    func openConverse() -> Bool {
        guard converse.open(self) else { return false }
        closeMenu()
        return true
    }

    /// *(w22 C2)* Why the Menu's row cannot open the guest screen now, in its value's words; nil when it can.
    var converseBlocked: String? {
        if screen != .live || ending { return "No session" }
        if !onRecord { return "Off the record" }
        return nil
    }
}
