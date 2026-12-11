import XCTest

/// H2.2: the model's small items. Each case fails on the code before its fix.
final class ModelProbes: XCTestCase {
    private func wipeSessions() {
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
    }

    override func setUp() {
        super.setUp()
        wipeSessions()
    }

    override func tearDown() {
        wipeSessions()
        super.tearDown()
    }

    /// 12: a fresh start screen names the microphone, not a dash.
    @MainActor func testInputNameIsTheMicrophoneOnAFreshStart() {
        var config = LaunchConfig()
        config.silentSpeech = true
        let model = AppModel(config: config)
        XCTAssertNotEqual(model.inputName, "—")
        XCTAssertFalse(model.inputName.isEmpty)
        XCTAssertEqual(model.inputName, AudioCapture.microphoneName())

        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        XCTAssertEqual(AppModel(config: config).inputName, "file:room.wav")
    }

    /// 13: launch reads every session's metadata and opens only the newest unfinished one; a finished session's
    /// pending removal is not run, its files stay as they were.
    func testLaunchOpensOnlyTheUnfinishedSession() throws {
        let finished = try LocalSession.begin(startID: "finished-one", server: URL(string: "ws://x/ws")!, realm: .personal,
                                              mode: .talk, agent: "gregorovich", consented: true, offRecord: false)
        let audio = finished.dir.appendingPathComponent("audio.pcm")
        try Data(count: 20).write(to: audio)
        finished.markStopped()
        // A removal the finished session was left holding: opening the session would rewrite its audio.
        let metaURL = finished.dir.appendingPathComponent("session.json")
        var json = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: metaURL)) as? [String: Any])
        json["removing"] = ["spans": [["from": 0, "to": 5]]]
        try JSONSerialization.data(withJSONObject: json).write(to: metaURL)
        let metaBefore = try Data(contentsOf: metaURL)
        let audioBefore = try Data(contentsOf: audio)

        let open = try LocalSession.begin(startID: "open-one", server: URL(string: "ws://x/ws")!, realm: .personal,
                                          mode: .talk, agent: "gregorovich", consented: true, offRecord: false)

        let found = try XCTUnwrap(LocalSession.unfinished())
        XCTAssertEqual(found.id, open.id)
        XCTAssertEqual(try Data(contentsOf: metaURL), metaBefore, "a finished session's metadata was rewritten")
        XCTAssertEqual(try Data(contentsOf: audio), audioBefore, "a finished session's audio was rewritten")

        open.markStopped()
        XCTAssertNil(LocalSession.unfinished())
        XCTAssertEqual(try Data(contentsOf: metaURL), metaBefore)
    }

    /// 27: several mode taps wait in order; each matching report confirms the oldest, and no report overrides a tap
    /// that still waits.
    @MainActor func testModeTapsAreConfirmedInOrder() throws {
        var config = LaunchConfig()
        config.silentSpeech = true
        let model = AppModel(config: config)
        func report(_ mode: String) throws {
            model.received(try JSONSerialization.data(withJSONObject: ["type": "status", "mode": mode]))
        }
        model.setMode(.casual)
        model.setMode(.talk)
        model.setMode(.casual)
        XCTAssertEqual(model.mode, .casual)
        try report("casual")   // the first tap's answer
        XCTAssertEqual(model.mode, .casual)
        try report("talk")     // the second tap's answer: not a viewer's change
        XCTAssertEqual(model.mode, .casual, "an answer to an earlier tap overrode his last tap")
        try report("casual")   // the third tap's answer: nothing waits now
        XCTAssertEqual(model.mode, .casual)
        try report("talk")     // now a viewer's change
        XCTAssertEqual(model.mode, .talk)
    }

    /// A launch the probes drive: silent, no autostart, a server nothing listens on and an input file that is not
    /// there, so a resumed session stays offline and records nothing.
    private func probeConfig() -> LaunchConfig {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.server = URL(string: "ws://127.0.0.1:9/ws")!
        config.input = .file(URL(fileURLWithPath: "/nonexistent/probe-room.wav"))
        return config
    }

    /// 13, through the launch itself: with only a finished session on disk, holding a pending removal, `launched()`
    /// resumes nothing and leaves that session's metadata and audio byte for byte as they were.
    @MainActor func testLaunchedLeavesFinishedSessionUntouched() throws {
        let finished = try LocalSession.begin(startID: "finished-launch", server: URL(string: "ws://127.0.0.1:9/ws")!,
                                              realm: .personal, mode: .talk, agent: "gregorovich", consented: true,
                                              offRecord: false)
        let audio = finished.dir.appendingPathComponent("audio.pcm")
        try Data((0..<40).map { UInt8($0) }).write(to: audio)
        finished.markStopped()
        let metaURL = finished.dir.appendingPathComponent("session.json")
        var json = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: metaURL)) as? [String: Any])
        json["removing"] = ["spans": [["from": 0, "to": 5]]]
        try JSONSerialization.data(withJSONObject: json).write(to: metaURL)
        let metaBefore = try Data(contentsOf: metaURL)
        let audioBefore = try Data(contentsOf: audio)

        let model = AppModel(config: probeConfig())
        model.launched()
        RunLoop.current.run(until: Date().addingTimeInterval(0.3))   // anything launch started on the engine's queue

        XCTAssertEqual(model.screen, .start, "a finished session was resumed")
        XCTAssertNil(model.sessionID)
        XCTAssertEqual(try Data(contentsOf: metaURL), metaBefore, "launch rewrote a finished session's metadata")
        XCTAssertEqual(try Data(contentsOf: audio), audioBefore, "launch ran a finished session's pending removal")
    }

    /// 27, through a relaunch: three unconfirmed mode taps (with an off tap between them) survive the kill; after
    /// `launched()` the screen shows his last tap, each matching report confirms the oldest in order, no report
    /// overrides a tap that still waits, and only once all are confirmed does a viewer's change show.
    @MainActor func testRelaunchKeepsAllPendingModeTaps() throws {
        let killed = try LocalSession.begin(startID: "taps-relaunch", server: URL(string: "ws://127.0.0.1:9/ws")!,
                                            realm: .personal, mode: .talk, agent: "gregorovich", consented: true,
                                            offRecord: false)
        _ = killed.addIntent(type: "mode", mode: .casual)
        _ = killed.addIntent(type: "ai_out")
        _ = killed.addIntent(type: "mode", mode: .talk)
        _ = killed.addIntent(type: "mode", mode: .casual)

        let model = AppModel(config: probeConfig())
        model.launched()
        model.resumeLeftOpen()   // (w12) a session left open waits for RESUME
        XCTAssertEqual(model.sessionID, killed.id, "the killed session was not resumed")
        XCTAssertEqual(model.mode, .casual, "the screen does not show his last tap")
        func report(_ mode: String) throws {
            model.received(try JSONSerialization.data(withJSONObject: ["type": "status", "mode": mode]))
        }
        try report("casual")   // the first tap's answer
        XCTAssertEqual(model.mode, .casual)
        try report("talk")     // the second tap's answer: two taps still waited, so not a viewer's change
        XCTAssertEqual(model.mode, .casual, "an answer to an earlier tap overrode his last tap after the relaunch")
        try report("talk")     // a repeat of that answer: the third tap (casual) still waits
        XCTAssertEqual(model.mode, .casual, "a report overrode a tap that still waits")
        try report("casual")   // the third tap's answer: nothing waits now
        XCTAssertEqual(model.mode, .casual)
        try report("talk")     // now a viewer's change
        XCTAssertEqual(model.mode, .talk, "with every tap confirmed, a viewer's change must show")
    }

    /// 27: after a relaunch, every unconfirmed mode tap is still waiting, in order.
    func testPendingModesKeepTheirOrder() throws {
        let session = try LocalSession.begin(startID: "taps", server: URL(string: "ws://x/ws")!, realm: .personal,
                                             mode: .talk, agent: "gregorovich", consented: true, offRecord: false)
        _ = session.addIntent(type: "mode", mode: .casual)
        _ = session.addIntent(type: "ai_out")
        _ = session.addIntent(type: "mode", mode: .talk)
        let reopened = try XCTUnwrap(LocalSession.unfinished())
        XCTAssertEqual(reopened.pendingModes, [.casual, .talk])
        XCTAssertEqual(reopened.pendingMode, .talk)
    }
}
