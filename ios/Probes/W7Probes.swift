import XCTest

/// W7 Chrome: the day's recording time, counted from the recordings themselves (PROTOCOL.md w7, `record.time`).
final class W7Probes: XCTestCase {
    private let rate = AudioCapture.sampleRate
    private var today: DateInterval { Calendar.current.dateInterval(of: .day, for: Date())! }

    override func setUp() {
        super.setUp()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        super.tearDown()
    }

    private func begin(_ id: String) throws -> LocalSession {
        try LocalSession.begin(startID: id, server: URL(string: "ws://x/ws")!, realm: .personal, mode: .casual,
                               agent: "gregorovich", consented: true, offRecord: false)
    }

    /// `seconds` of silence in 0.25 s chunks, each written at its own wall time from `start`; returns the time after.
    @discardableResult
    private func record(_ session: LocalSession, _ seconds: Double, from start: Date) throws -> Date {
        var at = start
        for _ in 0..<Int((seconds / 0.25).rounded()) {
            try session.append(Data(count: Int(0.25 * rate) * 2), at: at)
            at = at.addingTimeInterval(0.25)
        }
        return at
    }

    func testDurationReadsAsRecordersDo() {
        XCTAssertEqual(Clock.duration(0), "00:00")
        XCTAssertEqual(Clock.duration(59.9), "00:59")
        XCTAssertEqual(Clock.duration(61), "01:01")
        XCTAssertEqual(Clock.duration(3_599), "59:59")
        XCTAssertEqual(Clock.duration(3_600), "1:00:00")
        XCTAssertEqual(Clock.duration(36_062), "10:01:02")
        XCTAssertEqual(Clock.duration(-3), "00:00")
    }

    /// Only what was recorded in the day counts: a recording across midnight splits at it, and a pause (nothing
    /// written) adds nothing however long it lasts.
    func testRecordingAcrossMidnightCountsOnlyTheDaysPart() throws {
        let session = try begin("across")
        var at = try record(session, 10, from: today.start.addingTimeInterval(-6))   // 6 s yesterday, 4 s today
        at = at.addingTimeInterval(30)                                              // paused: nothing written
        try record(session, 5, from: at)
        XCTAssertEqual(session.recorded(in: today), 9, accuracy: 0.01)
        let yesterday = Calendar.current.dateInterval(of: .day, for: today.start.addingTimeInterval(-1))!
        XCTAssertEqual(session.recorded(in: yesterday), 6, accuracy: 0.01)
    }

    /// A span said off the record elsewhere leaves the file, and the day's time with it.
    func testACutSpanLeavesTheDaysTime() throws {
        let session = try begin("cut")
        let start = today.start.addingTimeInterval(3_600)
        try record(session, 10, from: start)
        XCTAssertEqual(session.recorded(in: today), 10, accuracy: 0.01)
        let from = start.addingTimeInterval(2)
        let spans = session.samples(during: [LocalSession.WallSpan(from: from, to: from.addingTimeInterval(3))])
        guard case .removed = session.remove(spans) else { return XCTFail("the span was not cut") }
        XCTAssertEqual(session.recorded(in: today), 10 - 3 - 2 * LocalSession.spanMargin, accuracy: 0.01)
    }

    /// The other sessions' time comes from their metadata and file sizes: every session today but the live one; a
    /// removal still pending is taken out; a recording last written before today is not read at all.
    func testOtherSessionsCountFromTheirFiles() throws {
        let start = today.start.addingTimeInterval(60)
        let ended = try begin("ended")
        try record(ended, 10, from: start)
        ended.markStopped()
        let live = try begin("live")
        try record(live, 4, from: start.addingTimeInterval(20))
        XCTAssertEqual(LocalSession.recorded(in: today), 14, accuracy: 0.01)
        XCTAssertEqual(LocalSession.recorded(in: today, except: live.dir.lastPathComponent), 10, accuracy: 0.01)

        // A removal the ended session was left holding: 2 s of it are on their way out.
        let metaURL = ended.dir.appendingPathComponent("session.json")
        var json = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: metaURL)) as? [String: Any])
        json["removing"] = ["spans": [["from": 16_000, "to": 48_000]]]
        try JSONSerialization.data(withJSONObject: json).write(to: metaURL)
        XCTAssertEqual(LocalSession.recorded(in: today, except: live.dir.lastPathComponent), 8, accuracy: 0.01)

        // The same removal, killed after the cut file took the old one's place: the same 8 s, not 6.
        let audio = ended.dir.appendingPathComponent("audio.pcm")
        try Data(count: Int(8 * rate) * 2).write(to: audio)
        json["removing"] = ["spans": [["from": 16_000, "to": 48_000]], "staged": true]
        try JSONSerialization.data(withJSONObject: json).write(to: metaURL)
        XCTAssertEqual(LocalSession.recorded(in: today, except: live.dir.lastPathComponent), 8, accuracy: 0.01)

        // Last written yesterday: nothing of today, whatever its metadata says.
        try FileManager.default.setAttributes([.modificationDate: today.start.addingTimeInterval(-60)],
                                              ofItemAtPath: ended.dir.appendingPathComponent("audio.pcm").path)
        XCTAssertEqual(LocalSession.recorded(in: today, except: live.dir.lastPathComponent), 0, accuracy: 0.01)
    }

    /// After a flight west the day counted began on the zone's previous date: its time still shows until it ends.
    func testADayCountedInAnotherZoneStillShows() {
        let now = today.start.addingTimeInterval(1_800)
        let east = DateInterval(start: today.start.addingTimeInterval(-3 * 3_600), duration: 86_400)
        let recorded = RecordedToday(day: east, others: 600, mine: 75)
        XCTAssertFalse(Calendar.current.isDate(now, inSameDayAs: east.start))
        XCTAssertEqual(recorded.seconds(at: now), 675)
        XCTAssertEqual(recorded.seconds(at: east.end), 0)
    }

    /// The first frame after a launch already shows the day's time (the unfinished session's: the probe below).
    @MainActor func testLaunchShowsTheDaysTimeAtOnce() throws {
        let ended = try begin("ended")
        try record(ended, 10, from: today.start.addingTimeInterval(60))
        ended.markStopped()
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        let model = AppModel(config: config)
        model.launched()
        XCTAssertEqual(model.recorded.seconds(at: Date()), 10, accuracy: 0.01)
    }

    /// (W9) The launch runs once per process, and counts the unfinished session it resumes. iOS may rebuild the app's
    /// window while it records in the background, and the root view's `.task` then calls `launched()` again: that call
    /// must neither count the day again nor resume the live session under a second engine.
    @MainActor func testASecondLaunchResumesNothing() throws {
        let open = try begin("open")   // never stopped: the launch resumes it
        try record(open, 4, from: today.start.addingTimeInterval(60))
        let ended = try begin("ended")
        try record(ended, 10, from: today.start.addingTimeInterval(120))
        ended.markStopped()
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.server = URL(string: "ws://127.0.0.1:9/ws")!                       // nothing listens there
        config.input = .file(URL(fileURLWithPath: "/nonexistent/probe-room.wav"))  // and nothing is recorded
        let model = AppModel(config: config)
        model.launched()
        model.resumeLeftOpen()   // (w12) a session left open waits for RESUME
        XCTAssertEqual(model.sessionID, open.id, "the unfinished session was not resumed")
        XCTAssertEqual(model.recorded.seconds(at: Date()), 14, accuracy: 0.01, "the unfinished session is left out")
        model.recorded = RecordedToday(day: today, others: 1, mine: 0)
        model.launched()
        XCTAssertEqual(model.recorded.others, 1, "a second launch counted the day again and resumed the session again")
        XCTAssertEqual(model.sessionID, open.id)
    }

    /// The screen shows nothing for a day it has not counted, and an ended session's time stays in the day's.
    @MainActor func testTheScreenKeepsAnEndedSessionsTime() {
        var config = LaunchConfig()
        config.silentSpeech = true
        let model = AppModel(config: config)
        let now = Date()
        XCTAssertEqual(model.recorded.seconds(at: now), 0)
        model.recorded = RecordedToday(day: today, others: 600, mine: 75)
        XCTAssertEqual(model.recorded.seconds(at: now), 675)
        XCTAssertEqual(model.recorded.seconds(at: today.end.addingTimeInterval(1)), 0, "a new day starts at nothing")
        // A report from an engine that is not the live one changes nothing.
        model.recordedChanged(RecordedToday(day: today, others: 0, mine: 3), from: ObjectIdentifier(model))
        XCTAssertEqual(model.recorded.seconds(at: now), 675)
        model.sessionEnded()
        XCTAssertEqual(model.recorded.others, 675)
        XCTAssertEqual(model.recorded.mine, 0)
        XCTAssertEqual(model.recorded.seconds(at: now), 675)
    }
}
