import Foundation

enum Realm: String, CaseIterable, Sendable {
    case personal, company
}

enum Mode: String, CaseIterable, Sendable {
    case talk, casual
}

/// The agent a session talks to (PROTOCOL.md `start.agent`); GregorOvich is the default.
enum Agent: String, CaseIterable, Sendable {
    case gregorovich, phosphor

    /// The name the screens show for the session's agent.
    var displayName: String {
        switch self {
        case .gregorovich: "GregorOvich"
        case .phosphor: "Phosphor"
        }
    }
}

/// The link's state as `status.connection` reports it (PROTOCOL.md: `live`, `reconnecting`, `offline`).
enum LinkState: String, Sendable {
    case live, reconnecting, offline
}

/// Where audio comes from: the phone's audio input (a microphone) or a file standing in for the room.
enum InputSource: Sendable, Equatable {
    case microphone
    case file(URL)
}

/// Where the phone's own words come from (FAMILIAR_WORDS): its own recognizer, none, or (checks only) a recognizer
/// on another machine at `host:port`.
enum WordsSetting: Sendable, Equatable {
    case device, off
    case relay(String)

    init(_ raw: String?) {
        switch raw {
        case "off": self = .off
        case let raw? where raw.hasPrefix("relay:"): self = .relay(String(raw.dropFirst("relay:".count)))
        default: self = .device
        }
    }
}

/// The launch environment of PROTOCOL.md ("The iPhone app"). Debug builds read it; release builds use the defaults.
struct LaunchConfig: Sendable {
    /// The standing server on Atlas, used when no `FAMILIAR_SERVER` is given and the app is not under test.
    static let standingServer = URL(string: "wss://atlas.example.ts.net:8795/ws")!
    /// Where nothing listens (port 9, discard): the server under test when none is named, so no probe or check can
    /// reach the standing server by default (Dec 3, 8:49 AM: a probe's model composed a leave card on Atin's ended
    /// session there; the AGENTS.md pitfall, tests become live actuators once a real service exists).
    static let unroutableServer = URL(string: "ws://127.0.0.1:9/ws")!
    /// Whether this process runs under XCTest: the probes run in the app's own process with its configuration file
    /// named in the environment. (An app a UI test launches is not: FamiliarCheck names it a server, always.)
    static let underTest = ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] != nil
    /// The server when none is named.
    static var defaultServer: URL { underTest ? unroutableServer : standingServer }

    var server: URL = defaultServer
    var input: InputSource = .microphone
    var autostart = false
    var realm: Realm?
    var mode: Mode?
    /// The agent the next `start` names (`gregorovich` or `phosphor`); nil is GregorOvich.
    var agent: String?
    /// *(w14)* Whether the next `start` asks for the room's energy readings: the phone's stored setting, never the
    /// environment (`AppModel.energyWanted`).
    var energy = true
    var reset = false
    var still = false
    var silentSpeech = false
    var words: WordsSetting = .device
    /// (w13) Whether FAMILIAR_WORDS was given: then it wins over the Menu's stored Words.
    var wordsGiven = false
    /// (w13) FAMILIAR_CARDS (`vertical` or `sideways`): the feed's direction, over the Menu's stored Cards.
    var cards: String?
    /// (w7) How long Like or Don't like alone waits for its reason before it is sent (FAMILIAR_SEND_PAUSE seconds;
    /// checks lengthen or shorten it).
    var sendPause: TimeInterval = 6
    /// (w12) The instant talk times are read at, at launch (FAMILIAR_CLOCK: ISO 8601 with offset, or unix seconds);
    /// it then moves on in real time. Nil: the phone's own clock.
    var clock: Date?
    /// (w15) The badges' gate on the day's first Start (FAMILIAR_BADGE `on` or `off`). On, but for the UI checks'
    /// launches (which always carry FAMILIAR_STILL=1): off for them unless they say on.
    var badge = true
    /// *(w15, the Familiar Captain, Dec 3, 9:52 AM)* The ask cards' notifications and, at a Start while never asked,
    /// the line of why before the system's question (FAMILIAR_NOTIFY `on` or `off`). On, but off for the UI checks'
    /// launches (FAMILIAR_STILL=1) unless they say on.
    var notify = true

    static func current(_ environment: [String: String] = ProcessInfo.processInfo.environment) -> LaunchConfig {
        var config = LaunchConfig()
        #if DEBUG
        let env = environment
        #else
        let env: [String: String] = [:]
        #endif
        if let raw = env["FAMILIAR_SERVER"], let url = URL(string: raw) { config.server = url }
        if let path = env["FAMILIAR_INPUT_FILE"], !path.isEmpty { config.input = .file(URL(fileURLWithPath: path)) }
        config.autostart = env["FAMILIAR_AUTOSTART"] == "1"
        config.realm = env["FAMILIAR_REALM"].flatMap(Realm.init(rawValue:))
        config.mode = env["FAMILIAR_MODE"].flatMap(Mode.init(rawValue:))
        config.reset = env["FAMILIAR_RESET"] == "1"
        config.still = env["FAMILIAR_STILL"] == "1"
        config.silentSpeech = env["FAMILIAR_SPEECH"] == "silent"
        config.words = WordsSetting(env["FAMILIAR_WORDS"])
        config.wordsGiven = env["FAMILIAR_WORDS"] != nil
        config.cards = env["FAMILIAR_CARDS"]
        if let raw = env["FAMILIAR_SEND_PAUSE"], let pause = TimeInterval(raw), pause > 0, pause <= 600 {
            config.sendPause = pause
        }
        switch env["FAMILIAR_BADGE"] {
        case "on": config.badge = true
        case "off": config.badge = false
        default: config.badge = env["FAMILIAR_STILL"] != "1"
        }
        switch env["FAMILIAR_NOTIFY"] {
        case "on": config.notify = true
        case "off": config.notify = false
        default: config.notify = env["FAMILIAR_STILL"] != "1"
        }
        if let raw = env["FAMILIAR_CLOCK"], !raw.isEmpty {
            config.clock = Clock.parse(raw) ?? TimeInterval(raw).map { Date(timeIntervalSince1970: $0) }
        }
        return config
    }
}

/// Times as PROTOCOL.md writes them: local ISO 8601 with milliseconds and the UTC offset.
enum Clock {
    static func stamp(_ date: Date = Date()) -> String {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        f.timeZone = .current
        return f.string(from: date)
    }

    static func parse(_ text: String) -> Date? {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f.date(from: text) ?? ISO8601DateFormatter().date(from: text)
    }

    /// `HH:mm:ss` on the phone's clock, always 24-hour (a US-locale phone would otherwise give 07:02 with no AM/PM).
    static func hms(_ date: Date) -> String {
        date.formatted(Date.VerbatimFormatStyle(
            format: "\(hour: .twoDigits(clock: .twentyFourHour, hourCycle: .zeroBased)):\(minute: .twoDigits):\(second: .twoDigits)",
            locale: posix, timeZone: .current, calendar: gregorian))
    }

    /// `HH:mm` on the phone's clock, always 24-hour.
    static func hm(_ date: Date) -> String {
        date.formatted(Date.VerbatimFormatStyle(
            format: "\(hour: .twoDigits(clock: .twentyFourHour, hourCycle: .zeroBased)):\(minute: .twoDigits)",
            locale: posix, timeZone: .current, calendar: gregorian))
    }

    private static let posix = Locale(identifier: "en_US_POSIX")
    private static let gregorian = Calendar(identifier: .gregorian)

    /// `mm:ss` for a duration.
    static func mmss(_ seconds: TimeInterval) -> String {
        let s = max(0, Int(seconds))
        return String(format: "%02d:%02d", s / 60, s % 60)
    }

    /// A recording's length as recorders show it: `MM:SS` under an hour, then `H:MM:SS` (w7).
    static func duration(_ seconds: TimeInterval) -> String {
        let s = max(0, Int(seconds))
        guard s >= 3_600 else { return mmss(seconds) }
        return String(format: "%d:%02d:%02d", s / 3_600, s / 60 % 60, s % 60)
    }

    static var zone: String { TimeZone.current.abbreviation() ?? "" }
}
