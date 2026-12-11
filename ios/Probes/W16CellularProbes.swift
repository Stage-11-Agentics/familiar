import AVFoundation
import SwiftUI
import UIKit
import XCTest

/// *(w16)* Dec 3, 10:14:50, on cellular: the phone's input stopped and nothing opened it again; the screen said it was
/// recording, each reconnect had nothing to send, and with no audio running iOS suspended the app in the background.
/// The audio system stops an input without closing it; `haltInputForProbe` stands in for that here. An input that
/// goes silent is opened again; an interruption says NOT HEARING and holds the input until it ends; the app coming to
/// the front opens a silent input again.
final class W16InputProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w16-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 90)
    }

    override func tearDown() {
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    /// Never the live server (LaunchConfig's default): a port nothing listens on, unless a FakeServer is given.
    private func config(server: URL = URL(string: "ws://127.0.0.1:9/ws")!) -> LaunchConfig {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.server = server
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

    /// Halts the input and proves it: the recording stops growing.
    @MainActor private func halt(_ engine: SessionEngine) -> Int {
        engine.haltInputForProbe()
        settle(0.8)
        let halted = Self.samples(of: engine)
        settle(0.8)
        XCTAssertEqual(Self.samples(of: engine), halted, "the control failed: the halted input still delivers")
        return Self.samples(of: engine)
    }

    private func interruption(_ type: AVAudioSession.InterruptionType) {
        NotificationCenter.default.post(name: AVAudioSession.interruptionNotification,
                                        object: AVAudioSession.sharedInstance(),
                                        userInfo: [AVAudioSessionInterruptionTypeKey: type.rawValue])
    }

    @MainActor func testAnInputThatGoesSilentIsOpenedAgain() throws {
        let (model, engine) = try recording()
        let opens = engine.inputOpenCount
        let halted = halt(engine)
        XCTAssertTrue(wait(SessionEngine.inputSilentAfter + 4) { engine.inputOpenCount > opens },
                      "an input silent for \(SessionEngine.inputSilentAfter) s was never opened again")
        XCTAssertTrue(wait(5) { Self.samples(of: engine) > halted + 16_000 }, "the reopened input recorded nothing")
        XCTAssertTrue(model.capturing, "the screen does not say it hears after the input came back")
    }

    @MainActor func testAnInterruptionSaysNotHearingAndItsEndOpensTheInput() throws {
        let (model, engine) = try recording()
        let halted = halt(engine)
        interruption(.began)
        XCTAssertTrue(wait(2) { !model.capturing }, "an interruption left the screen saying it hears")
        let opens = engine.inputOpenCount
        interruption(.ended)
        XCTAssertTrue(wait(3) { engine.inputOpenCount > opens && model.capturing },
                      "the interruption's end did not open the input again")
        XCTAssertEqual(engine.reopenReasons.first, "the interruption ended", "\(engine.reopenReasons)")
        XCTAssertTrue(wait(5) { Self.samples(of: engine) > halted + 16_000 }, "the reopened input recorded nothing")
    }

    /// (Merge review of d73dabc, C3) An interruption whose end never comes (iOS promises none): the watch stays armed
    /// and opens the input again, and the screen hears.
    @MainActor func testAnInterruptionWithNoEndStillComesBack() throws {
        let (model, engine) = try recording()
        let halted = halt(engine)
        interruption(.began)
        XCTAssertTrue(wait(2) { !model.capturing }, "an interruption left the screen saying it hears")
        XCTAssertTrue(wait(SessionEngine.inputSilentAfter + 5) {
            model.capturing && Self.samples(of: engine) > halted + 16_000
        }, "an interruption with no end left the input deaf: \(engine.reopenReasons)")
        XCTAssertTrue(engine.reopenReasons.contains { $0.hasPrefix("no audio from the input") }, "\(engine.reopenReasons)")
    }

    /// (C3) A began while the input still delivers: its next chunk says it hears; nothing is reopened.
    @MainActor func testABeganWhileTheInputDeliversClearsWithItsNextChunk() throws {
        let (model, engine) = try recording()
        let before = Self.samples(of: engine)
        interruption(.began)
        settle(1.5)
        XCTAssertTrue(model.capturing, "a began whose input still delivers left NOT HEARING")
        XCTAssertGreaterThan(Self.samples(of: engine), before + 16_000, "the input stopped delivering")
        XCTAssertEqual(engine.reopenReasons, [], "an input that delivers was reopened")
    }

    /// (C1) The ended session's BEHIND never shows on the next one: End clears it, and so does a Start.
    @MainActor func testBehindDoesNotOutliveItsSession() throws {
        let (model, _) = try recording()
        model.noteBehind(23)
        model.link = .live
        XCTAssertEqual(StateBand.word(model).0, "23 S BEHIND", "the control failed")
        model.endSession()
        XCTAssertTrue(wait(2) { model.screen == .start }, "End never showed the start screen")
        XCTAssertEqual(model.behind, 0, "End left the session's BEHIND")
        XCTAssertFalse(model.behindShown, "End left the session's BEHIND")
        model.noteBehind(23)   // as a server's end or a `stopped` could leave it
        model.startSession()
        XCTAssertEqual(model.behind, 0, "a Start kept the last session's BEHIND")
        XCTAssertFalse(model.behindShown)
        model.link = .live
        model.captureChanged(true, input: "file")
        XCTAssertEqual(StateBand.word(model).0, "RECORDING")
    }

    @MainActor func testTheAppComingToTheFrontOpensASilentInput() throws {
        let (model, engine) = try recording()
        let halted = halt(engine)
        interruption(.began)                     // an interruption whose end never came
        XCTAssertTrue(wait(2) { !model.capturing })
        let opens = engine.inputOpenCount
        NotificationCenter.default.post(name: UIApplication.willEnterForegroundNotification, object: nil)
        XCTAssertTrue(wait(3) { engine.inputOpenCount > opens && model.capturing },
                      "the app came to the front and its silent input stayed closed")
        XCTAssertTrue(wait(5) { Self.samples(of: engine) > halted + 16_000 }, "the reopened input recorded nothing")
    }

    /// (C2) A frame the server cannot read (`error` with `audio`): resending the same Opus bytes would be refused every
    /// round, so the session sends PCM from then on, on a new link whose hello asks for none.
    @MainActor func testARefusedOpusFrameSendsPCMFromThen() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        let startID = server.hellos[0]
        XCTAssertEqual(server.greetings.first?["codec"] as? String, "opus", "the control failed: no Opus asked for")
        server.send(#"{"type":"started","session_id":"w16-refused","next_sample":0,"codec":"opus"}"#, to: startID)
        server.status(startID)
        XCTAssertTrue(wait(10) { server.heard(startID).contains { $0.type == "audio" } }, "no audio on the Opus link")
        server.send(#"{"type":"error","code":"bad_message","message":"an Opus frame decoded short","audio":true}"#,
                    to: startID)
        XCTAssertTrue(wait(10) { server.greetings.count >= 2 }, "the phone never tried a new link")
        let again = server.greetings[1]
        XCTAssertEqual(again["type"] as? String, "resume")
        XCTAssertNil(again["codec"], "the new link still asked for Opus")
        server.send(#"{"type":"resumed","session_id":"w16-refused","next_sample":0}"#, to: "w16-refused")
        server.status("w16-refused")
        XCTAssertTrue(wait(10) {
            let frames = server.heard("w16-refused").filter { $0.type == "audio" }
            return frames.count >= 3 && frames.first?.sample == 0
                && zip(frames, frames.dropFirst()).prefix(2).allSatisfy { $0.sample + UInt64($0.count) == $1.sample }
        }, "the new link's audio is not PCM from sample 0: \(server.heard("w16-refused").prefix(4))")
        _ = model
    }

    /// (Verify of ac48901, F1) An interruption whose reopens all fail, as while a call holds the input: the watch
    /// tries on its backoff (3, then 6, then 12 s), never the quick retry's every 5 s (about 360 tries in a 30-minute
    /// call, a "did not start" each time). A missing room file stands in for the held input: every open fails.
    @MainActor func testAnInterruptionWhoseReopensFailIsTriedOnTheBackoff() throws {
        let (model, engine) = try recording()
        _ = halt(engine)
        try FileManager.default.removeItem(at: room)
        interruption(.began)
        XCTAssertTrue(wait(2) { !model.capturing }, "an interruption left the screen saying it hears")
        let opens = engine.inputOpenCount
        settle(14)
        let tried = engine.inputOpenCount - opens
        XCTAssertTrue((1...3).contains(tried), "\(tried) opens in 14 s of an interruption: \(engine.reopenReasons)")
        XCTAssertTrue(engine.reopenReasons.contains("the input did not open"), "\(engine.reopenReasons)")
        XCTAssertFalse(model.capturing)
    }

    /// (F1's other side) An interruption's end whose first reopen fails, as when a call's audio is not free yet: the
    /// input is back within seconds (quick tries, and the backoff built up during the interruption starts again),
    /// not at the watch's next 12 or 48 s.
    @MainActor func testAnInterruptionsEndWhoseFirstReopenFailsComesBackInSeconds() throws {
        let (model, engine) = try recording()
        let halted = halt(engine)
        try FileManager.default.removeItem(at: room)
        interruption(.began)
        XCTAssertTrue(wait(2) { !model.capturing }, "an interruption left the screen saying it hears")
        settle(8)                                   // the watch has tried twice, and waits 12 s for the next
        interruption(.ended)                        // its reopen fails: the input is still held
        settle(0.3)
        try Self.writeTone(room, seconds: 90)       // and now it is free
        XCTAssertTrue(wait(4) { model.capturing && Self.samples(of: engine) > halted + 8_000 },
                      "the input stayed deaf after the interruption ended: \(engine.reopenReasons)")
    }

    /// (Verify of 148bf5b, C2-1) A first open that fails while interrupted (a call starting as he taps Start): no chunk
    /// and no reopen to count from, so the watch counts from the began, and the input comes back once it is free.
    @MainActor func testAFirstOpenThatFailsWhileInterruptedIsTriedAgain() throws {
        try FileManager.default.removeItem(at: room)   // every open fails until the tone is written again
        let model = AppModel(config: config())
        model.startSession()
        let engine = try XCTUnwrap(Recorders.shared.recording.first, "the control failed: no engine records")
        XCTAssertTrue(wait(3) { engine.inputOpenCount >= 1 }, "the first open never ran")
        interruption(.began)
        settle(1.5)
        XCTAssertEqual(Self.samples(of: engine), 0, "the control failed: a missing file recorded")
        try Self.writeTone(room, seconds: 90)          // the input is free now
        XCTAssertTrue(wait(15) { model.capturing && Self.samples(of: engine) > 16_000 },
                      "a first open that failed during an interruption was never tried again: "
                      + "\(engine.inputOpenCount) opens, \(engine.reopenReasons)")
    }

    /// (Verify of ac48901, F4) A chunk captured before the began and reaching the engine after it is no news of the
    /// input: NOT HEARING holds; a chunk captured after the began ends it.
    @MainActor func testAChunkFromBeforeTheBeganLeavesNotHearing() throws {
        let (model, engine) = try recording()
        _ = halt(engine)
        let before = Date()
        interruption(.began)
        XCTAssertTrue(wait(2) { !model.capturing }, "an interruption left the screen saying it hears")
        engine.chunkForProbe(capturedAt: before.addingTimeInterval(-0.1))
        settle(0.4)
        XCTAssertFalse(model.capturing, "a chunk captured before the interruption said it hears")
        engine.chunkForProbe(capturedAt: Date())
        XCTAssertTrue(wait(1) { model.capturing }, "a chunk captured after the interruption did not say it hears")
    }

    /// *(T4, the code audit of Dec 3)* The dead man: the input's audio sets its notification, at most once every
    /// `DeadMan.every` and off the record too, and End takes it away; a chunk after End sets nothing.
    @MainActor func testTheDeadManMovesOnWithTheInputAndGoesAtEnd() throws {
        let alerts = FakeAlerts()
        let model = AppModel(config: config())
        model.alerts = alerts
        model.startSession()
        let engine = try XCTUnwrap(Recorders.shared.recording.first, "the control failed: no engine records")
        XCTAssertTrue(wait(10) { Self.samples(of: engine) > 16_000 && model.capturing },
                      "the control failed: the session never recorded")
        XCTAssertTrue(wait(2) { alerts.deadManArms >= 1 }, "the input's audio never set the dead man")
        let armed = alerts.deadManArms
        settle(1.5)
        XCTAssertEqual(alerts.deadManArms, armed, "the dead man was set again within \(DeadMan.every) s")
        model.toggleRecord()
        XCTAssertFalse(model.onRecord, "the control failed: still on the record")
        engine.chunkForProbe(capturedAt: Date().addingTimeInterval(DeadMan.every + 1))
        XCTAssertTrue(wait(2) { alerts.deadManArms > armed },
                      "a chunk off the record \(DeadMan.every) s on did not set the dead man again")
        let disarmed = alerts.deadManDisarms
        model.endSession()
        XCTAssertTrue(wait(2) { model.screen == .start }, "End never showed the start screen")
        XCTAssertGreaterThan(alerts.deadManDisarms, disarmed, "End left the dead man set")
        let arms = alerts.deadManArms
        engine.chunkForProbe(capturedAt: Date().addingTimeInterval(3 * DeadMan.every))
        settle(0.5)
        XCTAssertEqual(alerts.deadManArms, arms, "a chunk after End set the dead man")
    }

    // MARK: helpers (as W12OneSessionProbes')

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

/// *(w16)* The audio on a slow link: each frame's Opus (`OpusFrames`), and the state line's `12 S BEHIND`. Renders the
/// live screen behind by 12 s and by 1:17 to `/tmp/familiar-shots/w16-behind-*.png` on the machine running the
/// simulator. Run: `ios/probe.py W16CellularProbes` on Atlas.
@MainActor
final class W16CellularProbes: XCTestCase {
    private func tone(_ samples: Int) -> Data {
        var out = Data(capacity: samples * 2)
        for i in 0..<samples {
            var s = Int16(6000 * sin(2 * Double.pi * 220 * Double(i) / 16000)).littleEndian
            withUnsafeBytes(of: &s) { out.append(contentsOf: $0) }
        }
        return out
    }

    private func read<T: FixedWidthInteger>(_ data: Data, _ at: Int, as: T.Type) -> T {
        data.subdata(in: at..<(at + MemoryLayout<T>.size)).reduce(T(0)) { $0 << 8 | T($1) }
    }

    /// The frame body as PROTOCOL.md has it: samples, skip, then whole packets covering samples + skip.
    func testEachFrameIsWholeOpus() throws {
        let opus = try XCTUnwrap(OpusFrames(), "this simulator has no Opus encoder")
        XCTAssertGreaterThan(opus.skip, 0)
        XCTAssertLessThanOrEqual(opus.skip, 1_600)
        for samples in [1, 1_365, 3_200, 16_000] {
            let pcm = tone(samples)
            let body = try XCTUnwrap(opus.body(pcm), "\(samples) samples did not encode")
            XCTAssertEqual(read(body, 0, as: UInt32.self), UInt32(samples))
            XCTAssertEqual(read(body, 4, as: UInt16.self), opus.skip)
            var at = 6
            var packets = 0
            while at < body.count {
                let n = Int(read(body, at, as: UInt16.self))
                XCTAssertGreaterThan(n, 0)
                at += 2 + n
                packets += 1
            }
            XCTAssertEqual(at, body.count, "the last packet runs past the frame")
            let need = (samples + Int(opus.skip) + 319) / 320
            XCTAssertGreaterThanOrEqual(packets, need, "\(samples) samples: \(packets) packets, under \(need)")
            XCTAssertLessThanOrEqual(packets, need + 1)
            if samples >= 3_200 { XCTAssertLessThan(body.count, pcm.count / 5) }
        }
        // A fresh encoder each frame: the same samples give the same bytes, whatever went before.
        let a = try XCTUnwrap(opus.body(tone(3_200)))
        _ = opus.body(tone(16_000))
        XCTAssertEqual(opus.body(tone(3_200)), a)
        XCTAssertNil(opus.body(Data()))
    }

    private func live(_ configure: (AppModel) -> Void) -> AppModel {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let model = AppModel(config: config)
        model.screen = .live
        model.link = .live
        model.capturing = true
        model.startedAt = Date().addingTimeInterval(-600)
        configure(model)
        return model
    }

    func testTheStateLineSaysHowFarBehind() {
        XCTAssertEqual(StateBand.word(live { $0.noteBehind(4) }).0, "RECORDING")
        XCTAssertEqual(StateBand.word(live { $0.noteBehind(5) }).0, "5 S BEHIND")
        XCTAssertEqual(StateBand.word(live { $0.noteBehind(5) }).1, true)
        XCTAssertEqual(StateBand.word(live { $0.noteBehind(77) }).0, "1:17 BEHIND")
        XCTAssertEqual(StateBand.word(live { $0.noteBehind(599) }).0, "9:59 BEHIND")
        // (W12 Settings' check) From ten minutes, whole minutes: never wider than NOT HEARING, so never shrunk.
        XCTAssertEqual(StateBand.word(live { $0.noteBehind(600) }).0, "10 M BEHIND")
        XCTAssertEqual(StateBand.word(live { $0.noteBehind(2_717) }).0, "45 M BEHIND")
        for s in [5, 59, 60, 599, 600, 5_999] {
            XCTAssertLessThanOrEqual(StateBand.behindWord(s).count, "NOT HEARING".count, "\(s) s is wider")
        }
        // The link's own words come first: it is down, not slow.
        XCTAssertEqual(StateBand.word(live { $0.noteBehind(30); $0.link = .reconnecting }).0, "HOLDING")
        XCTAssertEqual(StateBand.word(live { $0.noteBehind(30); $0.onRecord = false }).0, "PAUSED")
        XCTAssertEqual(StateBand.word(live { $0.noteBehind(30); $0.capturing = false }).0, "NOT HEARING")
    }

    /// (W12 Settings' check) A link hovering about 5 s never swaps RECORDING and `5 S BEHIND`: once shown, the word
    /// stays until the server is caught up (1 s or less), then goes. VoiceOver hears it in `record.state`'s label.
    func testTheWordHoldsUntilCaughtUp() {
        let model = live { _ in }
        var seen: [String] = []
        for s in [3, 4, 5, 4, 5, 4, 3, 2, 2, 1, 2, 4, 5] {
            model.noteBehind(s)
            seen.append(StateBand.word(model).0)
        }
        XCTAssertEqual(seen, ["RECORDING", "RECORDING", "5 S BEHIND", "4 S BEHIND", "5 S BEHIND", "4 S BEHIND",
                              "3 S BEHIND", "2 S BEHIND", "2 S BEHIND", "RECORDING", "RECORDING", "RECORDING",
                              "5 S BEHIND"])
        model.noteBehind(12)
        XCTAssertEqual(StateBand.spoken(model), "On the record, the server 12 seconds behind")
        model.noteBehind(0)
        XCTAssertEqual(StateBand.spoken(model), "On the record")
    }

    func testShots() throws {
        let out = URL(fileURLWithPath: "/tmp/familiar-shots")
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        for (name, behind) in [("w16-behind-12s", 12), ("w16-behind-77s", 77), ("w16-behind-10m", 640),
                               ("w16-caught-up", 1)] {
            let model = live { $0.noteBehind(behind) }
            let size = CGSize(width: 402, height: 778)
            let controller = UIHostingController(rootView: AnyView(
                ZStack { Theme.surface.ignoresSafeArea(); LiveView(model: model) }
                    .foregroundStyle(Theme.text).monospacedDigit().environment(\.still, true)
                    .preferredColorScheme(.dark)))
            controller.safeAreaRegions = []
            let window = UIWindow(frame: CGRect(origin: .zero, size: size))
            window.overrideUserInterfaceStyle = .dark
            window.rootViewController = controller
            window.makeKeyAndVisible()
            controller.view.frame = window.bounds
            RunLoop.current.run(until: Date().addingTimeInterval(0.6))
            controller.view.layoutIfNeeded()
            let format = UIGraphicsImageRendererFormat()
            format.scale = 3
            let image = UIGraphicsImageRenderer(bounds: window.bounds, format: format).image { context in
                UIColor(Theme.surface).setFill()
                context.fill(window.bounds)
                controller.view.layer.render(in: context.cgContext)
            }
            try XCTUnwrap(image.pngData()).write(to: out.appendingPathComponent("\(name).png"))
            window.isHidden = true
        }
    }
}
