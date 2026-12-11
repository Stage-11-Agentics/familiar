import AVFoundation
import Foundation
import Network
import UIKit
import XCTest

/// W16 Phone Words (Dec 3): the phone's own final lines go to the server as `words`, ahead of the audio still to send
/// (on cellular the audio ran a minute behind the room, and every card waited for it). The words come from a fake
/// relay here (the simulator has no speech model): one final result, sent as soon as the run connects.
final class W16WordsProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        Self.endEveryRecorder()
        Self.wordsOnInTheMenu()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w16-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 60)
    }

    override func tearDown() {
        SessionEngine.wordsResend = 60
        SessionEngine.wordsRetry = 30
        SessionEngine.wordsQuiet = 300
        Self.wordsOnInTheMenu()
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    /// The Menu's Words as you speak back to on (kept in UserDefaults, so a probe that turned it off leaves no trace).
    /// XCTest runs setUp and tearDown on the main thread.
    private static func wordsOnInTheMenu() {
        MainActor.assumeIsolated { UserDefaults.standard.removeObject(forKey: Settings.keys.words) }
    }

    private func config(server: URL, relay: FakeRelay) -> LaunchConfig {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .relay("127.0.0.1:\(relay.port)")
        config.server = server
        config.input = .file(room)
        return config
    }

    /// A final line heard while the link waits goes first once the server lets things go, ahead of the audio recorded
    /// before it; with its span on the session's clock, a ref, and when it was said.
    @MainActor func testAFinalLineGoesAsWordsAheadOfTheAudio() throws {
        let server = try FakeServer()
        defer { server.close() }
        let relay = try FakeRelay(final: " hey there probe", start: 0.2, end: 1.1)
        defer { relay.close() }
        let model = AppModel(config: config(server: server.url, relay: relay))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && model.capturing }, "the session never started")
        XCTAssertTrue(wait(10) { relay.connected }, "the words run never reached the relay")
        settle(1.5)                                       // audio waits to go: the server has said nothing yet
        let id = server.hellos[0]
        server.name(id, as: "w16-words")
        server.status(id)
        XCTAssertTrue(wait(10) { server.heard(id).contains { $0.type == "words" } }, "the line never went as words")
        let heard = server.heard(id)
        let at = try XCTUnwrap(heard.firstIndex { $0.type == "words" })
        XCTAssertEqual(heard[at].text, "hey there probe")
        let before = heard[..<at].filter { $0.type == "audio" }.reduce(0) { $0 + $1.count }
        XCTAssertEqual(before, 0, "the line went after \(before) samples of audio, not ahead of them")
        let sent = try XCTUnwrap(server.messages(id).first { $0["type"] as? String == "words" })
        XCTAssertEqual(sent["audio_start"] as? Double, 0.2)
        XCTAssertEqual(sent["audio_end"] as? Double, 1.1)
        let ref = try XCTUnwrap(sent["ref"] as? String)
        XCTAssertNotNil(ref.range(of: "^[A-Za-z0-9_-]{1,64}$", options: .regularExpression), ref)
        XCTAssertNotNil(Clock.parse(sent["said_at"] as? String ?? ""), "said_at is no time")
    }

    /// A link that drops may lose the line in it: the line goes again on the next link with the same ref (the server
    /// takes it once).
    @MainActor func testALineSentJustBeforeADropGoesAgainWithItsRef() throws {
        let server = try FakeServer()
        defer { server.close() }
        let relay = try FakeRelay(final: " said once", start: 0.3, end: 0.9)
        defer { relay.close() }
        let model = AppModel(config: config(server: server.url, relay: relay))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && relay.connected }, "the session never started")
        let id = server.hellos[0]
        server.name(id, as: "w16-again")
        server.status(id)
        XCTAssertTrue(wait(10) { server.heard(id).contains { $0.type == "words" } }, "the line never went")
        server.drop(id)
        XCTAssertTrue(wait(15) { server.greetings.count == 2 }, "the app never said hello again after a lost link")
        XCTAssertEqual(server.greetings[1]["type"] as? String, "resume")
        let again = "w16-again"                           // a resume's hello names the session
        server.send(#"{"type":"resumed","session_id":"w16-again","next_sample":0,"paused_spans":[]}"#, to: again)
        server.status(again)
        XCTAssertTrue(wait(10) { server.heard(again).contains { $0.type == "words" } }, "the line did not go again")
        let refs = (server.messages(id) + server.messages(again)).filter { $0["type"] as? String == "words" }
            .compactMap { $0["ref"] as? String }
        XCTAssertEqual(Set(refs).count, 1, "one line, one ref: \(refs)")
        XCTAssertGreaterThanOrEqual(refs.count, 2)
    }

    /// A run that failed (here its relay closed on it) starts again when the app comes back to the foreground: the
    /// run now goes on in the background, where the system may refuse it, and this is where it recovers.
    @MainActor func testARunThatFailedStartsAgainOnReturn() throws {
        let server = try FakeServer()
        defer { server.close() }
        let relay = try FakeRelay(final: " back again", start: 0.2, end: 0.8, refuseFirst: true)
        defer { relay.close() }
        let model = AppModel(config: config(server: server.url, relay: relay))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && relay.connects == 1 }, "the run never reached the relay")
        settle(1.5)
        XCTAssertEqual(relay.connects, 1, "the control failed: a failed run started again by itself")
        NotificationCenter.default.post(name: UIApplication.willEnterForegroundNotification, object: nil)
        XCTAssertTrue(wait(10) { relay.connects == 2 }, "the failed run did not start again on return")
        let id = server.hellos[0]
        server.name(id, as: "w16-return")
        server.status(id)
        XCTAssertTrue(wait(10) { server.heard(id).contains { $0.type == "words" } }, "the new run's line never went")
    }

    /// A1 (the review of 8cdeea6): the resend window runs from when a line went, not when it was heard. A line that
    /// waited past the window for a link goes, the link drops at once, and it goes again on the next.
    @MainActor func testALineThatWaitedPastTheWindowStillGoesAgainAfterADrop() throws {
        SessionEngine.wordsResend = 6
        let server = try FakeServer()
        defer { server.close() }
        let relay = try FakeRelay(final: " waited long", start: 0.2, end: 0.9)
        defer { relay.close() }
        let model = AppModel(config: config(server: server.url, relay: relay))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && relay.connected }, "the session never started")
        let id = server.hellos[0]
        server.name(id, as: "w16-waited")
        settle(7)                                         // the line waits past the window for the link's status
        server.status(id)
        XCTAssertTrue(wait(10) { server.heard(id).contains { $0.type == "words" } }, "the line never went")
        server.drop(id)
        XCTAssertTrue(wait(15) { server.greetings.count == 2 }, "the app never said hello again after a lost link")
        server.send(#"{"type":"resumed","session_id":"w16-waited","next_sample":0,"paused_spans":[]}"#,
                    to: "w16-waited")
        server.status("w16-waited")
        XCTAssertTrue(wait(10) { server.heard("w16-waited").contains { $0.type == "words" } },
                      "a line that waited past the window was not sent again after the drop")
    }

    /// A3: a span the server says was off the record (a viewer's pause the phone missed) leaves the recording, and the
    /// lines not yet sent go with it: none of them reaches the server.
    @MainActor func testALineFromASpanCutOffTheRecordNeverGoes() throws {
        let server = try FakeServer()
        defer { server.close() }
        let relay = try FakeRelay(final: " said while paused", start: 0.2, end: 0.9)
        defer { relay.close() }
        let model = AppModel(config: config(server: server.url, relay: relay))
        let began = Date().addingTimeInterval(-1)
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && relay.connected }, "the session never started")
        let id = server.hellos[0]
        server.name(id, as: "w16-cut")
        settle(1.5)                                       // the line is queued: no status yet
        server.drop(id)
        XCTAssertTrue(wait(15) { server.greetings.count == 2 }, "the app never said hello again after a lost link")
        let spans = #"[{"from":"\#(Clock.stamp(began))","to":"\#(Clock.stamp(Date()))"}]"#
        server.send(#"{"type":"resumed","session_id":"w16-cut","next_sample":0,"paused_spans":\#(spans)}"#,
                    to: "w16-cut")
        server.status("w16-cut")
        XCTAssertTrue(wait(10) { server.heard("w16-cut").contains { $0.type == "audio" } },
                      "the control failed: nothing went on the new link")
        settle(1.5)
        XCTAssertFalse((server.heard(id) + server.heard("w16-cut")).contains { $0.type == "words" },
                       "a line from a span cut off the record went to the server")
    }

    /// A3: a run stopped (off the record) sends nothing after: a final its relay sends then never reaches the server.
    @MainActor func testAStoppedRunSendsNothingAfter() throws {
        let server = try FakeServer()
        defer { server.close() }
        let relay = try FakeRelay(final: " before the pause", start: 0.2, end: 0.9)
        defer { relay.close() }
        let model = AppModel(config: config(server: server.url, relay: relay))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && relay.connected }, "the session never started")
        let id = server.hellos[0]
        server.name(id, as: "w16-stopped")
        server.status(id)
        XCTAssertTrue(wait(10) { server.heard(id).contains { $0.type == "words" } }, "the control line never went")
        model.toggleRecord()                              // off the record: the run stops
        settle(1)
        relay.emit(" said off the record", start: 1.2, end: 1.8)
        settle(2)
        XCTAssertEqual(server.messages(id).filter { $0["type"] as? String == "words" }.compactMap { $0["text"] as? String },
                       ["before the pause"], "a stopped run sent a line after it stopped")
    }

    /// Words as you speak: Off in the Menu is the battery escape (the Captain, Dec 3): the recognizer stops and no new
    /// run starts while off, so the phone sends no lines and the cards come from the audio as before w16; the audio
    /// still goes. On again, the next chunk starts a run.
    @MainActor func testWordsOffInTheMenuStopsTheRecognizerAndItsLines() throws {
        let server = try FakeServer()
        defer { server.close() }
        let relay = try FakeRelay(final: " before off", start: 0.2, end: 0.9)
        defer { relay.close() }
        let model = AppModel(config: config(server: server.url, relay: relay))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && relay.connects == 1 }, "the session never started")
        let id = server.hellos[0]
        server.name(id, as: "w16-words-off")
        server.status(id)
        XCTAssertTrue(wait(10) { server.heard(id).contains { $0.type == "words" } }, "the control line never went")
        model.setWords(.off)
        settle(1)
        let audio = server.heard(id).filter { $0.type == "audio" }.count
        relay.emit(" said with words off", start: 1.2, end: 1.8)   // the newest run's: none, if none started
        settle(2)
        XCTAssertEqual(relay.connects, 1, "a run started with Words as you speak off")
        XCTAssertEqual(server.messages(id).filter { $0["type"] as? String == "words" }.compactMap { $0["text"] as? String },
                       ["before off"], "a line went with Words as you speak off")
        XCTAssertGreaterThan(server.heard(id).filter { $0.type == "audio" }.count, audio, "the audio stopped too")
        model.setWords(.on)
        XCTAssertTrue(wait(10) { relay.connects == 2 }, "on again, no run started")
    }

    /// A4: a run that fails starts again on its own after a wait, with no return to the foreground (behind the lock).
    @MainActor func testARunThatFailsStartsAgainOnItsOwn() throws {
        SessionEngine.wordsRetry = 1
        let server = try FakeServer()
        defer { server.close() }
        let relay = try FakeRelay(final: " on its own", start: 0.2, end: 0.8, refuseFirst: true)
        defer { relay.close() }
        let model = AppModel(config: config(server: server.url, relay: relay))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && relay.connects >= 1 }, "the run never reached the relay")
        XCTAssertTrue(wait(10) { relay.connects >= 2 }, "the failed run never started again on its own")
        let id = server.hellos[0]
        server.name(id, as: "w16-retry")
        server.status(id)
        XCTAssertTrue(wait(10) { server.heard(id).contains { $0.type == "words" } }, "the new run's line never went")
    }

    /// A4: a run fed audio that says nothing for `wordsQuiet` starts again (a stalled recognizer).
    @MainActor func testAStalledRunStartsAgain() throws {
        SessionEngine.wordsQuiet = 2
        let server = try FakeServer()
        defer { server.close() }
        let relay = try FakeRelay(final: " never sent", start: 0.2, end: 0.8, answer: false)
        defer { relay.close() }
        let model = AppModel(config: config(server: server.url, relay: relay))
        model.startSession()
        XCTAssertTrue(wait(10) { relay.connects >= 1 }, "the run never reached the relay")
        XCTAssertTrue(wait(10) { relay.connects >= 2 }, "a run that said nothing was never started again")
    }

    /// Ends whatever an earlier probe left recording, so each probe counts only its own.
    private static func endEveryRecorder() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
    }

    /// Runs the main loop (the engines report there) until `condition` holds, at most `seconds`.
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

/// A words relay on 127.0.0.1 that answers the first run to connect with one status and one final result; with
/// `refuseFirst`, it closes the first run's connection at once (the run fails) and answers the second.
final class FakeRelay: @unchecked Sendable {
    private let listener: NWListener
    private let queue = DispatchQueue(label: "com.gregorovich.familiar.probes.fake-relay")
    private let lock = NSLock()
    private var connections: [NWConnection] = []
    private let lines: Data
    private let refuseFirst: Bool
    private let answer: Bool
    private(set) var port: UInt16 = 0

    /// `answer` false: no line on connect, only what `emit` sends.
    init(final text: String, start: Double, end: Double, refuseFirst: Bool = false, answer: Bool = true) throws {
        self.refuseFirst = refuseFirst
        self.answer = answer
        self.lines = try Self.encode([.status(.listening("probe")), Self.final(text, start: start, end: end)])
        let listener = try NWListener(using: .tcp, on: .any)
        let ready = DispatchSemaphore(value: 0)
        listener.stateUpdateHandler = { state in
            switch state {
            case .ready, .failed, .cancelled: ready.signal()
            default: break
            }
        }
        self.listener = listener
        listener.newConnectionHandler = { [weak self] connection in self?.accept(connection) }
        listener.start(queue: queue)
        guard ready.wait(timeout: .now() + 5) == .success, let port = listener.port?.rawValue, port != 0 else {
            listener.cancel()
            throw FakeServer.Failed()
        }
        self.port = port
    }

    var connected: Bool { connects > 0 }
    var connects: Int { lock.withLock { connections.count } }

    private func accept(_ connection: NWConnection) {
        let count = lock.withLock { () -> Int in
            connections.append(connection)
            return connections.count
        }
        connection.start(queue: queue)
        if refuseFirst, count == 1 {
            connection.cancel()
            return
        }
        if answer, count == (refuseFirst ? 2 : 1) { connection.send(content: lines, completion: .idempotent) }
        drain(connection)
    }

    /// One more final result, on the newest run's connection.
    func emit(_ text: String, start: Double, end: Double) {
        guard let data = try? Self.encode([Self.final(text, start: start, end: end)]),
              let connection = lock.withLock({ connections.last }) else { return }
        connection.send(content: data, completion: .idempotent)
    }

    private static func final(_ text: String, start: Double, end: Double) -> WordsEvent {
        .result(WordsResult(words: SpeechWords.split(text, start: start, end: end), final: true, start: start,
                            end: end))
    }

    private static func encode(_ events: [WordsEvent]) throws -> Data {
        var lines = Data()
        for event in events {
            lines.append(try JSONEncoder().encode(event.wire))
            lines.append(0x0A)
        }
        return lines
    }

    private func drain(_ connection: NWConnection) {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 1 << 16) { [weak self] _, _, done, error in
            if !done, error == nil { self?.drain(connection) }
        }
    }

    func close() {
        listener.cancel()
        lock.withLock { connections.forEach { $0.cancel() } }
    }
}
