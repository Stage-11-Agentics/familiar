import AVFoundation
import SwiftUI
import XCTest

/// W17 One phone (Dec 3): with FAMILIAR_ONE_PHONE on, the server refuses a start while another phone records
/// (`phone_busy`, its words naming that phone). The live screen shows those words in a strip at the stage's foot, over
/// any card in view (`session.phone_busy`), whichever session is on screen; the recording goes on on the phone and the
/// start is tried again on each new link, so nothing is lost; once a later start is answered, the strip goes and
/// everything recorded meanwhile is sent from its first sample. An ended session's start says `ended` (the review of
/// 4ccb68f: such an upload is never refused, and never ends the other phone).
final class W17OnePhoneProbes: XCTestCase {
    private var room: URL!
    private let words = "Your Pixel is recording. End it there first."

    override func setUpWithError() throws {
        try super.setUpWithError()
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w17-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 60)
    }

    override func tearDown() {
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    private func config(server: URL) -> LaunchConfig {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.server = server
        config.input = .file(room)
        return config
    }

    private func refuse(_ server: FakeServer, _ id: String) {
        server.send(#"{"type":"error","code":"phone_busy","message":"\#(words)","#
                    + #""phone":{"id":"pixel-1","name":"Pixel"},"session_id":"w17-other"}"#, to: id)
    }

    @MainActor func testARefusedStartShowsWhoRecordsOverACardKeepsRecordingAndClearsOnceAnswered() throws {
        try Self.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && model.capturing }, "the session never started")
        let id = server.hellos[0]
        let window = Self.host(model)
        defer { window.isHidden = true }
        let root = try XCTUnwrap(window.rootViewController?.view)
        model.received(try JSONSerialization.data(withJSONObject: [
            "type": "card", "id": "c1", "kind": "fact", "text": "The first cut is at noon.",
            "emitted_at": Clock.stamp()]))
        model.feedMovedAt = nil
        XCTAssertEqual(model.surfaced, "c1", "the control failed: no card in view")
        XCTAssertNil(Self.element("session.phone_busy", in: root), "a strip before any refusal")

        refuse(server, id)
        XCTAssertTrue(wait(5) { Self.element("session.phone_busy", in: root) != nil },
                      "the refusal's words are not on the screen with a card in view")
        let strip = try XCTUnwrap(Self.element("session.phone_busy", in: root))
        XCTAssertEqual(strip.accessibilityLabel, words)
        XCTAssertTrue(window.bounds.contains(strip.accessibilityFrame), "the strip is off the screen")
        XCTAssertGreaterThan(strip.accessibilityFrame.minY, window.bounds.height / 2, "the strip is not at the foot")
        XCTAssertEqual(model.surfaced, "c1")
        server.drop(id)                                                  // the server closes a refused start's link
        XCTAssertTrue(wait(10) { server.hellos.count == 2 }, "the start was not tried again on a new link")
        XCTAssertEqual(server.hellos[1], id, "the start was tried again under another start_id")
        XCTAssertEqual(server.greetings[1]["type"] as? String, "start")
        XCTAssertNil(server.greetings[1]["ended"], "a recording's start said ended")
        settle(2)
        XCTAssertEqual(model.screen, .live, "a refused start left the live screen")
        XCTAssertTrue(model.capturing, "a refused start stopped the recording")
        XCTAssertNotNil(Self.element("session.phone_busy", in: root), "the words went before any start was answered")

        server.acking = true                                             // the other phone ended: this start is answered
        server.name(id, as: "w17-mine")
        server.status(id)
        XCTAssertTrue(wait(10) { model.link == .live }, "the answered start never went live")
        XCTAssertTrue(wait(3) { Self.element("session.phone_busy", in: root) == nil },
                      "the refusal's words stayed after a start was answered")
        XCTAssertNil(model.phoneBusyWords)
        XCTAssertTrue(wait(10) { Self.sent(server.heard(id)) >= 3 * 16_000 },
                      "what was recorded while refused was not sent: \(Self.sent(server.heard(id))) samples")
        XCTAssertEqual(server.heard(id).first { $0.type == "audio" }?.sample, 0, "the audio did not go from its start")
    }

    /// Astra's End then Start: the refused session ends; its start goes again saying `ended`, and the next session's
    /// start waits behind it. The refusal of the new one shows on the screen, which is the new one's.
    @MainActor func testAfterEndThenStartTheEndedOneSaysEndedAndTheNewOnesRefusalShows() throws {
        try Self.enableAccessibility()
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && model.capturing }, "the session never started")
        let first = server.hellos[0]
        let window = Self.host(model)
        defer { window.isHidden = true }
        let root = try XCTUnwrap(window.rootViewController?.view)
        refuse(server, first)
        XCTAssertTrue(wait(5) { Self.element("session.phone_busy", in: root) != nil }, "the refusal never showed")

        model.endSession()
        XCTAssertTrue(wait(5) { !model.ending || model.screen != .live }, "End never left the session")
        model.startSession()
        XCTAssertTrue(wait(5) { model.screen == .live && model.capturing }, "the second Start never recorded")
        XCTAssertNil(Self.element("session.phone_busy", in: root), "the ended session's refusal stayed on the new one")
        server.drop(first)
        XCTAssertTrue(wait(10) { server.greetings.filter { $0["start_id"] as? String == first }.count >= 2 },
                      "the ended session's start never went again")
        let again = try XCTUnwrap(server.greetings.last { $0["start_id"] as? String == first })
        XCTAssertEqual(again["ended"] as? Bool, true, "the ended session's start does not say ended: \(again)")
        XCTAssertFalse(server.hellos.contains { $0 != first }, "the second start went before the first was named")

        server.acking = true
        server.name(first, as: "w17-ended")                             // never refused: the line moves on
        server.status(first)
        XCTAssertTrue(wait(10) { server.hellos.contains { $0 != first } }, "the second start never went")
        let second = try XCTUnwrap(server.hellos.first { $0 != first })
        XCTAssertNil(server.greetings.last { $0["start_id"] as? String == second }?["ended"],
                     "a recording's start said ended")
        refuse(server, second)
        XCTAssertTrue(wait(5) { Self.element("session.phone_busy", in: root) != nil },
                      "the new session's refusal is not on its screen")
        XCTAssertEqual(Self.element("session.phone_busy", in: root)?.accessibilityLabel, words)
        server.drop(second)
        XCTAssertTrue(wait(10) { server.hellos.filter { $0 == second }.count >= 2 }, "the new start was not tried again")
        XCTAssertNotNil(Self.element("session.phone_busy", in: root), "the words went before the start was answered")
        server.name(second, as: "w17-mine")
        server.status(second)
        XCTAssertTrue(wait(5) { Self.element("session.phone_busy", in: root) == nil },
                      "the refusal's words stayed after the start was answered")
        XCTAssertTrue(model.capturing && model.screen == .live)
    }

    /// *(w13)* The app's root as FamiliarApp.swift draws it, on an iPhone 17 Pro's 402 x 874.
    @MainActor private static func host(_ model: AppModel) -> UIWindow {
        let root = ZStack {
            Theme.surface.ignoresSafeArea()
            LiveView(model: model)
        }
        .foregroundStyle(Theme.text)
        .monospacedDigit()
        .environment(\.still, true)
        let controller = UIHostingController(rootView: root)
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 402, height: 874))
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        controller.view.layoutIfNeeded()
        return window
    }

    /// SwiftUI builds its accessibility tree in a hostless bundle only with automation accessibility on.
    private static func enableAccessibility() throws {
        guard let lib = dlopen("/usr/lib/libAccessibility.dylib", RTLD_NOW),
              let set = dlsym(lib, "_AXSSetAutomationEnabled") else { throw XCTSkip("no libAccessibility") }
        typealias Setter = @convention(c) (Int32) -> Void
        unsafeBitCast(set, to: Setter.self)(1)
    }

    private static func element(_ id: String, in root: NSObject) -> NSObject? {
        if root.responds(to: Selector(("accessibilityIdentifier"))),
           root.value(forKey: "accessibilityIdentifier") as? String == id { return root }
        var kids = (root.accessibilityElements as? [NSObject]) ?? []
        if let view = root as? UIView { kids += view.subviews }
        for kid in kids { if let found = element(id, in: kid) { return found } }
        return nil
    }

    /// Samples sent in audio frames, counted from sample 0 without a gap.
    private static func sent(_ heard: [FakeServer.Heard]) -> Int {
        var next: UInt64 = 0
        for frame in heard where frame.type == "audio" && frame.sample <= next {
            next = max(next, frame.sample + UInt64(frame.count))
        }
        return Int(next)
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

    /// A 440 Hz tone, 16 kHz mono, as a WAV file.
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
        for i in 0..<Int(frames) { samples[i] = 0.2 * sinf(2 * .pi * 440 * Float(i) / 16_000) }
        try file.write(from: buffer)
    }
}
