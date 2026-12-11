import Foundation
import Observation
import os

/// (w16) The Schedule's fetches and the copy on disk, for a check's failed run (`app.log`).
let scheduleLog = Logger(subsystem: "com.gregorovich.familiar", category: "schedule")

// MARK: the model: what `GET /schedule` returns (PROTOCOL.md, "The programme")

/// (w16) The conference's programme as the phone keeps it (Atin, Dec 3: "an excellent quality data structure local to
/// the phone that has the full schedule and speakers"). Decoding is lenient: an unknown key is ignored, a null or a
/// value of the wrong type where the contract allows none reads as empty, and a session or speaker that cannot be read
/// costs itself only, never the programme.
struct Programme: Codable, Equatable, Sendable {
    /// 16 hex characters naming the content; the server's `ETag` is `"<version>"`.
    var version: String
    var event: String
    /// The conference's clock (`America/Los_Angeles`): a session's `date` is its day there.
    var zone: String
    /// When the schedule was read from the conference's site, as the file writes it (`2026-12-02 22:55 PST`).
    var read: String
    var source: String
    var days: [ProgrammeDay]
    /// Every speaker the people file knows, by name.
    var speakers: [ProgrammeSpeaker]

    static let conferenceZone = "America/Los_Angeles"

    enum CodingKeys: String, CodingKey { case version, event, zone, read, source, days, speakers }

    init(version: String, event: String = "", zone: String = Self.conferenceZone, read: String = "",
         source: String = "", days: [ProgrammeDay], speakers: [ProgrammeSpeaker] = []) {
        self.version = version
        self.event = event
        self.zone = zone
        self.read = read
        self.source = source
        self.days = days
        self.speakers = speakers
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        version = c.text(.version)
        event = c.text(.event)
        let zone = c.text(.zone)
        self.zone = zone.isEmpty ? Self.conferenceZone : zone
        read = c.text(.read)
        source = c.text(.source)
        days = c.list(.days)
        speakers = c.list(.speakers)
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(version, forKey: .version)
        try c.encode(event, forKey: .event)
        try c.encode(zone, forKey: .zone)
        try c.encode(read, forKey: .read)
        try c.encode(source, forKey: .source)
        try c.encode(days, forKey: .days)
        try c.encode(speakers, forKey: .speakers)
    }

    /// Every session the phone holds, in order of day.
    var sessions: [ProgrammeSession] { days.flatMap(\.sessions) }

    var isEmpty: Bool { days.allSatisfy { $0.sessions.isEmpty } }

    /// The conference's clock.
    var timeZone: TimeZone { TimeZone(identifier: zone) ?? TimeZone(identifier: Self.conferenceZone) ?? .current }

    /// The speaker of this slug, when the people file has them.
    func speaker(_ slug: String) -> ProgrammeSpeaker? { speakers.first { $0.slug == slug } }

    /// The programme as the server sent it, read; nil when it is not JSON or holds no programme at all.
    static func decode(_ data: Data) -> Programme? {
        let main = Thread.isMainThread
        decodeCount.withLock { count in
            count.all += 1
            if main { count.onMain += 1 }
        }
        guard let programme = try? JSONDecoder().decode(Programme.self, from: data), !programme.isEmpty else { return nil }
        return programme
    }

    /// (Probes) The programmes decoded in this process, and how many of them on the main thread: none should be (the
    /// real programme is about 200 KB, frames of work; the launch's read and a fetched body are decoded off it).
    struct Decodes: Equatable, Sendable {
        var all = 0
        var onMain = 0
    }

    static var decodes: Decodes { decodeCount.withLock { $0 } }
    private static let decodeCount = OSAllocatedUnfairLock(initialState: Decodes())
}

/// (w16) One day: `2026-12-04`, `Friday December 4`, its sessions in order of start.
struct ProgrammeDay: Codable, Equatable, Sendable, Identifiable {
    var date: String
    var name: String
    var sessions: [ProgrammeSession]

    var id: String { date }

    enum CodingKeys: String, CodingKey { case date, name, sessions }

    init(date: String, name: String, sessions: [ProgrammeSession]) {
        self.date = date
        self.name = name
        self.sessions = sessions
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        sessions = c.list(.sessions)
        let date = c.text(.date)
        // A day with no date of its own is its first session's.
        self.date = date.isEmpty ? sessions.first?.date ?? "" : date
        guard !self.date.isEmpty else { throw DecodingError.dataCorruptedError(forKey: .date, in: c, debugDescription: "no date") }
        name = c.text(.name)
    }
}

/// (w16) One row of the programme (`tba` rows included; `parallel` umbrellas never come). `starts_at` and `ends_at` are
/// ISO 8601 with the conference's offset; `ends_at` may be null (the session then runs 30 minutes).
struct ProgrammeSession: Codable, Equatable, Sendable, Identifiable {
    var id: String
    var date: String
    var start: String
    var end: String?
    var startsAt: Date
    var endsAt: Date?
    var stage: String
    var kind: String
    var title: String
    /// Who (`Caspian Feyre`, `corwin and Oriane Valcourt`), else the title.
    var label: String
    /// The title when it says more than who, else empty.
    var topic: String
    var speakers: [ProgrammeName]
    var description: String
    var url: String?
    var tags: [String]
    var going: Int?
    /// The two instants as the server wrote them, written back as they came.
    private var startsAtText: String
    private var endsAtText: String?

    enum CodingKeys: String, CodingKey {
        case id, date, start, end, stage, kind, title, label, topic, speakers, description, url, tags, going
        case startsAt = "starts_at", endsAt = "ends_at"
    }

    /// A session with no end runs this long (PROTOCOL.md, the model).
    static let defaultLength: TimeInterval = 30 * 60

    init(id: String, startsAt: Date, endsAt: Date?, stage: String, kind: String = "talk", title: String,
         label: String? = nil, topic: String = "", speakers: [ProgrammeName] = [], zone: TimeZone) {
        self.id = id
        self.startsAt = startsAt
        self.endsAt = endsAt
        self.stage = stage
        self.kind = kind
        self.title = title
        self.label = label ?? title
        self.topic = topic
        self.speakers = speakers
        description = ""
        url = nil
        tags = []
        going = nil
        date = Self.format(startsAt, "yyyy-MM-dd", zone)
        start = Self.format(startsAt, "HH:mm", zone)
        end = endsAt.map { Self.format($0, "HH:mm", zone) }
        startsAtText = Self.iso(startsAt, zone)
        endsAtText = endsAt.map { Self.iso($0, zone) }
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        // Read into locals first: a closure (`??`'s right side too) may not capture a property before all are set.
        let day = c.text(.date)
        let from = c.text(.start)
        let to = c.optionalText(.end)
        let written = c.text(.startsAt)
        let writtenEnd = c.optionalText(.endsAt)
        // The instant as written, else the day and the 24-hour start on the conference's clock: a session with neither
        // is the one thing that cannot be shown, and costs only itself.
        let wallStart = Self.wall(day, from)
        guard let begins = Clock.parse(written) ?? wallStart else {
            throw DecodingError.dataCorruptedError(forKey: .startsAt, in: c, debugDescription: "no start")
        }
        let wallEnd = to.flatMap { Self.wall(day, $0) }
        start = from
        end = to
        startsAtText = written
        endsAtText = writtenEnd
        startsAt = begins
        endsAt = writtenEnd.flatMap(Clock.parse) ?? wallEnd
        date = day.isEmpty ? Self.format(begins, "yyyy-MM-dd", TimeZone(identifier: Programme.conferenceZone)!) : day
        let stage = c.text(.stage)
        self.stage = stage
        let kind = c.text(.kind)
        self.kind = kind.isEmpty ? "talk" : kind
        let title = c.text(.title)
        self.title = title
        let label = c.text(.label)
        self.label = label.isEmpty ? title : label
        topic = c.text(.topic)
        speakers = c.list(.speakers)
        description = c.text(.description)
        url = c.optionalText(.url)
        tags = c.list(.tags)
        going = try? c.decodeIfPresent(Int.self, forKey: .going)
        // The id as written, a number as its digits; else the model's own form, `<date>T<start>/<stage>`.
        if let text = try? c.decodeIfPresent(String.self, forKey: .id), !text.isEmpty {
            id = text
        } else if let number = try? c.decodeIfPresent(Int.self, forKey: .id) {
            id = String(number)
        } else {
            id = "\(date)T\(start)/\(stage)"
        }
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(id, forKey: .id)
        try c.encode(date, forKey: .date)
        try c.encode(start, forKey: .start)
        try c.encode(end, forKey: .end)
        try c.encode(startsAtText, forKey: .startsAt)
        try c.encode(endsAtText, forKey: .endsAt)
        try c.encode(stage, forKey: .stage)
        try c.encode(kind, forKey: .kind)
        try c.encode(title, forKey: .title)
        try c.encode(label, forKey: .label)
        try c.encode(topic, forKey: .topic)
        try c.encode(speakers, forKey: .speakers)
        try c.encode(description, forKey: .description)
        try c.encode(url, forKey: .url)
        try c.encode(tags, forKey: .tags)
        try c.encode(going, forKey: .going)
    }

    /// When it is over: its end, or 30 minutes after its start when it has none (or an end before its start).
    var until: Date {
        guard let endsAt, endsAt > startsAt else { return startsAt.addingTimeInterval(Self.defaultLength) }
        return endsAt
    }

    /// As the card's countdown reads it (`TalkTime.countdown`), with the 30 minutes of a session that has no end.
    var talk: Talk { Talk(startsAt: startsAt, endsAt: until, stage: stage, title: title) }

    func isOn(at now: Date) -> Bool { startsAt <= now && now < until }
    func isOver(at now: Date) -> Bool { until <= now }

    /// A row's second line: the topic when there is one, else the title.
    var headline: String { topic.isEmpty ? title : topic }

    /// A row's third line: every speaker, unless the title is only the one speaker's name (most of the real rows: the
    /// name is not written twice, W12 Settings' spec).
    var named: [ProgrammeName] {
        if speakers.count == 1, topic.isEmpty, Self.words(title).isSubset(of: Self.words(speakers[0].name)),
           !Self.words(title).isEmpty {
            return []
        }
        return speakers
    }

    /// The stage as a row says it: `STAGE 2`, `MAIN HALL`, `ALL STAGES` for three stages or more.
    var stageWords: String {
        let parts = stage.components(separatedBy: CharacterSet(charactersIn: ",&+/;"))
            .flatMap { $0.components(separatedBy: " and ") }
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }
        return parts.count >= 3 ? "ALL STAGES" : stage.uppercased()
    }

    private static func words(_ text: String) -> Set<String> {
        Set(text.lowercased().split { !$0.isLetter && !$0.isNumber }.map(String.init))
    }

    private static func wall(_ date: String, _ hhmm: String) -> Date? {
        guard !date.isEmpty, !hhmm.isEmpty else { return nil }
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.calendar = Calendar(identifier: .gregorian)
        f.timeZone = TimeZone(identifier: Programme.conferenceZone)
        f.dateFormat = "yyyy-MM-dd H:mm"
        return f.date(from: "\(date) \(hhmm)")
    }

    private static func format(_ date: Date, _ pattern: String, _ zone: TimeZone) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.calendar = Calendar(identifier: .gregorian)
        f.timeZone = zone
        f.dateFormat = pattern
        return f.string(from: date)
    }

    private static func iso(_ date: Date, _ zone: TimeZone) -> String {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        f.timeZone = zone
        return f.string(from: date)
    }
}

/// (w16) A name on a session: `slug` is their entry in the people file, nil for someone it does not have (their name
/// is plain text, with no page).
struct ProgrammeName: Codable, Equatable, Sendable {
    var name: String
    var slug: String?

    enum CodingKeys: String, CodingKey { case name, slug }

    init(name: String, slug: String?) {
        self.name = name
        self.slug = slug
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let slug = c.optionalText(.slug)
        let name = c.text(.name)
        guard !name.isEmpty || slug != nil else {
            throw DecodingError.dataCorruptedError(forKey: .name, in: c, debugDescription: "no name")
        }
        self.slug = slug
        self.name = name.isEmpty ? slug ?? "" : name
    }
}

/// (w16) A speaker the people file knows: one line on who they are, their sessions, and `person` and `photo_url`
/// exactly as a `person` card carries them, so their page opens from the programme alone, with no network.
struct ProgrammeSpeaker: Codable, Equatable, Sendable {
    var slug: String
    var name: String
    var line: String
    var soundsLike: [String]
    var status: String?
    var url: String?
    var photo: Bool
    var sessions: [String]
    var person: JSONValue?
    var photoURL: String?

    enum CodingKeys: String, CodingKey {
        case slug, name, line, status, url, photo, sessions, person
        case soundsLike = "sounds_like", photoURL = "photo_url"
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        slug = c.text(.slug)
        guard !slug.isEmpty else { throw DecodingError.dataCorruptedError(forKey: .slug, in: c, debugDescription: "no slug") }
        let name = c.text(.name)
        self.name = name.isEmpty ? slug : name
        line = c.text(.line)
        soundsLike = c.list(.soundsLike)
        status = c.optionalText(.status)
        url = c.optionalText(.url)
        photo = (try? c.decodeIfPresent(Bool.self, forKey: .photo)) ?? false
        sessions = c.list(.sessions)
        person = (try? c.decodeIfPresent(JSONValue.self, forKey: .person)).flatMap { $0 == .null ? nil : $0 }
        photoURL = c.optionalText(.photoURL)
    }

    /// Their person as the app reads a `person` card's (`AppModel.person`), or, when the server sent none, their name
    /// and line alone.
    var card: Person {
        if let person = person.flatMap({ AppModel.person($0.any) }) { return person }
        return Person(slug: slug, name: name, oneLine: line, lookFor: "", openers: [], photo: nil, status: status)
    }
}

/// (w16) Any JSON value, kept as it came (a speaker's `person`, read the way a card's is).
enum JSONValue: Codable, Equatable, Sendable {
    case null
    case bool(Bool)
    case number(Double)
    case string(String)
    case array([JSONValue])
    case object([String: JSONValue])

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() {
            self = .null
        } else if let value = try? c.decode(Bool.self) {
            self = .bool(value)
        } else if let value = try? c.decode(Double.self) {
            self = .number(value)
        } else if let value = try? c.decode(String.self) {
            self = .string(value)
        } else if let value = try? c.decode([JSONValue].self) {
            self = .array(value)
        } else {
            self = .object(try c.decode([String: JSONValue].self))
        }
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .null: try c.encodeNil()
        case .bool(let value): try c.encode(value)
        case .number(let value): try c.encode(value)
        case .string(let value): try c.encode(value)
        case .array(let value): try c.encode(value)
        case .object(let value): try c.encode(value)
        }
    }

    /// As `JSONSerialization` gives it: dictionaries, arrays, strings, numbers, `NSNull`.
    var any: Any {
        switch self {
        case .null: return NSNull()
        case .bool(let value): return value
        case .number(let value): return value
        case .string(let value): return value
        case .array(let value): return value.map(\.any)
        case .object(let value): return value.mapValues(\.any)
        }
    }
}

/// Decodes as nil instead of failing: one bad element of a list costs only itself.
private struct Maybe<T: Decodable>: Decodable {
    let value: T?
    init(from decoder: Decoder) throws { value = try? T(from: decoder) }
}

extension KeyedDecodingContainer {
    /// A string, empty when missing, null or of another type.
    fileprivate func text(_ key: Key) -> String {
        (try? decodeIfPresent(String.self, forKey: key)) ?? ""
    }

    /// A string, nil when missing, null, empty or of another type.
    fileprivate func optionalText(_ key: Key) -> String? {
        guard let text = try? decodeIfPresent(String.self, forKey: key), !text.isEmpty else { return nil }
        return text
    }

    /// The elements that read, in order; empty when the key is missing, null or not a list.
    fileprivate func list<T: Decodable>(_ key: Key) -> [T] {
        ((try? decodeIfPresent([Maybe<T>].self, forKey: key)) ?? []).compactMap(\.value)
    }
}

// MARK: the store: the last good programme, on disk

/// (w16) The programme the phone keeps: the last good one, in `Application Support/Familiar/schedule.json` beside the
/// sessions (the server's body as it came, written atomically), read at launch with no network and off the main thread
/// (the real programme is about 200 KB: decoded on it, the launch would lose frames); a fetch asked for before that
/// read lands waits for it, so it names the version held. A fetched body is decoded off the main thread too. A fetch asks
/// `GET /schedule` with `If-None-Match: "<version>"` and takes only a 200 that reads as a programme: a 304, a 404 (no
/// programme, or the server's switch off), a timeout, an error or bad JSON keep what is held. `AppModel` fetches at
/// launch, on each link that comes up, when the app returns to the front, and when a `status`'s `schedule` differs
/// from the version held.
@MainActor @Observable
final class ScheduleStore {
    /// Where the copy is kept; probes point it at a folder of their own.
    nonisolated(unsafe) static var file: URL?
    static var defaultFile: URL { file ?? LocalSession.root.appendingPathComponent("schedule.json") }
    /// How long a fetch waits for the server (probes shorten it).
    nonisolated(unsafe) static var timeout: TimeInterval = 10
    /// Whether fetches go at all. Off under the probes unless one turns it on (ScheduleProbes): their WebSocket
    /// servers answer no HTTP, and a stray connection to one would count as a link.
    nonisolated(unsafe) static var fetching = !LaunchConfig.underTest
    /// The least time between two fetches a `status` starts. `status` comes every second and names its version each
    /// time: on a weak link a fetch that fails or is slow must not start again with the next one (the review of
    /// 0fa611f: a download restarted every second beside the audio). Doubled after each failure, to 5 minutes.
    nonisolated(unsafe) static var statusGap: TimeInterval = 20
    /// The least time between two fetches a link coming up starts (Merge's verifier, note 15): a flapping link must not
    /// drive back-to-back fetches. The front, the Schedule opening and a `status` are not held by it.
    nonisolated(unsafe) static var linkFloor: TimeInterval = 5

    let path: URL
    private(set) var programme: Programme?
    /// When this phone wrote its copy: the copy's age when the server's `read` says nothing.
    private(set) var storedAt: Date?
    /// Whether the copy on disk has been read: at launch, off the main thread, so false for the first moments.
    private(set) var loaded = false
    /// The last fetch's outcome: `stored`, `same` (304), `none` (404), `failed: <why>`; empty before any.
    private(set) var last = ""
    /// Fetches begun in this process.
    private(set) var fetches = 0
    /// Called when a new programme is held.
    @ObservationIgnored var changed: (() -> Void)?
    @ObservationIgnored private var busy = false
    @ObservationIgnored private var queued: URL?
    /// When a `status` may next start a fetch, and the fetches failed in a row.
    @ObservationIgnored private var statusAfter = Date.distantPast
    @ObservationIgnored private var failures = 0
    /// The launch's read of the copy on disk: every fetch waits for it.
    @ObservationIgnored private var reading: Task<Void, Never>?
    /// When a link coming up last started a fetch, and the fetch held for the floor's end (links that came up inside
    /// it: one fetch, however many).
    @ObservationIgnored private var linkAt = Date.distantPast
    @ObservationIgnored private var linkHeld: Task<Void, Never>?

    var version: String? { programme?.version }

    init(path: URL = ScheduleStore.defaultFile) {
        self.path = path
        // Read and decoded off the main thread, then held here, on the main actor (`take`).
        reading = Task { [weak self] in
            let copy = await Task.detached(priority: .userInitiated) { ScheduleStore.read(path) }.value
            self?.take(copy)
        }
    }

    /// Reads the copy on disk now, on the caller's thread (the probes' way; the launch reads it off the main thread).
    /// Nothing changes when there is none or it does not read.
    func load() {
        loaded = true
        guard let copy = Self.read(path) else { return }
        programme = copy.programme
        storedAt = copy.storedAt
        scheduleLog.notice("schedule: read the copy on disk, version \(copy.programme.version, privacy: .public)")
    }

    /// The launch's read has landed: its copy is held, unless a programme was held meanwhile (a probe's `load`).
    private func take(_ copy: (programme: Programme, storedAt: Date?)?) {
        loaded = true
        guard let copy, programme == nil else { return }
        programme = copy.programme
        storedAt = copy.storedAt
        scheduleLog.notice("schedule: read the copy on disk, version \(copy.programme.version, privacy: .public)")
        changed?()
    }

    /// The copy at `path` and when this phone wrote it, read and decoded on the caller's thread; nil when there is none
    /// or it does not read.
    nonisolated private static func read(_ path: URL) -> (programme: Programme, storedAt: Date?)? {
        guard let data = try? Data(contentsOf: path) else { return nil }
        guard let programme = Programme.decode(data) else {
            scheduleLog.error("schedule: the copy on disk does not read; kept for the next good one")
            return nil
        }
        let storedAt = (try? FileManager.default.attributesOfItem(atPath: path.path)[.modificationDate]) as? Date
        return (programme, storedAt)
    }

    /// Fetches `GET /schedule` at `url` (one at a time: a fetch asked for meanwhile goes once this one is done).
    func refresh(from url: URL?, why: String) {
        guard Self.fetching, let url else { return }
        guard !busy else {
            queued = url
            return
        }
        busy = true
        fetches += 1
        let launchRead = reading
        Task { [weak self] in
            // After the launch's read of the copy: the fetch names the version held (a 304 when it is the server's).
            if let launchRead { await launchRead.value }
            guard self != nil else { return }
            let held = self?.programme?.version
            scheduleLog.notice("schedule: fetch (\(why, privacy: .public)), holding \(held ?? "none", privacy: .public)")
            let outcome = await Self.fetch(url, holding: held)
            guard let self else { return }
            self.settle(outcome)
            self.busy = false
            if case .failed = outcome {
                // Not tried again by itself: the next link, the front, or a `status` after a longer wait.
                self.failures += 1
                self.statusAfter = Date().addingTimeInterval(min(Self.statusGap * pow(2, Double(self.failures)), 300))
            } else {
                // It ended well: `status` waits the usual gap again, never the long one the failures before it set.
                self.statusAfter = min(self.statusAfter, Date().addingTimeInterval(Self.statusGap))
                self.failures = 0
            }
            // A fetch asked for meanwhile (the front, a link back up: never a `status`, which waits its turn) goes
            // now, whether this one failed or not: it was asked for because something changed since this one began,
            // and with no session there is no `status` to ask again.
            if let next = self.queued {
                self.queued = nil
                self.refresh(from: next, why: "asked meanwhile")
            }
        }
    }

    /// A link came up: a fetch, at least `linkFloor` after the last one a link started. One that comes up inside the
    /// floor is not lost (a phone with no copy is never left empty on a link that works): the links that came up
    /// meanwhile fetch once, at the floor's end.
    func linkUp(from url: URL?) {
        guard Self.fetching, let url else { return }
        let wait = linkAt.addingTimeInterval(Self.linkFloor).timeIntervalSinceNow
        guard wait > 0 else {
            linkAt = Date()
            return refresh(from: url, why: "link")
        }
        guard linkHeld == nil else { return }
        scheduleLog.notice("schedule: a link up inside the floor; its fetch goes in \(wait, format: .fixed(precision: 1)) s")
        linkHeld = Task { [weak self] in
            try? await Task.sleep(for: .seconds(wait))
            guard let self else { return }
            self.linkHeld = nil
            self.linkAt = Date()
            self.refresh(from: url, why: "link, at the floor's end")
        }
    }

    /// A `status`'s `schedule`: a version other than the one held is fetched; null (none, or the switch off) changes
    /// nothing.
    func heard(_ version: String?, from url: URL?) {
        guard let version, !version.isEmpty, version != programme?.version else { return }
        let now = Date()
        guard Self.fetching, url != nil, !busy, now >= statusAfter else { return }
        statusAfter = now.addingTimeInterval(Self.statusGap)
        refresh(from: url, why: "status names \(version)")
    }

    enum Outcome: Sendable {
        case fresh(Programme, Data)
        case same, none
        case failed(String)
    }

    private func settle(_ outcome: Outcome) {
        switch outcome {
        case .fresh(let programme, let data):
            do {
                try FileManager.default.createDirectory(at: path.deletingLastPathComponent(), withIntermediateDirectories: true)
                try data.write(to: path, options: .atomic)
                last = "stored"
            } catch {
                last = "stored in memory only: \(error.localizedDescription)"
            }
            self.programme = programme
            storedAt = Date()
            scheduleLog.notice("schedule: \(self.last, privacy: .public), version \(programme.version, privacy: .public)")
            changed?()
        case .same:
            last = "same"
        case .none:
            last = "none"
        case .failed(let why):
            last = "failed: \(why)"
        }
        if case .fresh = outcome { return }
        scheduleLog.notice("schedule: \(self.last, privacy: .public); keeping \(self.programme?.version ?? "none", privacy: .public)")
    }

    nonisolated private static let session: URLSession = {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.urlCache = nil
        return URLSession(configuration: configuration)
    }()

    nonisolated private static func fetch(_ url: URL, holding version: String?) async -> Outcome {
        var asked = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: timeout)
        if let version { asked.setValue("\"\(version)\"", forHTTPHeaderField: "If-None-Match") }
        let request = asked
        let wait = timeout
        // The request's own timeout is for silence; this one bounds the whole exchange, with room for a body that
        // comes slowly over a weak link (a minute at the usual 10 s).
        return await withTaskGroup(of: Outcome.self) { group in
            group.addTask {
                do {
                    let (data, response) = try await Self.session.data(for: request)
                    switch (response as? HTTPURLResponse)?.statusCode ?? 0 {
                    case 200:
                        guard let programme = Programme.decode(data) else { return .failed("not a programme") }
                        return .fresh(programme, data)
                    case 304: return .same
                    case 404: return .none
                    case let code: return .failed("HTTP \(code)")
                    }
                } catch {
                    return .failed(error.localizedDescription)
                }
            }
            group.addTask {
                try? await Task.sleep(for: .seconds(wait * 6))
                return .failed("not whole in \(Int(wait * 6)) s")
            }
            let first = await group.next() ?? .failed("no answer")
            group.cancelAll()
            return first
        }
    }
}

// MARK: the Schedule screen's list: zones made at a moment, then held

/// (w16) The list as the Schedule draws it for one day at one moment (W12 Settings' spec, *Schedule*). Today:
/// `EARLIER` (what has ended), `A · NOW` (the latest to start first), `B · NEXT` (every session at the earliest start
/// to come, by stage), `C · LATER` (by start, then stage), and it rests with NOW at the top (NEXT when nothing is on).
/// Another day, or today once all has ended: one zone, `A · SATURDAY · 31`, from the top. A zone with nothing in it
/// is left out. Made on open, on a day tap, at the front and on `↑ UPDATED`; never in between, so nothing moves.
struct ScheduleBoard: Equatable {
    enum Kind: String { case earlier, now, next, later, day }

    struct Zone: Equatable, Identifiable {
        let kind: Kind
        let rows: [ProgrammeSession]
        var id: String { kind.rawValue }
        /// `A`, `B`, `C`; none for EARLIER.
        var letter: String? {
            switch kind {
            case .earlier: nil
            case .now, .day: "A"
            case .next: "B"
            case .later: "C"
            }
        }
        /// What a row in it is, for its accessibility value.
        var state: String {
            switch kind {
            case .earlier: "ended"
            case .now: "now"
            case .next: "next"
            case .later, .day: "later"
            }
        }
    }

    let version: String
    let day: String
    /// Whether the day shown was today when it was drawn, and the moment it was drawn.
    let today: Bool
    let at: Date
    let zones: [Zone]
    /// Every row, in the order drawn.
    var rows: [ProgrammeSession] { zones.flatMap(\.rows) }
    /// The zone the list rests with at its top; nil for the top of the list.
    var rest: Kind? { zones.contains { $0.kind == .now } ? .now : zones.contains { $0.kind == .next } ? .next : nil }

    static func make(_ programme: Programme, day: String, now: Date, picked: Set<String> = []) -> ScheduleBoard {
        let sessions = programme.days.first { $0.date == day }?.sessions ?? []
        let isToday = day == date(of: now, in: programme.timeZone)
        // (w16) His picks (My day) first among rows of one start, and leading NOW: decided here, at a draw only.
        let order = { (a: ProgrammeSession, b: ProgrammeSession) -> Bool in Self.byStart(a, b, picked) }
        let ordered = sessions.sorted(by: order)
        guard isToday, sessions.contains(where: { !$0.isOver(at: now) }) else {
            return ScheduleBoard(version: programme.version, day: day, today: isToday, at: now,
                                 zones: ordered.isEmpty ? [] : [Zone(kind: .day, rows: ordered)])
        }
        let earlier = ordered.filter { $0.isOver(at: now) }
        let on = ordered.filter { $0.isOn(at: now) }.sorted { a, b in
            let (mineA, mineB) = (picked.contains(a.id), picked.contains(b.id))
            if mineA != mineB { return mineA }
            return a.startsAt != b.startsAt ? a.startsAt > b.startsAt : (a.stage, a.id) < (b.stage, b.id)
        }
        let ahead = ordered.filter { $0.startsAt > now }
        let first = ahead.first?.startsAt
        let next = ahead.filter { $0.startsAt == first }.sorted(by: order)
        let later = ahead.filter { $0.startsAt != first }
        let zones = [Zone(kind: .earlier, rows: earlier), Zone(kind: .now, rows: on), Zone(kind: .next, rows: next),
                     Zone(kind: .later, rows: later)].filter { !$0.rows.isEmpty }
        return ScheduleBoard(version: programme.version, day: day, today: true, at: now, zones: zones)
    }

    /// What a row was when the list was drawn, for its accessibility value: its zone's (`now`, `next`, `later`,
    /// `ended`); in a day's one zone, its own (`ended` once over, `now` while on, else `later`).
    func state(of session: ProgrammeSession, in zone: Zone) -> String {
        guard zone.kind == .day else { return zone.state }
        return session.isOver(at: at) ? "ended" : session.isOn(at: at) ? "now" : "later"
    }

    /// By start; among rows of one start, his picks first, then by stage.
    private static func byStart(_ a: ProgrammeSession, _ b: ProgrammeSession, _ picked: Set<String>) -> Bool {
        if a.startsAt != b.startsAt { return a.startsAt < b.startsAt }
        let (mineA, mineB) = (picked.contains(a.id), picked.contains(b.id))
        if mineA != mineB { return mineA }
        return (a.stage, a.id) < (b.stage, b.id)
    }

    /// The day the Schedule opens on: today, else the first day before the conference, the last after it (and the
    /// next day in a gap between two).
    static func openingDay(_ programme: Programme, now: Date) -> String? {
        let dates = programme.days.map(\.date).filter { !$0.isEmpty }
        let today = date(of: now, in: programme.timeZone)
        return dates.first { $0 >= today } ?? dates.last
    }

    /// The date of `now` on the conference's clock: `2026-12-05`.
    static func date(of now: Date, in zone: TimeZone) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.calendar = Calendar(identifier: .gregorian)
        f.timeZone = zone
        f.dateFormat = "yyyy-MM-dd"
        return f.string(from: now)
    }

    /// A day's weekday and number, `FRI 4`; and its weekday alone, `FRI`, `FRIDAY`.
    static func dayWords(_ date: String, _ pattern: String) -> String {
        let read = DateFormatter()
        read.locale = Locale(identifier: "en_US_POSIX")
        read.calendar = Calendar(identifier: .gregorian)
        read.timeZone = TimeZone(identifier: "UTC")
        read.dateFormat = "yyyy-MM-dd"
        guard let day = read.date(from: date) else { return date }
        read.dateFormat = pattern
        return read.string(from: day).uppercased()
    }

    /// The zone's caption: `EARLIER · 5`, `A · NOW · 2`, `B · NEXT · IN 12 MIN`, `C · LATER · 9`, `A · SATURDAY · 31`.
    func caption(_ zone: Zone, now: Date) -> String {
        switch zone.kind {
        case .earlier: return "EARLIER · \(zone.rows.count)"
        case .now: return "NOW · \(zone.rows.count)"
        case .next: return "NEXT · " + (zone.rows.first.map { TalkTime.countdown($0.talk, now: now) } ?? "").uppercased()
        case .later: return "LATER · \(zone.rows.count)"
        case .day: return "\(Self.dayWords(day, "EEEE")) · \(zone.rows.count)"
        }
    }

    /// When a session runs, on the phone's clock: `3:30–4:00 PM`, `11:30 AM–12:30 PM`; its start alone with no end.
    static func span(_ session: ProgrammeSession, zone: TimeZone = .current) -> String {
        let a = TalkTime.clock(session.startsAt, zone: zone)
        guard let end = session.endsAt, end > session.startsAt else { return a }
        let b = TalkTime.clock(end, zone: zone)
        return a.suffix(2) == b.suffix(2) ? "\(a.dropLast(3))–\(b)" : "\(a)–\(b)"
    }

    /// The Menu's Schedule row's value, never blank: `2 ON NOW`; nothing on, `NEXT 4:00 PM` today or
    /// `NEXT FRI 2:45 PM`; after the last session `ENDED`; with no programme `NOT ON THIS PHONE`. A slot "to be
    /// announced" (`tba`) is never on or next here, as the server's own `on` and `next` leave it out (Fable's review of
    /// f1b11ca, 5); the list still draws it in its place.
    static func door(_ programme: Programme?, now: Date, zone: TimeZone = .current) -> String {
        guard let programme, !programme.isEmpty else { return "NOT ON THIS PHONE" }
        let sessions = programme.sessions.filter { $0.kind != "tba" }
        let on = sessions.filter { $0.isOn(at: now) }.count
        if on > 0 { return "\(on) ON NOW" }
        guard let next = sessions.filter({ $0.startsAt > now }).min(by: { $0.startsAt < $1.startsAt }) else {
            return "ENDED"
        }
        let clock = TalkTime.clock(next.startsAt, zone: zone)
        if TalkTime.day(next.startsAt, now: now, zone: zone) == "Today" { return "NEXT \(clock)" }
        let weekday = DateFormatter()
        weekday.locale = Locale(identifier: "en_US_POSIX")
        weekday.timeZone = zone
        weekday.dateFormat = "EEE"
        return "NEXT \(weekday.string(from: next.startsAt).uppercased()) \(clock)"
    }

    /// The next moment after `now` the Menu row's value can change: a session's start or end, or midnight on the
    /// conference's clock (`NEXT SAT 8:30 AM` becomes `NEXT 8:30 AM`). Nil with no programme, and after the last end
    /// (`ENDED` for good).
    static func doorChange(_ programme: Programme?, after now: Date) -> Date? {
        guard let programme else { return nil }
        guard let first = programme.sessions.flatMap({ [$0.startsAt, $0.until] }).filter({ $0 > now }).min() else {
            return nil
        }
        return midnight(after: now, in: programme.timeZone).map { min($0, first) } ?? first
    }

    /// The next midnight after `now` on `zone`'s clock: when today's square moves to the next day's cell.
    static func midnight(after now: Date, in zone: TimeZone) -> Date? {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        return calendar.date(byAdding: .day, value: 1, to: calendar.startOfDay(for: now))
    }

    /// The list's last line: `AS OF WED 10:57 PM · 57 SESSIONS`, when the programme was read (the server's `read`;
    /// when it does not say, when this phone stored it), on the phone's clock.
    static func asOf(_ programme: Programme, storedAt: Date?, zone: TimeZone = .current) -> String {
        let count = programme.sessions.count
        let sessions = count == 1 ? "1 SESSION" : "\(count) SESSIONS"
        guard let when = readAt(programme.read, zone: programme.timeZone) ?? storedAt else { return sessions }
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = zone
        f.dateFormat = "EEE h:mm a"
        return "AS OF \(f.string(from: when).uppercased()) · \(sessions)"
    }

    /// `2026-12-02 22:55 PST` (or ISO 8601) as an instant, the wall time read on the conference's clock.
    static func readAt(_ read: String, zone: TimeZone) -> Date? {
        if let instant = Clock.parse(read.trimmingCharacters(in: .whitespaces)) { return instant }
        guard let match = read.firstMatch(of: /^\s*(\d{4}-\d{2}-\d{2})[ T](\d{1,2}):(\d{2})/) else { return nil }
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.calendar = Calendar(identifier: .gregorian)
        f.timeZone = zone
        f.dateFormat = "yyyy-MM-dd H:mm"
        return f.date(from: "\(match.1) \(match.2):\(match.3)")
    }
}

/// (w16) The Schedule screen's own state: the day shown and its list as drawn (held until it is drawn again), the
/// person page open over it, and counters the view follows to go back to its resting place.
@MainActor @Observable
final class ScheduleScreen {
    private(set) var day: String?
    private(set) var board: ScheduleBoard?
    /// The programme drawn: its days, rows and last line (a newer one held is not drawn in until `↑ UPDATED`).
    private(set) var drawn: Programme?
    /// Counts the draws: the list goes to its resting place on each.
    private(set) var redraws = 0
    /// A speaker's slug while their page is open over the Schedule.
    var page: String?
    /// (Probes and screens) counts requests to show the list from its very top, EARLIER included.
    private(set) var tops = 0
    /// The moment the list's countdowns were last read again (the minute's tick, at each moment one changes), and
    /// today's square with them (at midnight on the conference's clock it moves; the list stays as drawn).
    private(set) var counted = Date.distantPast
    /// By session id, the first name shown on a row's third line once a tap on its count (`+2`) has turned it to the
    /// names that did not fit. Every draw starts each row from its first names again.
    private(set) var turned: [String: Int] = [:]
    /// (w16) His picks (My day), read at each draw and only then: a tap never moves a row.
    @ObservationIgnored var picked: @MainActor () -> Set<String> = { [] }
    /// (w16) Whether the rows draw My day's boxes (`MyDayStore.boxes`), read at each draw and only then (the design
    /// keeper, Dec 3, 3:12 PM): the column never comes or goes while the Schedule is open, so no title changes width
    /// under his eye. Boxes drawn while the route is off take no tap (`MyDayStore.tap`).
    @ObservationIgnored var boxes: @MainActor () -> Bool = { false }
    /// Whether the list as drawn has the box's column.
    private(set) var boxed = false

    /// The Schedule opens: on today (or the nearest day of the programme), from its resting place.
    func open(_ programme: Programme?, now: Date) {
        page = nil
        day = programme.flatMap { ScheduleBoard.openingDay($0, now: now) }
        draw(programme, now: now)
    }

    /// A day's cell: that day, from its resting place.
    func pick(_ day: String, _ programme: Programme?, now: Date) {
        self.day = day
        draw(programme, now: now)
    }

    /// `↑ UPDATED`, and the app back at the front: drawn again from the programme held, on the same day (on the new
    /// today when the day shown was today).
    func redraw(_ programme: Programme?, now: Date) {
        guard let programme else { return draw(nil, now: now) }
        let days = Set(programme.days.map(\.date))
        if board?.today == true || day.map({ !days.contains($0) }) ?? true {
            day = ScheduleBoard.openingDay(programme, now: now)
        }
        draw(programme, now: now)
    }

    /// A programme arrived. With nothing drawn yet it is drawn now (no row can move under a thumb); otherwise the list
    /// holds and `↑ UPDATED` says so.
    func arrived(_ programme: Programme?, now: Date) {
        if drawn == nil { open(programme, now: now) }
    }

    /// Whether a newer programme is held than the one drawn.
    func updated(_ programme: Programme?) -> Bool {
        guard let programme, let drawn else { return false }
        return programme.version != drawn.version
    }

    func showTop() { tops += 1 }
    /// The minute's tick: the countdowns and today's square are read again by the clock, in place.
    func tick() { counted = TalkClock.now() }
    /// A tap on a row's count: its third line starts at that name (0: the first names again).
    func turn(_ session: String, to index: Int) { turned[session] = index > 0 ? index : nil }

    private func draw(_ programme: Programme?, now: Date) {
        turned = [:]
        // A page of someone the programme drawn no longer names closes: it would draw nothing over a list out of reach.
        if let slug = page, programme?.speaker(slug) == nil { page = nil }
        drawn = programme
        boxed = boxes()
        let mine = picked()
        board = programme.flatMap { programme in
            day.map { ScheduleBoard.make(programme, day: $0, now: now, picked: mine) }
        }
        redraws += 1
    }
}
