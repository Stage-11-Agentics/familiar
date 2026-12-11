import AVFoundation
import os
import XCTest

/// *(Mic Open Crash)* Sun Dec 6, Familiar 0.9 (10) on iOS 27.2.1, the phone locked for an hour: an open of the
/// input called `installTap`, AVFAudio refused the tap and raised an Objective-C exception ("Failed to create tap due
/// to format mismatch"), Swift could not catch it, and the app aborted on the audio queue; about 1.5 min of the room
/// was lost before he opened the app again. A refused tap is now a failed open that the session tries again at once.
///
/// No simulator can move its hardware's format under an open, so `AudioCapture.refuseTapsForProbe` has AVFAudio refuse
/// the tap from the same call another way (a tap already on the bus): the same exception domain, raised where Dec 6's
/// was. Before the fix each of these probes ends the test process with SIGABRT, as the phone's app ended.
final class MicOpenCrashProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        AudioCapture.refuseTapsForProbe(0)
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("mic-crash-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 90)
    }

    override func tearDown() {
        AudioCapture.refuseTapsForProbe(0)
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    /// The input itself: a refused tap answers the open with `tapRefused`, naming AVFAudio's reason, and the process
    /// goes on; the next open (a fresh engine, as the session's retry makes) hears.
    func testARefusedTapIsAFailedOpenAndTheNextOpenHears() throws {
        AudioCapture.refuseTapsForProbe(1)
        let holder = AudioCapture.newHolder()
        let refused = AudioCapture(source: .file(room), holder: holder) { _ in }
        defer { refused.close() }   // a refusal that never came leaves no input running into later probes
        let first = try XCTUnwrap(open(refused), "the refused open never answered")
        guard case .failure(let error) = first else { return XCTFail("a refused tap opened the input") }
        XCTAssertTrue(AudioCapture.refused(error), "a refused tap failed as something else: \(error)")
        XCTAssertFalse(error.localizedDescription.contains("no reason given"),
                       "the failure does not carry AVFAudio's reason: \(error.localizedDescription)")

        let bytes = OSAllocatedUnfairLock(initialState: 0)
        let next = AudioCapture(source: .file(room), holder: holder) { pcm in
            bytes.withLock { $0 += pcm.count }
        }
        defer { next.close() }
        let second = try XCTUnwrap(open(next), "the next open never answered")
        guard case .success = second else { return XCTFail("the open after a refused tap failed: \(second)") }
        let end = Date().addingTimeInterval(5)
        while Date() < end, bytes.withLock({ $0 }) < 32_000 { Thread.sleep(forTimeInterval: 0.05) }
        XCTAssertGreaterThanOrEqual(bytes.withLock { $0 }, 32_000, "the open after a refused tap heard nothing")
    }

    /// Dec 6's case, a reopen of a recording session (there, likely the engine's configuration change; here the end
    /// of an interruption, the same close-and-open with the session kept): its tap is refused, and the input is back
    /// within seconds by the quick retry (0.5 s), not by the silence watch, which would try 6 s after the reopen and
    /// leave its mark ("the input did not open") among the reasons.
    @MainActor func testARefusedTapOnAReopenRecordsAgainInSeconds() throws {
        let (model, engine) = try recording()
        engine.haltInputForProbe()
        settle(0.8)
        let halted = Self.samples(of: engine)
        let opens = engine.inputOpenCount
        AudioCapture.refuseTapsForProbe(1)
        interruption(.began)
        XCTAssertTrue(wait(2) { !model.capturing }, "the control failed: an interruption left the screen saying it hears")
        interruption(.ended)
        XCTAssertTrue(wait(5.5) { model.capturing && Self.samples(of: engine) > halted + 8_000 },
                      "the input stayed deaf after a refused tap: \(engine.inputOpenCount - opens) opens, "
                      + "\(engine.reopenReasons)")
        XCTAssertGreaterThanOrEqual(engine.inputOpenCount - opens, 2, "the refused open was not the one that failed")
        XCTAssertFalse(engine.reopenReasons.contains("the input did not open"),
                       "the silence watch brought it back, not the quick retry: \(engine.reopenReasons)")
    }

    /// The first open of a session (Start) whose tap is refused: the session records within seconds.
    @MainActor func testARefusedTapAtStartRecordsWithinSeconds() throws {
        AudioCapture.refuseTapsForProbe(1)
        let model = AppModel(config: config())
        model.startSession()
        let engine = try XCTUnwrap(Recorders.shared.recording.first, "the control failed: no engine records")
        XCTAssertTrue(wait(6) { model.capturing && Self.samples(of: engine) > 16_000 },
                      "a session whose first tap was refused never recorded: \(engine.inputOpenCount) opens")
        XCTAssertGreaterThanOrEqual(engine.inputOpenCount, 2, "the first open was not refused")
    }

    /// *(Astra 1 on d13a1303)* A session ended earlier, still finishing with no input of its own open (the phone gone
    /// offline at its End), while the live session's reopen has its tap refused and keeps the audio session for its
    /// retry 0.5 s on: the earlier session's finish leaves that session active. Before, it let go of it (one flag for
    /// the whole process), and in the background the retry might not record again.
    @MainActor func testAnEarlierSessionsFinishLeavesTheSessionARefusedReopenKept() throws {
        let (model, engine) = try recording()
        // An engine with no input open: its End closes nothing and finishes at once, as an earlier session's finish.
        let earlier = SessionEngine(config: config(), realm: .personal, mode: .casual, model: nil)
        engine.haltInputForProbe()
        settle(0.8)
        let halted = Self.samples(of: engine)
        // (Astra on 12168ac1, item 2) The audio queue is held from before the reopen, so it runs the refused open, then
        // the earlier session's release, then the reading, all asked before the retry can be: a retry that opened
        // first would clear the keep and pass a broken check.
        let hold = DispatchSemaphore(value: 0)
        AudioCapture.lifecycle.async { hold.wait() }
        var held = true
        defer { if held { hold.signal() } }
        let opens = engine.inputOpenCount
        AudioCapture.refuseTapsForProbe(1)
        interruption(.ended)   // a reopen: its tap will be refused, and the session kept for the quick retry
        XCTAssertTrue(wait(2) { engine.inputOpenCount > opens }, "the control failed: no reopen was asked")
        earlier.end(then: {})
        let active = OSAllocatedUnfairLock<Bool?>(initialState: nil)
        AudioCapture.noteSessionForProbe { now in active.withLock { $0 = now } }
        hold.signal()
        held = false
        XCTAssertTrue(wait(3) { active.withLock { $0 } != nil }, "the audio queue never ran")
        XCTAssertEqual(AudioCapture.tapRefusalsLeftForProbe, 0, "the control failed: the reopen was not refused")
        XCTAssertEqual(active.withLock { $0 }, true,
                       "an earlier session's finish let go of the session the live one kept for its retry")
        XCTAssertTrue(wait(5.5) { model.capturing && Self.samples(of: engine) > halted + 8_000 },
                      "the input stayed deaf after a refused reopen: \(engine.reopenReasons)")
    }

    /// *(Astra 2 on d13a1303, main's own)* End while a reopen's replacement still waits to open (the audio system slow,
    /// its queue held here): the input it replaced closed keeping the session for it, and End leaves nothing active.
    /// Before, the replacement never ran, so nothing let the session go.
    @MainActor func testEndBeforeAReopensReplacementOpensLeavesNothingActive() throws {
        let (_, engine) = try recording()
        XCTAssertTrue(AudioCapture.sessionActiveForProbe, "the control failed: a recording session is not active")
        let hold = DispatchSemaphore(value: 0)
        AudioCapture.lifecycle.async { hold.wait() }   // nothing on the audio queue runs until End is in
        var held = true
        defer { if held { hold.signal() } }
        let opens = engine.inputOpenCount
        interruption(.ended)   // a reopen: the input closes keeping the session, its replacement waits behind it
        XCTAssertTrue(wait(2) { engine.inputOpenCount > opens }, "the control failed: no reopen was asked")
        engine.end(then: {})
        hold.signal()
        held = false
        XCTAssertFalse(AudioCapture.sessionActiveForProbe, "End left the audio session active for an input that never came")
    }

    // MARK: helpers

    /// Never the live server (LaunchConfig's default): a port nothing listens on.
    private func config() -> LaunchConfig {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.server = URL(string: "ws://127.0.0.1:9/ws")!
        config.input = .file(room)
        return config
    }

    /// A session on the tone, recording (the control), and its engine.
    @MainActor private func recording() throws -> (AppModel, SessionEngine) {
        let model = AppModel(config: config())
        model.startSession()
        let engine = try XCTUnwrap(Recorders.shared.recording.first, "the control failed: no engine records")
        XCTAssertTrue(wait(10) { Self.samples(of: engine) > 16_000 && model.capturing },
                      "the control failed: the session never recorded")
        return (model, engine)
    }

    /// Opens `capture` and waits for its answer (nil if none came in 10 s).
    private func open(_ capture: AudioCapture) -> Result<AudioCapture.Opened, Error>? {
        let answer = OSAllocatedUnfairLock<Result<AudioCapture.Opened, Error>?>(initialState: nil)
        let answered = expectation(description: "the open answered")
        capture.open { result in
            answer.withLock { $0 = result }
            answered.fulfill()
        }
        wait(for: [answered], timeout: 10)
        return answer.withLock { $0 }
    }

    private func interruption(_ type: AVAudioSession.InterruptionType) {
        NotificationCenter.default.post(name: AVAudioSession.interruptionNotification,
                                        object: AVAudioSession.sharedInstance(),
                                        userInfo: [AVAudioSessionInterruptionTypeKey: type.rawValue])
    }

    private static func endEveryRecorder() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
    }

    private static func samples(of engine: SessionEngine) -> Int {
        let audio = LocalSession.sessionsRoot.appendingPathComponent(LocalSession.pendingPrefix + engine.recordingKey)
            .appendingPathComponent("audio.pcm")
        let size = (try? FileManager.default.attributesOfItem(atPath: audio.path)[.size] as? NSNumber)?.intValue
        return (size ?? 0) / 2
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
