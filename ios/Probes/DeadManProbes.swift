import UserNotifications
import XCTest

/// *(Saturday lost audio)* The dead man's notices as one arm sets them (`DeadMan.requests`, what `AskNotifications`
/// hands the notification center). Sat Dec 5 the phone's battery ran out, 7 min 35 s into a session, and
/// it was back on 79 s later; the one notice came due 45 s after the last audio, while it was off, and nothing told him
/// for 1 h 51 min. A notice due while the phone is off is taken as lost here (iOS's handling of one is unproven), so a
/// later one must come once the phone is back. Hostless: no notification center, only the requests.
/// Run: `ios/probe.py DeadManProbes` on Atlas.
final class DeadManProbes: XCTestCase {
    /// When each notice of one arm comes due, in seconds after it, with its identifier.
    private func due() throws -> [(id: String, at: TimeInterval)] {
        try DeadMan.requests().map { request in
            let trigger = try XCTUnwrap(request.trigger as? UNTimeIntervalNotificationTrigger,
                                        "\(request.identifier) is not due a time after the arm")
            XCTAssertFalse(trigger.repeats, "\(request.identifier) repeats")
            return (request.identifier, trigger.timeInterval)
        }
    }

    /// The phone goes off just after the last arm and is back `off` seconds later: a notice comes due after that, soon
    /// enough to matter. Saturday's outage is the first (79 s off; the arm up to `DeadMan.every` before the last
    /// audio).
    func testAPhoneThatWasOffWhenTheNoticeCameDueIsStillTold() throws {
        let notices = try due()
        for (off, within) in [(79 + DeadMan.every, 120.0), (5 * 60, 600), (10 * 60, 600), (20 * 60, 900)] {
            let next = notices.map(\.at).filter { $0 > off }.min()
            XCTAssertNotNil(next, "a phone off for \(Int(off)) s after the last arm is never told it stopped hearing")
            if let next {
                XCTAssertLessThanOrEqual(next - off, within,
                                         "a phone back on after \(Int(off)) s is told only \(Int(next - off)) s later")
            }
        }
    }

    /// A notice he misses is followed by another, for at least half an hour; never one he would be told twice at once.
    func testANoticeHeMissesIsFollowedByAnother() throws {
        let times = try due().map(\.at)
        XCTAssertEqual(times.first, DeadMan.after, "the first notice no longer comes \(Int(DeadMan.after)) s after")
        XCTAssertEqual(times, times.sorted(), "the notices are not in the order they come")
        XCTAssertEqual(Set(times).count, times.count, "two notices come at once")
        XCTAssertGreaterThanOrEqual(times.last ?? 0, 30 * 60, "he is told for less than half an hour")
        XCTAssertGreaterThan(times.first ?? 0, DeadMan.every,
                             "a notice comes before the next arm could move it: it would show while audio arrives")
    }

    /// Each notice is a request of its own (one identifier would let a later notice replace an earlier one before it
    /// came), in one thread; a disarm names every one; a later one says how long nothing was heard.
    func testEachNoticeIsItsOwnAndADisarmTakesThemAll() throws {
        let requests = DeadMan.requests()
        let ids = requests.map(\.identifier)
        XCTAssertEqual(ids.first, DeadMan.identifier, "the first notice lost its identifier")
        XCTAssertEqual(Set(ids).count, ids.count, "two notices share an identifier: one replaces the other")
        XCTAssertEqual(Set(DeadMan.identifiers), Set(ids), "a disarm leaves a notice set")
        for request in requests {
            XCTAssertEqual(request.content.threadIdentifier, DeadMan.identifier,
                           "\(request.identifier) is in its own thread")
            XCTAssertEqual(request.content.title, DeadMan.title)
            XCTAssertEqual(request.content.interruptionLevel, .timeSensitive)
            XCTAssertNotNil(request.content.sound, "\(request.identifier) makes no sound")
        }
        XCTAssertEqual(requests.first?.content.body, DeadMan.body, "the first notice's words changed")
        XCTAssertEqual(requests.last?.content.body, "Nothing heard for 1 hour. \(DeadMan.body)")
        XCTAssertEqual(DeadMan.span(120), "2 minutes")
        XCTAssertEqual(DeadMan.span(60), "1 minute")
        XCTAssertEqual(DeadMan.span(7200), "2 hours")
    }
}

/// *(F1, F6, the verifier of train 112)* When the dead man is set and taken away outside the input's audio: a Start
/// sets it at once, so an input that never delivers audio is still told of; a launch with no session left open takes
/// away the dead man an earlier process left (pending rungs, or shown), and one that finds a session left open keeps
/// it until RESUME or END. The notices land on `FakeAlerts`; the server is unroutable.
/// Run: `ios/probe.py DeadManLaunchProbes` on Atlas.
@MainActor
final class DeadManLaunchProbes: XCTestCase {
    /// An input that never opens: a file that is not there.
    private let missing = FileManager.default.temporaryDirectory.appendingPathComponent("dead-man-no-room.wav")

    override func setUp() {
        super.setUp()
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
    }

    override func tearDown() {
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        super.tearDown()
    }

    /// F6: a Start whose input never delivers audio sets the dead man as it starts, and nothing else sets it.
    func testAStartWhoseInputNeverDeliversIsStillWatched() {
        let alerts = FakeAlerts()
        let model = AppModel(config: config())
        model.alerts = alerts
        model.startSession()
        XCTAssertEqual(model.screen, .live, "the control failed: the Start did not show the live screen")
        XCTAssertEqual(alerts.deadManArms, 1, "a Start set no dead man before any audio")
        settle(2)
        XCTAssertFalse(model.capturing, "the control failed: the missing input delivered audio")
        XCTAssertEqual(alerts.deadManArms, 1, "the dead man was set again with no audio")
    }

    /// F1: a launch to the start screen (no session left open) takes the dead man away.
    func testALaunchWithNoSessionLeftOpenTakesTheDeadManAway() {
        let alerts = FakeAlerts()
        let model = AppModel(config: config())
        model.alerts = alerts
        model.launched()
        XCTAssertEqual(model.screen, .start, "the control failed: the launch did not show the start screen")
        XCTAssertEqual(alerts.deadManDisarms, 1, "a launch to the start screen left an earlier dead man set")
    }

    /// F1: a launch that finds a session left open keeps the dead man: nothing records until RESUME.
    func testALaunchWithASessionLeftOpenKeepsIt() throws {
        let open = try LocalSession.begin(startID: UUID().uuidString, server: URL(string: "ws://127.0.0.1:9/ws")!,
                                          realm: .personal, mode: .talk, agent: "gregorovich", consented: true,
                                          offRecord: false)
        let alerts = FakeAlerts()
        let model = AppModel(config: config())
        model.alerts = alerts
        model.launched()
        XCTAssertEqual(model.screen, .leftOpen, "the control failed: \(open.id) was not shown left open")
        XCTAssertEqual(alerts.deadManDisarms, 0, "a launch took away the dead man of a session left open")
    }

    /// Never the live server: a port nothing listens on.
    private func config() -> LaunchConfig {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.server = URL(string: "ws://127.0.0.1:9/ws")!
        config.input = .file(missing)
        return config
    }

    private static func endEveryRecorder() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
    }

    private func settle(_ seconds: Double) {
        RunLoop.current.run(until: Date().addingTimeInterval(seconds))
    }
}
