import Foundation
import os

private let backupLog = Logger(subsystem: "com.gregorovich.familiar", category: "backup")

/// The phone's own copy of a session (PROTOCOL.md: the phone's recording comes first):
/// `Library/Application Support/Familiar/sessions/<session_id>/audio.pcm` (s16le mono 16 kHz) beside `session.json`.
/// Used only on the session engine's queue.
///
/// A recording begins at the Start tap, before the server has answered: until `started` names it, it lives in
/// `sessions/pending-<start_id>/` and is renamed to `sessions/<session_id>/` when the server's id arrives. The
/// `start_id` makes a repeated `start` (a lost `started`) reattach the same server session.
final class LocalSession {
    struct Meta: Codable {
        var session_id: String
        var server: String
        var realm: String
        var mode: String
        var started_at: String
        var samples_written: UInt64
        var samples_acked: UInt64
        var stopped_at: String?
        /// Whether the company consent was given (nil in a session written before this field: unknown).
        var consented: Bool?
        /// Whether the session was off the record when the app last left it (nil in a session written before this
        /// field: unknown).
        var off_record: Bool?
        /// The phone's id for its `start`, the same on every retry.
        var start_id: String?
        /// The input recorded (`file:<basename>` or a microphone's name).
        var input: String?
        /// For a file input: the local time its first frame played. The file stands in for the room, so after a
        /// relaunch it carries on at its real-time position from here (nothing once that is past its end).
        var source_origin: String?
        /// End was tapped: the last sample of the session. Capture stays closed; `stop` follows the ack of this sample.
        var end_sample: UInt64?
        /// The company consent was tapped but the server has not yet confirmed it (its `status.consent`): it goes
        /// again, with its note, before any audio on the next link.
        var consent_pending: Bool?
        var consent_note: String?
        /// The session's mode as the phone last knew it (Atin's tap, or the server's report); nil: the start mode.
        var mode_now: String?
        /// *(w16, talk signal)* The talk whose START is in force as the phone last knew it (his START, or the server's
        /// `status.talk`); nil: none, in casual mode always.
        var started_talk: String?
        /// *(w16, talk signal)* The mode a START left (talk under NEVER, or casual), while its talk is started: its END
        /// goes back to it.
        var started_from: String?
        /// *(w22 T2)* The server's newest `status` had `mode_by` (the room's switch `offer` or `on`): one END always
        /// returns him to casual, whatever `started_from` says.
        var one_end: Bool?
        /// Atin's taps the server has not yet confirmed, in tap order (see `Intent`).
        var intents: [Intent]?
        /// *(w13 My Card)* The cards he left (MY CARD on the record) the server has not yet answered (see `CardLeft`).
        var cards_left: [CardLeft]?
        /// Spans being removed from the file (see `remove`): kept until the file and these fields agree, so a failed
        /// write or a kill in between finishes it later, and nothing past its first span goes out meanwhile.
        var removing: Removal?
        /// The recording's wall clock: each run is a sample index and the local time (seconds since 1970) its chunk
        /// was recorded; the samples after it, up to the next run, follow at the sample rate. A chunk that arrives off
        /// that pace starts a new run, so every chunk's time is known to within `ClockRun.tolerance`.
        var clock: [ClockRun]?
        /// The agent the session was started for (`gregorovich` or `phosphor`); nil: GregorOvich.
        var agent: String?
        /// (w15) Off the record because a speaker asked for no AIs (nil on the record, or off by his own tap).
        var no_ais: NoAIsLeave?
        /// *(w13)* When End was tapped, for the line between this session and the next in the day's feed.
        var ended_at: String?
    }

    /// Off-the-record spans `[from, to)` leaving the file, in order and apart. What came after each moves up.
    struct Removal: Codable {
        struct Span: Codable, Equatable {
            var from: UInt64
            var to: UInt64
        }

        var spans: [Span]
        /// The file without the spans is written in full beside the old one (`audio.pcm.next`); only the rename is
        /// left. Saved before the rename, so an open after a kill knows which file it has.
        var staged: Bool?

        /// Where a sample index of the file before the removal falls after it.
        func moved(_ sample: UInt64) -> UInt64 {
            var removed: UInt64 = 0
            for span in spans {
                if sample <= span.from { break }
                if sample < span.to { return span.from - removed }
                removed += span.to - span.from
            }
            return sample - removed
        }
    }

    struct ClockRun: Codable {
        static let tolerance = 0.1
        var sample: UInt64
        var at: Double
    }

    /// An off-the-record span in wall time (`to` nil: still off).
    struct WallSpan {
        var from: Date
        var to: Date?
    }

    /// How far a span reaches past its two ends when it is mapped onto the recording (PROTOCOL.md).
    static let spanMargin = 0.25

    /// An off-the-record, back-on or mode tap of Atin's, kept from the tap until the server confirms it: it goes
    /// again, in order, on every link (across relaunches too), after the audio recorded before it (`sample`).
    struct Intent: Codable {
        var seq: Int
        /// The message it sends: `ai_out`, `ai_in` or `mode`; *(w15 head B, the Merge Captain's verification of
        /// bb30816d)* or `no_ais_stay`, his STAY, kept so a relaunch still sends it.
        var type: String
        var mode: String?
        /// The recording's length at the tap: the samples before it go first.
        var sample: UInt64
        var tapped_at: String
        /// (w15) An `ai_out` for a speaker's request: `reason` `no_ais`, who heard it, the words, and when (`at`).
        var reason: String?
        var by: String?
        var heard: String?
        var at: String?
        /// *(w16, talk signal)* A `mode` from a card's START / END: the talk it names (the card's `signal.talk`). None
        /// from the Menu, nor in a session kept before this was.
        var talk: String?
        /// *(w22)* A `highlight`: the press's id and how it was pressed (`via`); its `sample` goes with it.
        var highlight: String?
        var via: String?

        var message: [String: String] {
            var msg = ["type": type]
            if let highlight {                       // (w22) the press, at the time it was made
                msg["id"] = highlight
                msg["at"] = tapped_at
            }
            if let via { msg["via"] = via }
            if let mode { msg["mode"] = mode }
            if let talk { msg["talk"] = talk }
            if let reason { msg["reason"] = reason }
            if let by { msg["by"] = by }
            if let heard { msg["heard"] = heard }
            if let at { msg["at"] = at }
            if type == "mode" { msg["at"] = tapped_at }   // (w16) the tap's own time: the server's `status.mode_at`
            return msg
        }

        var isRecord: Bool { type == "ai_out" || type == "ai_in" }
        /// His STAY: it goes ahead of the audio, `sample` its `samples` (moved with the file, as every boundary).
        var isStay: Bool { type == Self.stay }
        static let stay = "no_ais_stay"
        /// *(w22)* HIGHLIGHT: it goes after the audio before it, and says where the press was in it (`sample`).
        var isHighlight: Bool { highlight != nil }
        static let press = "highlight"
    }

    /// *(w13 My Card)* His card left (MY CARD on the record), kept from the open until the server answers its `ref`: it
    /// goes again on every link (across relaunches too), after the audio recorded before it (`sample`), so the server
    /// reads the conversation up to there however late it arrives.
    struct CardLeft: Codable, Equatable {
        var ref: String
        /// When he left it, on the phone's clock (`Clock.stamp`).
        var at: String
        /// The person whose page it was opened from.
        var with: String?
        var tz: String
        var sample: UInt64

        /// With its place (`sample`), so a resend minutes later still reads its own moment (the verifier, 11:25 AM).
        var message: [String: Any] {
            var msg: [String: Any] = ["type": "leave", "ref": ref, "at": at, "tz": tz, "sample": sample]
            if let with { msg["with"] = with }
            return msg
        }
    }

    static let pendingPrefix = "pending-"

    static var root: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        return base.appendingPathComponent("Familiar", isDirectory: true)
    }

    static var sessionsRoot: URL { root.appendingPathComponent("sessions", isDirectory: true) }

    /// Room audio, transcripts, cards and notes go only to our own nodes, never to iCloud Backup: the whole data folder
    /// is excluded (the flag covers everything under it). Made first when missing; called at launch, after FAMILIAR_RESET
    /// and wherever the folder may be made again. Failures are logged by name only.
    @discardableResult
    static func keepRootOutOfBackup() -> Bool {
        var url = root
        do {
            try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
            if try url.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup == true { return true }
            var values = URLResourceValues()
            values.isExcludedFromBackup = true
            try url.setResourceValues(values)
            return true
        } catch {
            backupLog.error("data folder not kept out of backup: \((error as NSError).domain, privacy: .public) \((error as NSError).code, privacy: .public)")
            return false
        }
    }

    private(set) var dir: URL
    private(set) var meta: Meta
    private var handle: FileHandle?
    private var savedAt = Date.distantPast
    /// *(w16, talk signal)* The time of the newest mode tap made here (`modeTime`).
    private var lastModeTap: Date?

    var id: String { meta.session_id }
    var samplesWritten: UInt64 { meta.samples_written }
    var samplesAcked: UInt64 { meta.samples_acked }
    var finished: Bool { meta.stopped_at != nil }
    /// An unknown consent counts as not given: a company session waits for the tap again.
    var consented: Bool { meta.consented ?? (meta.realm != Realm.company.rawValue) }
    /// The off-the-record gate as last saved, or nil when this session never saved it.
    var offRecordKnown: Bool? { meta.off_record }
    /// An unknown gate counts as off until the server says otherwise.
    var offRecord: Bool { meta.off_record ?? true }
    var serverURL: URL? { URL(string: meta.server) }
    /// Not yet named by the server: the next hello is `start` (with `start_id`), not `resume`.
    var pending: Bool { meta.session_id.hasPrefix(Self.pendingPrefix) }
    var endSample: UInt64? { meta.end_sample }
    /// *(w12)* The recording's key for `Recorders`: its `start_id`, which never changes (a session saved without one, its
    /// id).
    var recordingKey: String { meta.start_id ?? meta.session_id }
    var consentPending: Bool { meta.consent_pending == true }
    var consentNote: String? { meta.consent_note }
    var intents: [Intent] { meta.intents ?? [] }
    var cardsLeft: [CardLeft] { meta.cards_left ?? [] }
    /// The mode on screen: Atin's last tap, else the server's last report, else the start mode.
    var modeNow: Mode { Mode(rawValue: meta.mode_now ?? meta.mode) ?? .talk }
    /// *(w16, talk signal)* The talk whose START is in force, as kept beside `modeNow`.
    var startedTalk: String? { modeNow == .talk ? meta.started_talk : nil }
    /// *(w16, talk signal)* The mode the START in force left, kept beside it.
    var startedFrom: Mode? { startedTalk == nil ? nil : meta.started_from.flatMap(Mode.init(rawValue:)) }
    /// *(w22 T2)* One END returns him to casual, as the server last said (`status` with `mode_by`).
    var oneEnd: Bool { meta.one_end == true }
    func serverEndsOnce(_ on: Bool) {
        guard on != oneEnd else { return }
        meta.one_end = on ? true : nil
        save()
    }
    /// The off-the-record state Atin last asked for and the server has not confirmed (true: off).
    var pendingOut: Bool? { intents.last(where: \.isRecord).map { $0.type == "ai_out" } }
    /// The mode Atin last asked for and the server has not confirmed.
    var pendingMode: Mode? { pendingModes.last }
    /// Every mode tap the server has not yet confirmed, in tap order.
    var pendingModes: [Mode] { intents.filter { $0.type == "mode" }.compactMap { $0.mode.flatMap { Mode(rawValue: $0) } } }

    private init(dir: URL, meta: Meta) {
        self.dir = dir
        self.meta = meta
        // A removal a kill or a failed write interrupted is finished first; if it fails again it stays pending and
        // every field stays in the file's old positions.
        if meta.removing != nil { finishRemoval() }
        // The file is the truth: a crash may have written samples the metadata never counted. Its size is read
        // without opening it; the file is opened on first use.
        let size = Self.samples(in: dir.appendingPathComponent("audio.pcm"))
        self.meta.samples_written = size
        self.meta.samples_acked = min(self.meta.samples_acked, self.meta.samples_written)
        if let end = self.meta.end_sample { self.meta.end_sample = min(end, self.meta.samples_written) }
        self.meta.clock = self.meta.clock?.filter { $0.sample < size || $0.sample == 0 }
        clampIntents()
    }

    deinit {
        try? handle?.close()
    }

    /// A new recording at the Start tap, named by the server later (`adopt`).
    static func begin(startID: String, server: URL, realm: Realm, mode: Mode, agent: String, consented: Bool,
                      offRecord: Bool) throws -> LocalSession {
        let id = pendingPrefix + startID
        let dir = sessionsRoot.appendingPathComponent(id, isDirectory: true)
        keepRootOutOfBackup()   // the folder may have been removed since launch
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let audio = dir.appendingPathComponent("audio.pcm")
        guard FileManager.default.createFile(atPath: audio.path, contents: nil) else {
            throw CocoaError(.fileWriteUnknown, userInfo: [NSFilePathErrorKey: audio.path])
        }
        var meta = Meta(session_id: id, server: server.absoluteString, realm: realm.rawValue, mode: mode.rawValue,
                        started_at: Clock.stamp(), samples_written: 0, samples_acked: 0, stopped_at: nil,
                        consented: consented, off_record: offRecord, start_id: startID)
        meta.agent = agent
        let session = LocalSession(dir: dir, meta: meta)
        try session.saveNow()
        return session
    }

    static func open(_ dir: URL) -> LocalSession? {
        readMeta(dir).map { LocalSession(dir: dir, meta: $0) }
    }

    /// A stored session's metadata alone: nothing is opened, repaired or finished. (w13) The folder's name is the
    /// truth for its id: a kill between `adopt`'s move and its save leaves the server's name on the folder and the
    /// pending one in its metadata (read under the pending name, a RESUME found no feed and wrote an empty one over
    /// his cards). A session opened from it writes the name the folder has at its next save.
    static func readMeta(_ dir: URL) -> Meta? {
        guard let data = try? Data(contentsOf: dir.appendingPathComponent("session.json")),
              var meta = try? JSONDecoder().decode(Meta.self, from: data) else { return nil }
        let name = dir.lastPathComponent
        if meta.session_id.hasPrefix(pendingPrefix), !name.hasPrefix(pendingPrefix) { meta.session_id = name }
        return meta
    }

    static var sessionDirs: [URL] {
        (try? FileManager.default.contentsOfDirectory(at: sessionsRoot, includingPropertiesForKeys: nil)) ?? []
    }

    /// The newest session the app was killed in while it recorded (no End kept), if any. Launch reads every session's
    /// `session.json` and opens only that one: a finished session's pending removal is never run here.
    static func unfinished() -> LocalSession? {
        let open: [(URL, Meta)] = sessionDirs.compactMap { (dir: URL) -> (URL, Meta)? in
            guard let meta = readMeta(dir), meta.stopped_at == nil, meta.end_sample == nil else { return nil }
            return (dir, meta)
        }
        guard let newest = open.max(by: { $0.1.started_at < $1.1.started_at }) else { return nil }
        return LocalSession(dir: newest.0, meta: newest.1)
    }

    /// *(w10)* Every session ended (its End kept) that its server has not yet confirmed, oldest first: each finishes
    /// in the background at launch, and none is shown or recorded into again.
    static func ended() -> [LocalSession] {
        sessionDirs.compactMap { (dir: URL) -> (URL, Meta)? in
            guard let meta = readMeta(dir), meta.stopped_at == nil, meta.end_sample != nil else { return nil }
            return (dir, meta)
        }
        // By the moment, not the text: a flight between zones changes the offset the times are written with.
        .sorted { (Clock.parse($0.1.started_at) ?? .distantPast) < (Clock.parse($1.1.started_at) ?? .distantPast) }
        .map { LocalSession(dir: $0.0, meta: $0.1) }
    }

    /// Every stored session, oldest first. Reads metadata only; no audio file is opened.
    static func all() -> [LocalSession] {
        sessionDirs.compactMap(open).sorted { $0.meta.started_at < $1.meta.started_at }
    }

    /// FAMILIAR_RESET: forget every finished session the server holds in full. An unfinished session is never
    /// forgotten: it is resumed at launch whatever the launch environment.
    static func forgetAcked() {
        for dir in sessionDirs {
            // Metadata and the audio file's size only: a session that is not removed is not opened.
            guard let meta = readMeta(dir), meta.stopped_at != nil,
                  meta.samples_acked >= samples(in: dir.appendingPathComponent("audio.pcm")) else { continue }
            try? FileManager.default.removeItem(at: dir)
        }
    }

    /// The server named the session: the folder takes its id. Recording carries on in the same open file. (w13) The
    /// move and the metadata's new name happen on the feed's queue (`renaming`): a feed write for the pending name
    /// never finds the folder moved and its metadata still pending, and so never makes the pending folder again.
    func adopt(_ id: String) throws {
        guard pending, id != meta.session_id else { return }
        try Self.renaming {
            meta.session_id = id
            let target = Self.sessionsRoot.appendingPathComponent(id, isDirectory: true)
            defer { save() }
            try FileManager.default.moveItem(at: dir, to: target)
            dir = target
        }
    }

    /// The input being recorded and, for a file, when its first frame played.
    func setSource(input: String, origin: Date?) {
        meta.input = input
        meta.source_origin = origin.map { Clock.stamp($0) }
        save()
    }

    /// End: nothing more is recorded; `samples` is the session's last sample.
    func markEnd(at samples: UInt64) {
        meta.end_sample = min(samples, meta.samples_written)
        if meta.ended_at == nil { meta.ended_at = Clock.stamp() }
        save()
    }

    /// The company consent was tapped (with its note): kept at once, and pending until the server confirms it.
    func giveConsent(note: String?) {
        meta.consented = true
        meta.consent_pending = true
        meta.consent_note = note
        save()
    }

    /// The server's status says it holds the consent.
    func consentDelivered() {
        guard meta.consent_pending == true else { return }
        meta.consent_pending = nil
        save()
    }

    /// Atin's tap, kept at once with the recording's length as its boundary. *(w15)* An `ai_out` for his LEAVE on an
    /// ask card carries `leave`, kept with it (as the session's reason too) so a relaunch sends and shows it again; a
    /// tap back on, *(review of 49b7993, R8)* or his own pause, clears the reason. *(w16)* A mode tap from a card's
    /// START / END carries its `talk`, kept with it so every link sends it again; `tappedAt` is the tap's time as the
    /// screen took it (now when nil).
    func addIntent(type: String, mode: Mode? = nil, talk: String? = nil, tappedAt: String? = nil,
                   leave: NoAIsLeave? = nil) -> Intent {
        let stamp = tappedAt ?? Clock.stamp()
        var intent = Intent(seq: (intents.map(\.seq).max() ?? 0) + 1, type: type, mode: mode?.rawValue,
                            sample: meta.samples_written, tapped_at: type == "mode" ? modeTime(stamp) : stamp)
        intent.talk = talk
        if let leave {
            intent.reason = NoAIsLeave.reason
            intent.by = leave.by
            intent.heard = leave.heard
            intent.at = leave.asked_at ?? leave.left_at   // when the request was made
            meta.no_ais = leave
        } else if type == "ai_in" || type == "ai_out" {
            meta.no_ais = nil
        }
        meta.intents = intents + [intent]
        if let mode {
            // (w16) START names its talk and remembers the mode it left (when none was started); END goes back to that
            // mode on the screen (its message still says casual); END, casual and NEVER clear both. As `AppModel.setMode`.
            let (was, inForce, from) = (modeNow, startedTalk, startedFrom)
            meta.mode_now = (mode == .casual && talk != nil && !oneEnd ? from ?? .casual : mode).rawValue
            meta.started_from = mode == .talk && talk != nil ? (inForce == nil ? was : from)?.rawValue : nil
            meta.started_talk = mode == .talk ? talk : nil
        }
        save()
        return intent
    }

    /// *(w16, talk signal)* A mode tap's time is its name on the wire (its `at`: the server answers with it as
    /// `status.mode_at` and takes no time twice), so no two of a session's mode taps carry the same one. The time a
    /// tap goes by, given the newest mode tap's before it (`last`): `stamp`, or, when it is not after `last` (two in
    /// one millisecond, or the clock stepped back), a time just after it. With it, that time as a date (nil when
    /// `stamp` does not read as a time: it goes as it is). The screen gives each tap its time by this rule
    /// (`AppModel.setMode`), so the one here never has to move it.
    static func modeTime(_ stamp: String, after last: Date?) -> (text: String, date: Date?) {
        guard let date = Clock.parse(stamp) else { return (stamp, nil) }
        guard let last, date <= last else { return (stamp, date) }
        let text = Clock.stamp(last.addingTimeInterval(0.0015))   // a millisecond on, whichever way the stamp rounds
        return (text, Clock.parse(text) ?? last.addingTimeInterval(0.0015))
    }

    /// *(w16, talk signal)* `stamp` by that rule, after the newest mode tap made or still waiting here: the guard for
    /// a tap that did not come from the screen.
    private func modeTime(_ stamp: String) -> String {
        let waiting = intents.filter { $0.type == "mode" }.compactMap { Clock.parse($0.tapped_at) }.max()
        let (text, date) = Self.modeTime(stamp, after: [lastModeTap, waiting].compactMap { $0 }.max())
        lastModeTap = date ?? lastModeTap
        return text
    }

    /// *(w15 head B, the Merge Captain's verification of bb30816d)* His STAY on a no-AIs card, kept at once with the
    /// recording's length (its `samples`) until the server's `no_ais_stay` event confirms it: a relaunch sends it
    /// again, and a span removed from before it lowers its figure. Nothing about the record or its reason changes.
    func addStay(_ fields: [String: String]) -> Intent {
        var intent = Intent(seq: (intents.map(\.seq).max() ?? 0) + 1, type: Intent.stay, mode: nil,
                            sample: meta.samples_written, tapped_at: Clock.stamp())
        intent.by = fields["by"]
        intent.heard = fields["heard"]
        intent.at = fields["at"]
        meta.intents = intents + [intent]
        save()
        return intent
    }

    /// *(w22)* HIGHLIGHT, kept at once with the recording's length as its place, until a card of the server's names
    /// it: every link sends it again, a relaunch too, with the time of the press.
    func addHighlight(_ id: String, at: String, via: String) -> Intent {
        var intent = Intent(seq: (intents.map(\.seq).max() ?? 0) + 1, type: Intent.press, mode: nil,
                            sample: meta.samples_written, tapped_at: at)
        intent.highlight = id
        intent.via = via
        meta.intents = intents + [intent]
        save()
        return intent
    }

    /// (w15) Why the session is off the record, as the server says (nil: back on, or off by a tap).
    func setNoAIs(_ leave: NoAIsLeave?) {
        guard meta.no_ais != leave else { return }
        meta.no_ais = leave
        save()
    }

    /// A tap made while a relaunch held its audio in memory gets its boundary once that audio is written.
    func place(_ seq: Int, at sample: UInt64) -> Intent? {
        guard let i = meta.intents?.firstIndex(where: { $0.seq == seq }) else { return nil }
        let boundary = min(sample, meta.samples_written)
        meta.intents?[i].sample = boundary
        save()
        return meta.intents?[i]
    }

    /// The server confirmed the tap: it is not sent again.
    func confirm(_ seq: Int) {
        guard let i = meta.intents?.firstIndex(where: { $0.seq == seq }) else { return }
        meta.intents?.remove(at: i)
        if meta.intents?.isEmpty == true { meta.intents = nil }
        save()
    }

    /// *(w13 My Card)* A card left, kept at once with the recording's length as its place.
    func addCardLeft(ref: String, at: String, with person: String?, tz: String) -> CardLeft {
        let card = CardLeft(ref: ref, at: at, with: person, tz: tz, sample: meta.samples_written)
        meta.cards_left = cardsLeft.filter { $0.ref != ref } + [card]
        save()
        return card
    }

    /// *(w13 My Card)* One left while a relaunch held its audio in memory gets its place once that audio is written.
    func placeCardLeft(_ ref: String, at sample: UInt64) -> CardLeft? {
        guard let i = meta.cards_left?.firstIndex(where: { $0.ref == ref }) else { return nil }
        meta.cards_left?[i].sample = min(sample, meta.samples_written)
        save()
        return meta.cards_left?[i]
    }

    /// *(w13 My Card)* The server answered it (kept, or not), or he went off the record (`ref` nil: all of them): it
    /// is not sent again.
    func settleCardsLeft(_ ref: String? = nil) {
        guard let list = meta.cards_left else { return }
        let rest = ref.map { r in list.filter { $0.ref != r } } ?? []
        meta.cards_left = rest.isEmpty ? nil : rest
        save()
    }

    /// The session's mode as the server reports it, while no tap of Atin's waits.
    /// *(w16, talk signal)* `talk`: the report's `talk` when it has the key (nil inside: JSON null), else nil (an older
    /// server: the kept talk stays); casual clears it.
    func modeReported(_ mode: Mode, talk: String?? = nil) {
        guard pendingMode == nil else { return }
        let started: String? = mode == .casual ? nil : (talk ?? meta.started_talk)
        guard meta.mode_now != mode.rawValue || meta.started_talk != started else { return }
        meta.mode_now = mode.rawValue
        meta.started_talk = started
        if started == nil { meta.started_from = nil }
        save()
    }

    private func clampIntents() {
        guard let list = meta.intents else { return }
        let written = meta.samples_written
        meta.intents = list.map { var i = $0; i.sample = min(i.sample, written); return i }
        meta.cards_left = meta.cards_left?.map { var c = $0; c.sample = min(c.sample, written); return c }
    }

    /// Appends samples recorded at `at` (the chunk's wall time) and flushes them to disk before anything is sent.
    func append(_ pcm: Data, at: Date = Date()) throws {
        let file = try audioFile()
        try file.seekToEnd()
        try file.write(contentsOf: pcm)
        try file.synchronize()
        let first = meta.samples_written
        meta.samples_written += UInt64(pcm.count / 2)
        if keepTime(of: first, at: at.timeIntervalSince1970) { save() } else { saveSoon() }
    }

    /// (d3) A span the server struck at his word, made silence in this phone's own recording, in place: the file keeps
    /// its length, so every sample index (sent, acknowledged, his taps) still holds, and what is not sent yet goes
    /// out as silence. Returns the samples silenced.
    @discardableResult
    func silence(from first: UInt64, to last: UInt64) throws -> UInt64 {
        let end = min(last, meta.samples_written)
        guard end > first else { return 0 }
        let file = try audioFile()
        try file.seek(toOffset: first * 2)
        var left = Int(end - first) * 2
        let zeros = Data(count: min(left, 1 << 20))
        while left > 0 {
            let n = min(left, zeros.count)
            try file.write(contentsOf: zeros.prefix(n))
            left -= n
        }
        try file.synchronize()
        try file.seekToEnd()
        return end - first
    }

    /// Notes the chunk starting at `sample` as recorded at `at`; true when that started a new run.
    private func keepTime(of sample: UInt64, at: Double) -> Bool {
        if let last = meta.clock?.last,
           abs(last.at + Double(sample - last.sample) / AudioCapture.sampleRate - at) <= ClockRun.tolerance {
            return false
        }
        var clock = meta.clock ?? []
        if clock.last?.sample == sample { clock.removeLast() }
        meta.clock = clock + [ClockRun(sample: sample, at: at)]
        return true
    }

    /// The runs of the clock, each with the sample where it ends. A session without a clock (written before it was
    /// kept) runs from its start time.
    private var runs: [(run: ClockRun, end: UInt64)] { Self.runs(meta, samples: meta.samples_written) }

    /// *(w16)* When the sample at `sample` was recorded, by the clock's run it falls in (past the file's end, the
    /// last run's time carried on).
    func recordedAt(_ sample: UInt64) -> Date {
        let list = runs
        let run = (list.last { $0.run.sample <= sample } ?? list[0]).run
        return Date(timeIntervalSince1970: run.at + (Double(sample) - Double(run.sample)) / AudioCapture.sampleRate)
    }

    private static func runs(_ meta: Meta, samples: UInt64) -> [(run: ClockRun, end: UInt64)] {
        var list = meta.clock ?? []
        if list.first.map({ $0.sample > 0 }) ?? true {
            let origin = Clock.parse(meta.started_at)?.timeIntervalSince1970 ?? 0
            let at = list.first.map { $0.at - Double($0.sample) / AudioCapture.sampleRate } ?? origin
            list.insert(ClockRun(sample: 0, at: at), at: 0)
        }
        return list.enumerated().map { i, run in
            (run, i + 1 < list.count ? list[i + 1].sample : max(samples, run.sample))
        }
    }

    // MARK: the day's recording time (w7)

    /// Seconds of this recording whose wall time falls in `day`. The file holds only what was said on the record (off
    /// the record takes nothing, and a span said off the record elsewhere leaves it), so this is time on the record.
    func recorded(in day: DateInterval) -> TimeInterval {
        Self.recorded(meta, samples: meta.samples_written, in: day)
    }

    /// *(w16, F65)* Seconds of this recording on the record, whatever day they fall in: the top line's time.
    var recordedInAll: TimeInterval {
        Self.recorded(meta, samples: meta.samples_written, in: DateInterval(start: .distantPast, end: .distantFuture))
    }

    /// Seconds recorded in `day` by every stored session but `except` (a folder name), from their metadata and their
    /// files' sizes alone: nothing is opened, repaired or finished. A recording last written before the day began
    /// holds none of it, and its metadata is not read.
    static func recorded(in day: DateInterval, except: String? = nil) -> TimeInterval {
        sessionDirs.reduce(0) { (total: TimeInterval, dir: URL) -> TimeInterval in
            guard dir.lastPathComponent != except else { return total }
            let audio = dir.appendingPathComponent("audio.pcm")
            let attributes = try? FileManager.default.attributesOfItem(atPath: audio.path)
            guard let written = attributes?[.modificationDate] as? Date, written >= day.start,
                  let meta = readMeta(dir) else { return total }
            var samples = samples(in: audio)
            // A removal killed between its rename and its metadata: the file is already cut, the clock and the spans
            // are still the old file's, so it is counted as the old file.
            if let cut = meta.removing, cut.staged == true,
               !FileManager.default.fileExists(atPath: dir.appendingPathComponent("audio.pcm.next").path) {
                samples += cut.spans.reduce(0) { $0 + ($1.to - $1.from) }
            }
            return total + recorded(meta, samples: samples, in: day)
        }
    }

    /// The samples of each clock run that fall inside `day`, less any span a pending removal is taking out.
    private static func recorded(_ meta: Meta, samples: UInt64, in day: DateInterval) -> TimeInterval {
        let rate = AudioCapture.sampleRate
        let leaving = meta.removing?.spans ?? []
        var count: UInt64 = 0
        for (run, end) in runs(meta, samples: samples) where run.sample < end {
            let from = Double(run.sample) + ((day.start.timeIntervalSince1970 - run.at) * rate).rounded(.up)
            let to = Double(run.sample) + ((day.end.timeIntervalSince1970 - run.at) * rate).rounded(.up)
            let lo = UInt64(max(Double(run.sample), min(Double(end), from)))
            let hi = UInt64(max(Double(lo), min(Double(end), to)))
            guard hi > lo else { continue }
            count += hi - lo
            for span in leaving where span.to > lo && span.from < hi {
                count -= min(span.to, hi) - max(span.from, lo)
            }
        }
        return Double(count) / rate
    }

    /// The samples recorded inside the off-the-record spans (each widened by `spanMargin` at both ends), in order and
    /// apart: never audio the server already holds, and never what Atin's own Back On, tapped after a span began and
    /// not yet confirmed, put back on the record (it goes to the server after the pause, in order). `held` is what the
    /// server says it stores, when known: never cut either, acked or not.
    func samples(during spans: [WallSpan], held: UInt64 = 0) -> [Removal.Span] {
        let rate = AudioCapture.sampleRate
        var found: [Removal.Span] = []
        for span in spans {
            let from = span.from.timeIntervalSince1970 - Self.spanMargin
            let to = span.to.map { $0.timeIntervalSince1970 + Self.spanMargin } ?? .infinity
            var inside: [Removal.Span] = []
            for (run, end) in runs where run.sample < end {
                let lo = max(Double(run.sample), (Double(run.sample) + (from - run.at) * rate).rounded(.up))
                let hi = min(Double(end), (Double(run.sample) + (to - run.at) * rate).rounded(.down) + 1)
                if lo < hi { inside.append(Removal.Span(from: UInt64(lo), to: UInt64(hi))) }
            }
            // His Back On, tapped after this pause began: from its boundary to his next Off, the audio is his.
            for (i, tap) in intents.enumerated() where tap.type == "ai_in" {
                guard let tapped = Clock.parse(tap.tapped_at), tapped.timeIntervalSince1970 >= span.from.timeIntervalSince1970
                else { continue }
                let until = intents[(i + 1)...].first(where: { $0.type == "ai_out" })?.sample ?? .max
                inside = inside.flatMap { Self.subtract(tap.sample..<until, from: $0) }
            }
            found += inside
        }
        let floor = max(meta.samples_acked, held)
        let clamped = found.compactMap { span -> Removal.Span? in
            let from = max(span.from, floor)
            return from < span.to ? Removal.Span(from: from, to: span.to) : nil
        }
        return Self.merged(clamped)
    }

    private static func subtract(_ keep: Range<UInt64>, from span: Removal.Span) -> [Removal.Span] {
        var parts: [Removal.Span] = []
        if span.from < keep.lowerBound { parts.append(Removal.Span(from: span.from, to: min(span.to, keep.lowerBound))) }
        if span.to > keep.upperBound { parts.append(Removal.Span(from: max(span.from, keep.upperBound), to: span.to)) }
        return parts
    }

    private static func merged(_ spans: [Removal.Span]) -> [Removal.Span] {
        var out: [Removal.Span] = []
        for span in spans.sorted(by: { $0.from < $1.from }) {
            if let last = out.last, span.from <= last.to {
                out[out.count - 1].to = max(last.to, span.to)
            } else {
                out.append(span)
            }
        }
        return out
    }

    /// Whether a sample recorded at `at` falls inside one of the spans (widened as above).
    static func inside(_ at: Date, _ spans: [WallSpan]) -> Bool {
        spans.contains { span in
            at.timeIntervalSince(span.from) >= -spanMargin && (span.to.map { at.timeIntervalSince($0) <= spanMargin } ?? true)
        }
    }

    /// The first sample of a removal still pending: nothing at or past it goes out until the removal is done.
    var pendingRemovalFrom: UInt64? { meta.removing?.spans.first?.from }

    enum Outcome {
        /// Nothing to remove.
        case none
        /// Removed; every sample index moved as the removal says.
        case removed(Removal)
        /// Kept on disk and not yet done (a failed write): `retryRemoval` finishes it.
        case pending
    }

    /// Off-the-record spans of the recording leave the file at once, and what follows each moves up, Atin's taps and
    /// End with it. Never audio the server already holds.
    ///
    /// The removal is saved first, then the file is written aside and renamed over the old one, so it is always
    /// whole: the old recording or the new. A write that fails leaves the old file and the removal pending, on disk;
    /// `retryRemoval` (or the next open) finishes it, and nothing past it may be sent or uploaded meanwhile.
    func remove(_ spans: [Removal.Span]) -> Outcome {
        let floor = meta.samples_acked
        let written = meta.samples_written
        var list = spans.compactMap { span -> Removal.Span? in
            let from = max(span.from, floor), to = min(span.to, written)
            return from < to ? Removal.Span(from: from, to: to) : nil
        }
        if let pending = meta.removing { list += pending.spans }
        list = Self.merged(list)
        guard !list.isEmpty, list != meta.removing?.spans else { return meta.removing == nil ? .none : retry() }
        meta.removing = Removal(spans: list, staged: nil)
        do {
            try saveNow()
        } catch {
            // Not even the note of it could be kept: it stays in memory, and the retry saves it.
        }
        return retry()
    }

    /// Tries a pending removal again.
    func retryRemoval() -> Outcome {
        meta.removing == nil ? .none : retry()
    }

    private func retry() -> Outcome {
        guard let removal = meta.removing else { return .none }
        return finishRemoval() ? .removed(removal) : .pending
    }

    /// Brings the file and the metadata to the far side of `meta.removing`: the file is rewritten (or a staged rewrite
    /// renamed into place), then every sample index moves. On failure the removal stays pending, the old file whole.
    @discardableResult
    private func finishRemoval() -> Bool {
        guard let cut = meta.removing else { return false }
        let audio = dir.appendingPathComponent("audio.pcm")
        let next = dir.appendingPathComponent("audio.pcm.next")
        if cut.staged == true {
            // Written in full before a kill: renamed now, unless the rename happened before it.
            if FileManager.default.fileExists(atPath: next.path), rename(next.path, audio.path) != 0 { return false }
        } else {
            do {
                try rewrite(audio, without: cut)
            } catch {
                save()
                return false
            }
        }
        meta.removing = nil
        meta.samples_written = Self.samples(in: audio)
        meta.samples_acked = min(cut.moved(meta.samples_acked), meta.samples_written)
        meta.end_sample = meta.end_sample.map(cut.moved)
        meta.intents = meta.intents?.map { var i = $0; i.sample = cut.moved(i.sample); return i }
        // (w13 My Card) A card left inside a pause learned only now was left off the record: it goes (MC4).
        meta.cards_left = meta.cards_left?.compactMap { card -> CardLeft? in
            if cut.spans.contains(where: { $0.from <= card.sample && card.sample < $0.to }) { return nil }
            var card = card
            card.sample = cut.moved(card.sample)
            return card
        }
        if meta.cards_left?.isEmpty == true { meta.cards_left = nil }
        meta.clock = Self.moved(runs.map(\.run), by: cut)
        save()
        return true
    }

    /// The clock after a removal: runs inside a span leave, and the audio after each span carries on from the time
    /// of its own first sample.
    private static func moved(_ runs: [ClockRun], by cut: Removal) -> [ClockRun] {
        func time(_ sample: UInt64) -> Double {
            let run = runs.last(where: { $0.sample <= sample }) ?? runs[0]
            return run.at + (Double(sample) - Double(run.sample)) / AudioCapture.sampleRate
        }
        var out = runs.filter { run in !cut.spans.contains { run.sample >= $0.from && run.sample < $0.to } }
        for span in cut.spans where !out.contains(where: { $0.sample == span.to }) {
            out.append(ClockRun(sample: span.to, at: time(span.to)))
        }
        let moved = out.sorted { $0.sample < $1.sample }.map { ClockRun(sample: cut.moved($0.sample), at: $0.at) }
        // A run left with no samples (its successor moved onto it) is dropped.
        return moved.enumerated().filter { i, run in i + 1 == moved.count || moved[i + 1].sample != run.sample }.map(\.element)
    }

    private func rewrite(_ audio: URL, without cut: Removal) throws {
        try? handle?.close()
        handle = nil
        let next = dir.appendingPathComponent("audio.pcm.next")
        try? FileManager.default.removeItem(at: next)
        guard FileManager.default.createFile(atPath: next.path, contents: nil) else {
            throw CocoaError(.fileWriteUnknown, userInfo: [NSFilePathErrorKey: next.path])
        }
        let size = Self.samples(in: audio)
        let source = try FileHandle(forReadingFrom: audio)
        defer { try? source.close() }
        let target = try FileHandle(forWritingTo: next)
        do {
            var at: UInt64 = 0
            for span in cut.spans where span.from < size {
                try Self.copy(source, bytes: at * 2..<span.from * 2, into: target)
                at = min(span.to, size)
            }
            try Self.copy(source, bytes: at * 2..<size * 2, into: target)
            try target.synchronize()
            try target.close()
            // Staged on disk before the rename: an open after a kill knows the file beside it is whole.
            meta.removing?.staged = true
            try saveNow()
        } catch {
            try? target.close()
            try? FileManager.default.removeItem(at: next)
            meta.removing?.staged = nil
            throw error
        }
        guard rename(next.path, audio.path) == 0 else {
            let code = errno
            try? FileManager.default.removeItem(at: next)
            meta.removing?.staged = nil
            try? saveNow()
            throw POSIXError(POSIXErrorCode(rawValue: code) ?? .EIO)
        }
    }

    private static func copy(_ source: FileHandle, bytes range: Range<UInt64>, into target: FileHandle) throws {
        try source.seek(toOffset: range.lowerBound)
        var left = range.upperBound - range.lowerBound
        while left > 0 {
            guard let chunk = try source.read(upToCount: Int(min(left, 1 << 20))), !chunk.isEmpty else {
                throw CocoaError(.fileReadCorruptFile)
            }
            try target.write(contentsOf: chunk)
            left -= UInt64(chunk.count)
        }
    }

    static func samples(in audio: URL) -> UInt64 {
        (((try? FileManager.default.attributesOfItem(atPath: audio.path))?[.size] as? NSNumber)?.uint64Value ?? 0) / 2
    }

    /// Up to `count` samples from sample index `from`.
    func read(from: UInt64, count: Int) throws -> Data {
        let file = try audioFile()
        try file.seek(toOffset: from * 2)
        return try file.read(upToCount: count * 2) ?? Data()
    }

    func acked(_ samples: UInt64) {
        let n = min(samples, meta.samples_written)
        guard n > meta.samples_acked else { return }
        meta.samples_acked = n
        saveSoon()
    }

    /// The consent and off-the-record gates are saved at once: a relaunch must find them as they were.
    func setGates(consented: Bool, offRecord: Bool) {
        guard meta.consented != consented || meta.off_record != offRecord else { return }
        meta.consented = consented
        meta.off_record = offRecord
        save()
    }

    func markStopped() {
        meta.stopped_at = Clock.stamp()
        save()
    }

    func save() {
        try? saveNow()
    }

    private func saveNow() throws {
        savedAt = Date()
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        try encoder.encode(meta).write(to: dir.appendingPathComponent("session.json"), options: .atomic)
    }

    private func saveSoon() {
        if Date().timeIntervalSince(savedAt) >= 1 { save() }
    }

    private func audioFile() throws -> FileHandle {
        if let handle { return handle }
        let audio = dir.appendingPathComponent("audio.pcm")
        if !FileManager.default.fileExists(atPath: audio.path) {
            FileManager.default.createFile(atPath: audio.path, contents: nil)
        }
        let opened = try FileHandle(forUpdating: audio)
        handle = opened
        return opened
    }
}

/// The transcript the phone has shown, kept beside the recording so a relaunch shows the same lines.
extension LocalSession {
    private struct StoredLine: Codable {
        var id: String
        var text: String
        var audio_start: Double
        var audio_end: Double
        var emitted_at: String
        var speaker: String?
        var speaker_name: String?
    }

    private static func stored(_ line: TranscriptLine) -> StoredLine {
        StoredLine(id: line.id, text: line.text, audio_start: line.audioStart, audio_end: line.audioEnd,
                   emitted_at: Clock.stamp(line.emittedAt), speaker: line.speaker, speaker_name: line.speakerName)
    }

    private static func linesFile(_ id: String) -> URL {
        sessionsRoot.appendingPathComponent(id, isDirectory: true).appendingPathComponent("transcript.jsonl")
    }

    static func keep(_ line: TranscriptLine, in id: String) {
        guard var data = try? JSONEncoder().encode(stored(line)) else { return }
        data.append(0x0A)
        let url = linesFile(id)
        guard let handle = try? FileHandle(forWritingTo: url) else {
            try? data.write(to: url)
            return
        }
        defer { try? handle.close() }
        _ = try? handle.seekToEnd()
        try? handle.write(contentsOf: data)
    }

    /// (w13) The whole transcript again, after a `speakers` event changed lines already kept: written beside the
    /// file and moved over it, so a relaunch finds the old lines or the new, never half.
    static func rewrite(_ lines: [TranscriptLine], in id: String) {
        var data = Data()
        for line in lines {
            guard let row = try? JSONEncoder().encode(stored(line)) else { return }
            data.append(row)
            data.append(0x0A)
        }
        try? data.write(to: linesFile(id), options: .atomic)
    }

    static func lines(of id: String) -> [TranscriptLine] {
        guard let text = try? String(contentsOf: linesFile(id), encoding: .utf8) else { return [] }
        return text.split(separator: "\n").compactMap { row in
            guard let stored = try? JSONDecoder().decode(StoredLine.self, from: Data(row.utf8)) else { return nil }
            return TranscriptLine(id: stored.id, text: stored.text, audioStart: stored.audio_start,
                                  audioEnd: stored.audio_end, emittedAt: Clock.parse(stored.emitted_at) ?? Date(),
                                  speaker: stored.speaker, speakerName: stored.speaker_name)
        }
    }
}
