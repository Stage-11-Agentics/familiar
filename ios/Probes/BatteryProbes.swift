import AVFoundation
import XCTest

/// *(battery warning)* Sat Dec 5 the phone's battery ran out 7 min 35 s into a session, and
/// nothing had said it was nearly empty. A Start at 10% or lower and not charging says so at once; a session that
/// records says so at 10% and again at 5%; a charge resets it. The battery is a stand-in (`AppModel.battery`), the
/// notices land on `FakeAlerts`; the session is real, on a tone, with the server unroutable.
/// Run: `ios/probe.py BatteryProbes` on Atlas.
final class BatteryProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("battery-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 60)
    }

    override func tearDown() {
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    // MARK: the warning's own rule

    func testItTellsAtTenAndAtFiveOnceEachUntilACharge() {
        var warning = BatteryWarning()
        XCTAssertNil(warning.reading(level: -1, charging: false), "an unknown level (the simulator) told him")
        XCTAssertNil(warning.reading(level: 0.5, charging: false))
        XCTAssertNil(warning.reading(level: 0.15, charging: false))
        XCTAssertEqual(warning.reading(level: 0.10, charging: false), 10, "10% unplugged said nothing")
        XCTAssertNil(warning.reading(level: 0.09, charging: false), "told twice above 5%")
        XCTAssertEqual(warning.reading(level: 0.05, charging: false), 5, "5% unplugged said nothing")
        XCTAssertNil(warning.reading(level: 0.02, charging: false), "told a third time")
        XCTAssertNil(warning.reading(level: 0.02, charging: true), "a charging phone was told")
        XCTAssertEqual(warning.reading(level: 0.08, charging: false), 8, "unplugged again and low, nothing said")
        XCTAssertEqual(warning.reading(level: 0.05, charging: false), 5)
    }

    /// (Astra on 84214304, item 1) A charge no reading saw (it fell between two beats): a level above the marks
    /// re-arms them, so later drops are told again.
    func testAChargeNoReadingSawStillReArms() {
        var warning = BatteryWarning()
        XCTAssertEqual(warning.reading(level: 0.10, charging: false), 10)
        XCTAssertEqual(warning.reading(level: 0.05, charging: false), 5)
        XCTAssertNil(warning.reading(level: 0.60, charging: false), "60% unplugged told him")
        XCTAssertEqual(warning.reading(level: 0.10, charging: false), 10, "after an unseen charge, 10% said nothing")
        XCTAssertEqual(warning.reading(level: 0.05, charging: false), 5, "after an unseen charge, 5% said nothing")
        XCTAssertNil(warning.reading(level: 0.04, charging: false), "told a third time")
    }

    /// (train 113's verifier, run 3) A one-point wobble unplugged, or a 5% step on a phone that reads in 5s, is no
    /// charge: each mark is told once. A real climb (to 20%) still re-arms both.
    func testAWobbleIsNoCharge() {
        XCTAssertEqual(told([0.10, 0.11, 0.10, 0.11, 0.10, 0.09]), [10], "10, 11, 10 told 10 again")
        XCTAssertEqual(told([0.10, 0.09, 0.06, 0.05, 0.06, 0.05, 0.04]), [10, 5], "5, 6, 5 told 5 again")
        XCTAssertEqual(told([0.10, 0.15, 0.10, 0.15, 0.10]), [10], "10, 15, 10 told 10 again")
        XCTAssertEqual(told([0.10, 0.05, 0.20, 0.10, 0.05]), [10, 5, 10, 5], "an unseen charge to 20% did not re-arm")
    }

    /// What one warning tells over unplugged readings, in order.
    private func told(_ levels: [Float]) -> [Int] {
        var warning = BatteryWarning()
        return levels.compactMap { warning.reading(level: $0, charging: false) }
    }

    func testAStartBelowBothMarksTellsOnce() {
        var warning = BatteryWarning()
        XCTAssertEqual(warning.reading(level: 0.03, charging: false), 3, "a Start at 3% said nothing")
        XCTAssertNil(warning.reading(level: 0.02, charging: false), "3% then 2% told twice")
        var charging = BatteryWarning()
        XCTAssertNil(charging.reading(level: 0.04, charging: true), "a Start at 4% on the charger told him")
    }

    func testTheNoticeSaysTheLevelAndWhatToDo() {
        let content = BatteryWarning.content(8)
        XCTAssertEqual(content.title, "Battery 8%")
        XCTAssertEqual(content.body, "Plug in, or recording stops with the phone.")
        XCTAssertEqual(content.interruptionLevel, .timeSensitive)
        XCTAssertNotNil(content.sound, "the battery's notice makes no sound")
    }

    // MARK: a real session

    /// A Start at 8% and not charging posts the notice at once; a Start at 8% charging, or at 50%, does not.
    @MainActor func testAStartAtLowBatterySaysSoAtOnce() throws {
        for (level, charging, told) in [(Float(0.08), false, [8]), (0.08, true, []), (0.5, false, [])] {
            let alerts = FakeAlerts()
            let model = AppModel(config: config())
            model.alerts = alerts
            model.battery = { (level, charging) }
            model.startSession()
            XCTAssertNotNil(Recorders.shared.recording.first, "the control failed: no engine records")
            XCTAssertEqual(alerts.batteryPosts, told, "a Start at \(level), charging \(charging)")
            model.endSession()
            XCTAssertTrue(wait(3) { model.screen == .start }, "the control failed: End never showed the start screen")
            Self.endEveryRecorder()
        }
    }

    /// Recording from 50%: nothing; 10%: told; 9%: not again; 5%: told; on the charger then off it at 6%: told again;
    /// after End: nothing.
    @MainActor func testWhileRecordingItSaysSoAtTenAndAgainAtFive() throws {
        let alerts = FakeAlerts()
        let model = AppModel(config: config())
        model.alerts = alerts
        let battery = FakeBattery()
        model.battery = { (battery.level, battery.charging) }
        model.startSession()
        let engine = try XCTUnwrap(Recorders.shared.recording.first, "the control failed: no engine records")
        XCTAssertTrue(wait(10) { model.capturing && alerts.deadManArms >= 1 },
                      "the control failed: the session never recorded")
        var beat = 1.0
        func reading(_ level: Float, charging: Bool = false) {
            battery.level = level
            battery.charging = charging
            beat += 1
            engine.chunkForProbe(capturedAt: Date().addingTimeInterval(beat * (DeadMan.every + 1)))
            settle(0.6)
        }
        XCTAssertEqual(alerts.batteryPosts, [], "50% told him")
        reading(0.10)
        XCTAssertTrue(wait(2) { alerts.batteryPosts == [10] }, "10% while recording: \(alerts.batteryPosts)")
        reading(0.09)
        XCTAssertEqual(alerts.batteryPosts, [10], "9% told him again")
        reading(0.05)
        XCTAssertTrue(wait(2) { alerts.batteryPosts == [10, 5] }, "5% while recording: \(alerts.batteryPosts)")
        reading(0.05, charging: true)
        reading(0.06)
        XCTAssertTrue(wait(2) { alerts.batteryPosts == [10, 5, 6] }, "unplugged again at 6%: \(alerts.batteryPosts)")
        model.endSession()
        XCTAssertTrue(wait(3) { model.screen == .start }, "the control failed: End never showed the start screen")
        reading(0.03)
        XCTAssertEqual(alerts.batteryPosts, [10, 5, 6], "a chunk after End told him")
    }

    // MARK: helpers (as W16InputProbes')

    /// The battery a probe sets; main-actor bound, so the model's reading of it may capture it.
    @MainActor private final class FakeBattery {
        var level: Float = 0.5
        var charging = false
    }

    /// Never the live server: a port nothing listens on.
    private func config() -> LaunchConfig {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.server = URL(string: "ws://127.0.0.1:9/ws")!
        config.input = .file(room)
        return config
    }

    private static func endEveryRecorder() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
    }

    @MainActor private func wait(_ seconds: Double, _ condition: () -> Bool) -> Bool {
        let end = Date().addingTimeInterval(seconds)
        while Date() < end {
            if condition() { return true }
            RunLoop.current.run(until: Date().addingTimeInterval(0.05))
        }
        return condition()
    }

    @MainActor private func settle(_ seconds: Double) {
        RunLoop.current.run(until: Date().addingTimeInterval(seconds))
    }

    private static func writeTone(_ url: URL, seconds: Double) throws {
        let format = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 16_000, channels: 1, interleaved: false)!
        let file = try AVAudioFile(forWriting: url, settings: [AVFormatIDKey: kAudioFormatLinearPCM,
                                                               AVSampleRateKey: 16_000, AVNumberOfChannelsKey: 1,
                                                               AVLinearPCMBitDepthKey: 16,
                                                               AVLinearPCMIsFloatKey: false],
                                   commonFormat: .pcmFormatFloat32, interleaved: false)
        let frames = AVAudioFrameCount(seconds * 16_000)
        let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: frames)!
        buffer.frameLength = frames
        let samples = buffer.floatChannelData![0]
        for i in 0..<Int(frames) { samples[i] = 0.3 * sinf(2 * .pi * 440 * Float(i) / 16_000) }
        try file.write(from: buffer)
    }
}
