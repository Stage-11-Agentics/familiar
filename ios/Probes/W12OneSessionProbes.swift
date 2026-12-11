import AVFoundation
import SwiftUI
import XCTest

/// W12 One session (Dec 3): with Atlas out of reach, an End of session A and a Start under the same thumb began
/// session B, which recorded and then streamed for hours: no End ever reached it. The app now holds no recorder End
/// cannot reach (`Recorders`): End ends every one, a Start ends any still recording first, one recording
/// has one engine, Start waits a second after a session leaves the screen, and the live screen says when its session
/// began. Two side bugs: a typed line went ahead of the audio before it, and a `stopped` was taken whatever session it
/// named. The review of 025c6ec: the server's End (`end`) ends the session as End does, so nothing recorded is left
/// unsent, and a line typed while a RESUME holds its audio goes after that audio. After the merge (the reviewer's probe
/// of 3ab36e0): a `stopped` while the server holds less than the phone recorded ends the session and tries once more,
/// then leaves what is unsent on the phone.
final class W12OneSessionProbes: XCTestCase {
    private var room: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        room = FileManager.default.temporaryDirectory.appendingPathComponent("w12-room-\(UUID().uuidString).wav")
        try Self.writeTone(room, seconds: 60)
    }

    override func tearDown() {
        Self.endEveryRecorder()
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
        if let room { try? FileManager.default.removeItem(at: room) }
        super.tearDown()
    }

    /// Silent, no words, a server nothing listens on unless one is given, and the tone as the room.
    private func config(server: URL = URL(string: "ws://127.0.0.1:9/ws")!) -> LaunchConfig {
        var config = LaunchConfig()
        config.silentSpeech = true
        config.words = .off
        config.server = server
        config.input = .file(room)
        return config
    }

    /// A recorder the screen does not show (made here as the old app could hold one: an engine no screen holds)
    /// records while the screen shows another session, and the start of the control proves it. End on the screen ends
    /// both: each End is on disk, and neither recording grows after it.
    @MainActor func testEndReachesARecorderTheScreenDoesNotShow() throws {
        let model = AppModel(config: config())
        model.startSession()
        let unseen = SessionEngine(config: config(), realm: .personal, mode: .casual, model: nil)
        unseen.start()
        XCTAssertTrue(wait(10) { Self.samples(of: unseen) > 0 && Self.stored().count == 2 },
                      "the control failed: the unseen engine never recorded")
        XCTAssertEqual(Recorders.shared.recording.count, 2)
        XCTAssertTrue(wait(2) { model.unseenRecorders == 1 }, "the screen did not count the recorder it does not show")
        let early = Self.samples(of: unseen)
        settle(1)
        XCTAssertGreaterThan(Self.samples(of: unseen), early, "the control failed: the unseen engine stopped by itself")

        model.endSession()
        XCTAssertTrue(Recorders.shared.recording.isEmpty, "End left a recorder taking audio")
        let ends = Self.stored().map { $0["end_sample"] }
        XCTAssertEqual(ends.compactMap { $0 }.count, 2, "End is not on disk for every recording: \(ends)")
        let last = Self.samples(of: unseen)
        settle(1.5)
        XCTAssertEqual(Self.samples(of: unseen), last, "the unseen recording grew after End")
        XCTAssertTrue(wait(2) { model.screen == .start && model.unseenRecorders == 0 })
    }

    /// End with no session on screen still ends a recorder the screen does not show; End with its `ending` left set
    /// (as if an earlier End never came back) still ends the session and shows the start screen. A screen left on a
    /// session with none behind it returns to the start screen when the app comes to the front.
    @MainActor func testEndWorksWithNoSessionOnScreenAndWithAStuckEnd() throws {
        let model = AppModel(config: config())
        let unseen = SessionEngine(config: config(), realm: .personal, mode: .casual, model: nil)
        unseen.start()
        XCTAssertTrue(wait(10) { Self.samples(of: unseen) > 0 }, "the control failed: the unseen engine never recorded")
        XCTAssertTrue(wait(2) { model.unseenRecorders == 1 })
        XCTAssertEqual(model.screen, .start)
        model.endSession()
        XCTAssertTrue(Recorders.shared.recording.isEmpty, "End with no session on screen ended nothing")
        XCTAssertTrue(wait(2) { model.unseenRecorders == 0 })

        model.startSession()
        XCTAssertTrue(wait(10) { model.capturing }, "the control failed: the session never opened its input")
        model.ending = true
        model.endSession()
        XCTAssertTrue(Recorders.shared.recording.isEmpty, "End returned early on a stuck `ending`")
        XCTAssertTrue(wait(1) { model.screen == .start }, "the start screen never came after a stuck End")

        model.screen = .live
        model.foregrounded()
        XCTAssertEqual(model.screen, .start, "a live screen with no session behind it stayed after the app came to front")
    }

    /// A Start while a recorder still takes audio ends that one first: never two live recorders. It finishes unseen.
    @MainActor func testASecondStartEndsAnyRecorderFirst() throws {
        let model = AppModel(config: config())
        let unseen = SessionEngine(config: config(), realm: .personal, mode: .casual, model: nil)
        unseen.start()
        XCTAssertTrue(wait(10) { Self.samples(of: unseen) > 0 }, "the control failed: the unseen engine never recorded")
        model.startSession()
        XCTAssertEqual(model.screen, .live)
        let live = Recorders.shared.recording
        XCTAssertEqual(live.count, 1, "two recorders after a Start")
        XCTAssertFalse(live.contains { $0 === unseen }, "the earlier recorder still takes audio")
        XCTAssertNotNil(Self.meta(of: unseen)?["end_sample"], "the earlier recorder's end is not on disk")
        XCTAssertEqual(model.finishing.count, 1, "the earlier recorder does not finish like an ended session")
    }

    /// One recording, one engine: a second launch in the same process (a second screen) leaves a recording an engine
    /// already holds to that engine and names it as still recording; an engine made for it anyway never opens an input.
    @MainActor func testNeverTwoEnginesOnOneRecording() throws {
        let killed = try LocalSession.begin(startID: "w12-one", server: URL(string: "ws://127.0.0.1:9/ws")!,
                                            realm: .personal, mode: .casual, agent: "gregorovich", consented: true,
                                            offRecord: false)
        try killed.append(Data(count: 3_200))
        let first = AppModel(config: config())
        first.launched()
        first.resumeLeftOpen()
        XCTAssertEqual(first.sessionID, killed.id, "the control failed: the unfinished session was not resumed")
        let second = AppModel(config: config())
        second.launched()
        XCTAssertEqual(second.screen, .start, "a second launch took up a recording an engine already holds")
        XCTAssertNil(second.sessionID)
        XCTAssertTrue(wait(2) { second.unseenRecorders == 1 }, "the second screen does not name the recorder")
        let again = SessionEngine(config: config(), resuming: try XCTUnwrap(LocalSession.unfinished()), model: nil)
        again.start()
        settle(1)
        XCTAssertEqual(again.inputOpenCount, 0, "a second engine on one recording asked for an input")
        XCTAssertEqual(Recorders.shared.recording.count, 1)
    }

    /// Start takes no tap for a second after a session leaves the screen (the same thumb that tapped End), and takes
    /// one after it. The launch's start screen is not held.
    @MainActor func testStartIsIgnoredForASecondAfterASessionLeaves() throws {
        let model = AppModel(config: config())
        XCTAssertTrue(model.startArmed, "the launch's start screen held Start")
        model.tapStart()
        XCTAssertEqual(model.screen, .live)
        model.endSession()
        XCTAssertTrue(wait(1) { model.screen == .start })
        let shown = Date()
        model.tapStart()
        XCTAssertEqual(model.screen, .start, "a Start at once after End began a session")
        XCTAssertEqual(model.startIgnored, 1)
        XCTAssertEqual(Self.stored().count, 1)
        XCTAssertTrue(wait(3) { model.startArmed }, "Start never armed again")
        let held = Date().timeIntervalSince(shown)
        XCTAssertGreaterThan(held, 0.8, String(format: "Start armed after %.2f s", held))
        XCTAssertLessThan(held, 1.6, String(format: "Start armed after %.2f s", held))
        model.tapStart()
        XCTAssertEqual(model.screen, .live, "Start after the second did nothing")
    }

    /// The live screen says when its session began, in the phone's zone (`SINCE 11:33 PM`, the day too once it is not
    /// today); a Start and a resumed session each know their own beginning.
    @MainActor func testTheLiveScreenSaysWhenItsSessionBegan() throws {
        let pacific = try XCTUnwrap(TimeZone(identifier: "America/Los_Angeles"))
        let began = try XCTUnwrap(Clock.parse("2026-12-02T23:33:10-08:00"))
        XCTAssertEqual(AppModel.since(began, now: began.addingTimeInterval(600), zone: pacific), "SINCE 11:33 PM")
        // Past midnight (B at 12:06 AM, Dec 3) the day is named too.
        XCTAssertEqual(AppModel.since(began, now: began.addingTimeInterval(1_980), zone: pacific),
                       "SINCE WED 11:33 PM")
        // The left-open screen's Began row: the time alone, its label already says when.
        XCTAssertEqual(AppModel.beganAt(began, now: began.addingTimeInterval(1_980), zone: pacific), "WED 11:33 PM")

        let model = AppModel(config: config())
        let tapped = Date()
        model.startSession()
        XCTAssertEqual(try XCTUnwrap(model.began).timeIntervalSince(tapped), 0, accuracy: 0.5)
        model.endSession()
        XCTAssertTrue(wait(1) { model.screen == .start })

        let killed = try LocalSession.begin(startID: "w12-began", server: URL(string: "ws://127.0.0.1:9/ws")!,
                                            realm: .personal, mode: .casual, agent: "gregorovich", consented: true,
                                            offRecord: false)
        let relaunched = AppModel(config: config())
        relaunched.launched()
        XCTAssertEqual(relaunched.leftOpen?.began ?? nil, Clock.parse(killed.meta.started_at),
                       "the session left open does not say when it began")
        relaunched.resumeLeftOpen()
        XCTAssertEqual(relaunched.sessionID, killed.id)
        XCTAssertEqual(relaunched.began, Clock.parse(killed.meta.started_at), "a resumed session lost its beginning")
    }

    /// The Captain's ruling (Dec 3): a session the app was killed in while it recorded is shown at launch, autostart
    /// or not, and nothing is heard (no input, no engine, no link) until RESUME, which goes on with the same session.
    @MainActor func testALaunchHearsNothingUntilResume() throws {
        let killed = try LocalSession.begin(startID: "w12-left", server: URL(string: "ws://127.0.0.1:9/ws")!,
                                            realm: .personal, mode: .casual, agent: "gregorovich", consented: true,
                                            offRecord: false)
        try killed.append(Data(count: 32_000))
        let opens = AudioCapture.opens
        var launch = config()
        launch.autostart = true
        let model = AppModel(config: launch)
        model.launched()
        settle(1.5)
        XCTAssertEqual(model.screen, .leftOpen, "the launch did not show the session left open")
        XCTAssertEqual(try XCTUnwrap(model.leftOpen).recorded, 1, accuracy: 0.01)
        XCTAssertEqual(AudioCapture.opens, opens, "the launch opened an input by itself")
        XCTAssertTrue(Recorders.shared.recording.isEmpty, "the launch made a recorder by itself")
        XCTAssertEqual(Self.stored().count, 1, "the launch's autostart began a session over the one left open")
        XCTAssertEqual(Self.stored().first?["samples_written"] as? Int, 16_000)

        model.resumeLeftOpen()
        XCTAssertEqual(model.screen, .live)
        XCTAssertEqual(model.sessionID, killed.id, "RESUME did not go on with the same session")
        XCTAssertTrue(wait(10) { AudioCapture.opens > opens }, "RESUME never opened the input")
        XCTAssertEqual(Recorders.shared.recording.count, 1)
    }

    /// END on a session left open keeps its End at what the phone holds and finishes it in the background, as any
    /// ended session does; the input is never opened.
    @MainActor func testEndOnASessionLeftOpenNeverOpensTheInput() throws {
        let killed = try LocalSession.begin(startID: "w12-left-end", server: URL(string: "ws://127.0.0.1:9/ws")!,
                                            realm: .personal, mode: .casual, agent: "gregorovich", consented: true,
                                            offRecord: false)
        try killed.append(Data(count: 32_000))
        let opens = AudioCapture.opens
        let model = AppModel(config: config())
        model.launched()
        XCTAssertEqual(model.screen, .leftOpen)
        model.endLeftOpen()
        XCTAssertEqual(model.screen, .start)
        XCTAssertFalse(model.startArmed, "Start was not held after END")
        XCTAssertEqual(Self.stored().first?["end_sample"] as? Int, 16_000, "END is not on disk at what the phone holds")
        XCTAssertEqual(model.finishing.count, 1, "the ended session does not finish in the background")
        settle(1.5)
        XCTAssertEqual(AudioCapture.opens, opens, "END opened an input")
        XCTAssertEqual(try XCTUnwrap(model.finishing.first).inputOpenCount, 0)
        XCTAssertTrue(Recorders.shared.recording.isEmpty)
        XCTAssertEqual(Self.stored().first?["samples_written"] as? Int, 16_000, "the recording grew after END")
    }

    /// A line typed offline goes after the audio recorded before it, as a tap does, never ahead of it at sample 0.
    @MainActor func testATypedLineGoesAfterTheAudioBeforeIt() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && model.capturing }, "the session never started")
        settle(1.5)
        XCTAssertTrue(model.ask("Who is speaking now?", on: nil))   // (w13) 0.8 types on a page
        let id = server.hellos[0]
        server.name(id, as: "w12-say")
        server.status(id)
        XCTAssertTrue(wait(10) { server.heard(id).contains { $0.type == "say" } }, "the typed line never went")
        let heard = server.heard(id)
        let at = try XCTUnwrap(heard.firstIndex { $0.type == "say" })
        let before = heard[..<at].filter { $0.type == "audio" }.reduce(0) { $0 + $1.count }
        XCTAssertGreaterThanOrEqual(before, Int(AudioCapture.sampleRate), "the typed line went after \(before) "
                                    + "samples, ahead of the audio recorded before it")
    }

    /// A `stopped` naming another session ends nothing here; this session's own `stopped` ends it (with audio unsent,
    /// after one more try).
    @MainActor func testAStoppedForAnotherSessionEndsNothing() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        let id = server.hellos[0]
        server.name(id, as: "w12-mine")
        server.status(id)
        XCTAssertTrue(wait(10) { model.link == .live })
        server.send(#"{"type":"stopped","session_id":"w12-other"}"#, to: id)
        settle(1)
        XCTAssertEqual(model.screen, .live, "another session's `stopped` ended this one")
        XCTAssertNil(Self.stored().first?["stopped_at"])
        XCTAssertEqual(Recorders.shared.recording.count, 1)
        server.send(#"{"type":"stopped","session_id":"w12-mine"}"#, to: id)
        XCTAssertTrue(wait(5) { model.screen == .start }, "this session's own `stopped` did not end it")
        XCTAssertTrue(wait(10) { server.hellos.count == 2 }, "no second try with audio unsent")
        server.send(#"{"type":"stopped","session_id":"w12-mine"}"#, to: "w12-mine")
        XCTAssertTrue(wait(5) { Self.stored().first?["stopped_at"] != nil }, "the second `stopped` did not finish it")
    }

    /// The reviewer's probe of 3ab36e0: a server finalizing the session as the phone came back dropped its tail and
    /// answered `stopped`. A `stopped` while the server holds less than the phone recorded (no `stop` asked for it)
    /// ends the session as the server's `end` does: the input closes, End is kept at the samples written, the start
    /// screen shows. It is not finished: it tries once more on a new link (`resume`), and a server that reopened the
    /// session takes the rest; `stop`, `stopped`, and every sample is acked.
    @MainActor func testAStoppedWithAudioUnsentTriesOnceMoreAndTheServerTakesTheRest() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && model.capturing }, "the session never started")
        let start = server.hellos[0]
        server.name(start, as: "w12-unsent")
        server.status(start)
        XCTAssertTrue(wait(10) { Self.recording("w12-unsent").samples >= 16_000 },
                      "the control failed: nothing recorded")
        server.send(#"{"type":"stopped","session_id":"w12-unsent"}"#, to: start)   // nothing acked: all unsent
        XCTAssertTrue(wait(2) { model.screen == .start && Recorders.shared.recording.isEmpty },
                      "a `stopped` with audio unsent did not end the session as the server's End does")
        let kept = Self.recording("w12-unsent")
        XCTAssertEqual(kept.end, kept.samples, "End is not on disk at the samples written")
        XCTAssertFalse(kept.stopped, "a `stopped` with audio unsent finished it at once")
        XCTAssertTrue(wait(10) { server.hellos.count == 2 }, "it never tried again on a new link")
        XCTAssertEqual(server.greetings[1]["type"] as? String, "resume")
        XCTAssertEqual(server.greetings[1]["session_id"] as? String, "w12-unsent")

        server.acking = true                                     // a server that reopened the session
        server.send(#"{"type":"resumed","session_id":"w12-unsent","next_sample":0}"#, to: "w12-unsent")
        server.status("w12-unsent")
        XCTAssertTrue(wait(10) { server.heard("w12-unsent").contains { $0.type == "stop" } }, "no `stop` once all went")
        let sent = server.heard("w12-unsent").filter { $0.type == "audio" }.reduce(0) { $0 + $1.count }
        XCTAssertEqual(sent, kept.samples, "the audio sent is not the recording to End")
        server.send(#"{"type":"stopped","session_id":"w12-unsent"}"#, to: "w12-unsent")
        XCTAssertTrue(wait(5) { Self.recording("w12-unsent").stopped && model.finishing.isEmpty },
                      "the session never finished once the server confirmed")
        XCTAssertEqual(Self.acked("w12-unsent"), kept.samples, "not every sample was acked")
        XCTAssertEqual(Self.recording("w12-unsent").samples, kept.samples, "the recording grew after the `stopped`")
    }

    /// A second `stopped` with audio still unsent (a server that will not reopen the session) finishes it: no third
    /// try, this launch or the next, and what was not sent stays on the phone, in the file, kept by FAMILIAR_RESET.
    @MainActor func testAStoppedWithAudioUnsentTwiceLeavesItOnThePhone() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && model.capturing }, "the session never started")
        let start = server.hellos[0]
        server.name(start, as: "w12-left")
        server.status(start)
        XCTAssertTrue(wait(10) { Self.recording("w12-left").samples >= 16_000 }, "the control failed: nothing recorded")
        server.send(#"{"type":"stopped","session_id":"w12-left"}"#, to: start)
        XCTAssertTrue(wait(10) { server.hellos.count == 2 }, "it never tried again on a new link")
        server.send(#"{"type":"resumed","session_id":"w12-left","next_sample":0}"#, to: "w12-left")
        server.send(#"{"type":"stopped","session_id":"w12-left"}"#, to: "w12-left")
        XCTAssertTrue(wait(5) { Self.recording("w12-left").stopped && model.finishing.isEmpty },
                      "a second `stopped` did not finish it")
        settle(1.5)
        XCTAssertEqual(server.hellos.count, 2, "it tried a third time")
        let left = Self.recording("w12-left")
        XCTAssertEqual(left.end, left.samples)
        XCTAssertGreaterThanOrEqual(left.samples, 16_000, "the audio not sent left the phone's file")
        XCTAssertEqual(Self.acked("w12-left"), 0, "samples_acked claims audio the server never acked")
        XCTAssertNil(LocalSession.unfinished(), "a relaunch would show it as left open")
        XCTAssertTrue(LocalSession.ended().isEmpty, "a relaunch would try it again")
        LocalSession.forgetAcked()
        XCTAssertEqual(Self.recording("w12-left").samples, left.samples, "FAMILIAR_RESET forgot audio never sent")
    }

    /// The server's End (`end`, from `familiar stop`) ends the session as End does: the input closes at once, End is
    /// kept on disk at the samples written, and the start screen shows. The audio not yet sent then goes, and `stop`
    /// once its last sample is acked (review of 025c6ec, repair 1: a server stop stranded it on the phone).
    @MainActor func testAnEndFromTheServerEndsAsEndDoes() throws {
        let server = try FakeServer()
        defer { server.close() }
        server.acking = true
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && model.capturing }, "the session never started")
        let start = server.hellos[0]
        server.name(start, as: "w12-end")
        // No `status` yet, so nothing goes: every sample recorded is unsent when the server asks End.
        XCTAssertTrue(wait(10) { Self.recording("w12-end").samples >= 16_000 }, "the control failed: nothing recorded")
        XCTAssertTrue(server.heard(start).isEmpty, "the control failed: something went before `status`")
        server.send(#"{"type":"end","session_id":"w12-end","reason":"stopped from the server"}"#, to: start)
        XCTAssertTrue(wait(1) { Recorders.shared.recording.isEmpty }, "the input still took audio a second after `end`")
        XCTAssertTrue(wait(1) { model.screen == .start }, "the start screen did not show after the server's End")
        let kept = Self.recording("w12-end")
        XCTAssertEqual(kept.end, kept.samples, "End is not on disk at the samples written")
        settle(1)
        XCTAssertEqual(Self.recording("w12-end").samples, kept.samples, "the recording grew after the server's End")
        XCTAssertEqual(model.finishing.count, 1, "the ended session does not finish in the background")

        server.status(start)
        XCTAssertTrue(wait(10) { server.heard(start).contains { $0.type == "stop" } }, "no `stop` after the server's End")
        let heard = server.heard(start)
        let audio = heard.filter { $0.type == "audio" }
        XCTAssertEqual(audio.first?.sample, 0)
        XCTAssertEqual(audio.reduce(0) { $0 + $1.count }, kept.samples, "the audio sent is not the recording to End")
        XCTAssertEqual(heard.last?.type, "stop", "something went after `stop`: \(heard.suffix(3))")
        server.send(#"{"type":"stopped","session_id":"w12-end"}"#, to: start)
        XCTAssertTrue(wait(5) { Self.recording("w12-end").stopped && model.finishing.isEmpty },
                      "the session never finished once the server confirmed")
    }

    /// An `end` naming another session, or none, ends nothing here; this session's own `end` ends it.
    @MainActor func testAnEndForAnotherSessionEndsNothing() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 && model.capturing }, "the session never started")
        let start = server.hellos[0]
        server.name(start, as: "w12-mine")
        server.status(start)
        XCTAssertTrue(wait(10) { model.link == .live })
        server.send(#"{"type":"end","session_id":"w12-other","reason":"stopped from the server"}"#, to: start)
        server.send(#"{"type":"end","reason":"stopped from the server"}"#, to: start)
        let before = Self.recording("w12-mine").samples
        settle(1)
        XCTAssertEqual(model.screen, .live, "another session's `end` ended this one")
        XCTAssertNil(Self.recording("w12-mine").end, "another session's `end` kept an End")
        XCTAssertGreaterThan(Self.recording("w12-mine").samples, before, "recording stopped on another session's `end`")
        XCTAssertEqual(Recorders.shared.recording.count, 1)
        server.send(#"{"type":"end","session_id":"w12-mine","reason":"stopped from the server"}"#, to: start)
        XCTAssertTrue(wait(2) { model.screen == .start && Recorders.shared.recording.isEmpty },
                      "this session's own `end` did not end it")
    }

    /// Both hellos say the app ends when the server asks (`accepts_end: true`): the `start`, and the `resume` after a
    /// lost link.
    @MainActor func testTheHellosSayTheAppAcceptsEnd() throws {
        let server = try FakeServer()
        defer { server.close() }
        let model = AppModel(config: config(server: server.url))
        model.startSession()
        XCTAssertTrue(wait(10) { server.hellos.count == 1 }, "the session never reached the server")
        let start = server.hellos[0]
        server.name(start, as: "w12-hello")
        XCTAssertTrue(wait(5) { model.sessionID == "w12-hello" })
        server.drop(start)
        XCTAssertTrue(wait(10) { server.greetings.count == 2 }, "the app never said hello again after a lost link")
        let hellos = server.greetings
        XCTAssertEqual(hellos.map { $0["type"] as? String }, ["start", "resume"])
        for hello in hellos {
            XCTAssertEqual(hello["accepts_end"] as? Bool, true, "a `\(hello["type"] ?? "")` without `accepts_end`")
        }
    }

    /// The Merge Captain's conditions on the reopen (Dec 3, 3:43 AM): RESUME on a session the server was asked to end
    /// is answered `resumed`, then `end`, before any `status`. What the input took between RESUME and `end` lies within
    /// the End kept on disk, nothing is recorded after `end`, and the ended engine never opens the input again, not
    /// even on the `resumed` of a new link.
    @MainActor func testAResumeTheServerEndsTakesNothingAfterEnd() throws {
        let server = try FakeServer()
        defer { server.close() }
        server.acking = true
        let killed = try LocalSession.begin(startID: "w12-asked", server: server.url, realm: .personal, mode: .casual,
                                            agent: "gregorovich", consented: true, offRecord: false)
        try killed.append(Data(count: 32_000))
        try killed.adopt("w12-asked")
        let model = AppModel(config: config(server: server.url))
        model.launched()
        XCTAssertEqual(model.screen, .leftOpen)
        let opens = AudioCapture.opens
        model.resumeLeftOpen()
        XCTAssertTrue(wait(10) { server.hellos == ["w12-asked"] && model.capturing },
                      "RESUME never opened the input or reached the server")
        settle(1)   // the input's audio waits in memory: the gate is not settled before `status`
        let resumed = #"{"type":"resumed","session_id":"w12-asked","next_sample":0}"#
        let end = #"{"type":"end","session_id":"w12-asked","reason":"stopped from the server"}"#
        server.send(resumed, to: "w12-asked")
        server.send(end, to: "w12-asked")
        XCTAssertTrue(wait(1) { model.screen == .start && Recorders.shared.recording.isEmpty },
                      "RESUME on a session the server ended did not end at once")
        server.status("w12-asked")
        XCTAssertTrue(wait(10) { server.heard("w12-asked").contains { $0.type == "stop" } },
                      "no `stop` after the server's End")
        let kept = Self.recording("w12-asked")
        XCTAssertGreaterThan(kept.samples, 16_000, "the control failed: nothing taken between RESUME and `end` was kept")
        XCTAssertEqual(kept.end, kept.samples, "audio taken between RESUME and `end` lies past the End on disk")
        let sent = server.heard("w12-asked").filter { $0.type == "audio" }.reduce(0) { $0 + $1.count }
        XCTAssertEqual(sent, kept.samples, "the audio sent is not the recording to End")
        let opened = AudioCapture.opens
        XCTAssertEqual(opened, opens + 1, "RESUME opened the input \(opened - opens) times")

        server.drop("w12-asked")
        XCTAssertTrue(wait(10) { server.hellos.count == 2 }, "the ended session never said hello again")
        server.send(#"{"type":"resumed","session_id":"w12-asked","next_sample":\#(kept.samples)}"#, to: "w12-asked")
        server.send(end, to: "w12-asked")
        settle(1.5)
        XCTAssertEqual(AudioCapture.opens, opened, "the ended engine opened the input again on a new link")
        XCTAssertEqual(try XCTUnwrap(model.finishing.first).inputOpenCount, 1)
        XCTAssertEqual(Self.recording("w12-asked").samples, kept.samples, "something was recorded after `end`")
        XCTAssertEqual(Self.recording("w12-asked").end, kept.samples)
        server.send(#"{"type":"stopped","session_id":"w12-asked"}"#, to: "w12-asked")
        XCTAssertTrue(wait(5) { Self.recording("w12-asked").stopped && model.finishing.isEmpty },
                      "the session never finished once the server confirmed")
    }

    /// After RESUME the input's audio waits in memory until the server's first `status`; a line typed meanwhile waits
    /// among it, as a tap does, and goes after all the audio recorded before it (Fable F2).
    @MainActor func testATypedLineAfterResumeGoesAfterTheAudioHeldBeforeIt() throws {
        let server = try FakeServer()
        defer { server.close() }
        let killed = try LocalSession.begin(startID: "w12-held-say", server: server.url, realm: .personal,
                                            mode: .casual, agent: "gregorovich", consented: true, offRecord: false)
        try killed.append(Data(count: 32_000))
        try killed.adopt("w12-held-say")
        let model = AppModel(config: config(server: server.url))
        model.launched()
        model.resumeLeftOpen()
        XCTAssertTrue(wait(10) { server.hellos == ["w12-held-say"] && model.capturing },
                      "RESUME never opened the input or reached the server")
        server.send(#"{"type":"resumed","session_id":"w12-held-say","next_sample":0}"#, to: "w12-held-say")
        settle(1.5)
        XCTAssertEqual(Self.recording("w12-held-say").samples, 16_000,
                       "the control failed: audio reached the file before the gate settled")
        XCTAssertTrue(model.ask("Who is speaking now?", on: nil))   // (w13) 0.8 types on a page
        settle(0.5)
        server.status("w12-held-say")
        XCTAssertTrue(wait(10) { server.heard("w12-held-say").contains { $0.type == "say" } },
                      "the typed line never went")
        let heard = server.heard("w12-held-say")
        let at = try XCTUnwrap(heard.firstIndex { $0.type == "say" })
        let before = heard[..<at].filter { $0.type == "audio" }.reduce(0) { $0 + $1.count }
        XCTAssertGreaterThanOrEqual(before, 16_000 + Int(AudioCapture.sampleRate), "the typed line went after \(before) "
                                    + "samples, ahead of the audio held in memory before it")
    }

    // MARK: helpers

    /// A named recording on disk: its file's samples (the file is the truth), its End, and whether it stopped.
    private static func recording(_ id: String) -> (samples: Int, end: Int?, stopped: Bool) {
        let dir = LocalSession.sessionsRoot.appendingPathComponent(id)
        let audio = dir.appendingPathComponent("audio.pcm")
        let size = (try? FileManager.default.attributesOfItem(atPath: audio.path)[.size] as? NSNumber)?.intValue
        let meta = (try? Data(contentsOf: dir.appendingPathComponent("session.json")))
            .flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
        return ((size ?? 0) / 2, meta?["end_sample"] as? Int, meta?["stopped_at"] != nil)
    }

    /// A named recording's `samples_acked`, as saved.
    private static func acked(_ id: String) -> Int? {
        let dir = LocalSession.sessionsRoot.appendingPathComponent(id)
        let meta = (try? Data(contentsOf: dir.appendingPathComponent("session.json")))
            .flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
        return meta?["samples_acked"] as? Int
    }

    /// *(w13)* 0.8 shows the stage's lines only on the listening page, so a warning left among them would hide whenever
    /// a card is in view; it moved (W12 Settings' spec 94c09bd). With another session recording unseen and a card in
    /// view, the live screen as drawn shows the white strip at the stage's foot, above CHAT, with its END; the Menu
    /// says when this session began in its header and, under END SESSION (which would end 2), what else End ends; a
    /// card's page names 2 sessions in its bar before every other reading. The strip's END ends the other session
    /// only: the one on screen goes on recording, and every place is quiet again.
    @MainActor func testTheWarningShowsWithACardInView() throws {
        try Self.enableAccessibility()
        let model = AppModel(config: config())
        model.startSession()
        let unseen = SessionEngine(config: config(), realm: .personal, mode: .casual, model: nil)
        unseen.start()
        XCTAssertTrue(wait(10) { Self.samples(of: unseen) > 0 && model.unseenRecorders == 1 },
                      "the control failed: no recorder the screen does not show")
        let window = Self.host(model)
        defer { window.isHidden = true }
        model.received(try JSONSerialization.data(withJSONObject: [
            "type": "card", "id": "c1", "kind": "fact", "text": "The first cut is at noon.",
            "emitted_at": Clock.stamp()]))
        model.feedMovedAt = nil
        XCTAssertEqual(model.surfaced, "c1", "the control failed: the card is not in view")
        settle(0.8)

        let root = try XCTUnwrap(window.rootViewController?.view)
        let strip = try XCTUnwrap(Self.element("session.unseen", in: root), "no strip with a card in view")
        XCTAssertEqual(strip.accessibilityLabel, "Another session is recording")
        XCTAssertEqual(strip.accessibilityValue, "1")
        let end = try XCTUnwrap(Self.element("session.unseen.end", in: root), "the strip has no END")
        let chat = try XCTUnwrap(Self.element("chat.open", in: root))
        XCTAssertLessThanOrEqual(strip.accessibilityFrame.maxY, chat.accessibilityFrame.minY + 0.5,
                                 "the strip is not above CHAT: \(strip.accessibilityFrame) over \(chat.accessibilityFrame)")
        XCTAssertGreaterThan(strip.accessibilityFrame.minY, window.bounds.height / 2, "the strip is not at the foot")
        XCTAssertTrue(window.bounds.contains(end.accessibilityFrame), "END is off the screen: \(end.accessibilityFrame)")

        model.drawer = .menu
        settle(0.5)
        let also = try XCTUnwrap(Self.element("menu.also", in: root), "no line under END SESSION")
        XCTAssertEqual(also.accessibilityLabel, "ALSO ENDS THE OTHER SESSION")
        XCTAssertEqual(Self.element("session.end", in: root)?.accessibilityValue, "2", "END SESSION does not end both")
        // (w13) Since Dec 3, 8:35 AM the Menu's bar is a card page's (spec 731fcb0): another session recording is said
        // there before SINCE.
        let sessions = try XCTUnwrap(Self.element("full.sessions", in: root), "the Menu's bar does not say so")
        XCTAssertEqual(sessions.accessibilityLabel, "2 SESSIONS · CLOSE")
        model.drawer = nil

        model.openPage("c1")
        XCTAssertTrue(wait(3) { Self.element("full.sessions", in: root) != nil }, "the page's bar does not say so")
        XCTAssertEqual(Self.element("full.sessions", in: root)?.accessibilityLabel, "2 SESSIONS · CLOSE")
        model.closePage()
        settle(0.6)

        model.endUnseen()
        XCTAssertTrue(wait(5) { model.unseenRecorders == 0 }, "the strip's END left the other session recording")
        XCTAssertNotNil(Self.meta(of: unseen)?["end_sample"], "the other session's End is not on disk")
        let mine = try XCTUnwrap(Recorders.shared.recording.first, "the strip's END ended the session on screen too")
        XCTAssertFalse(mine === unseen)
        let recorded = Self.samples(of: mine)
        settle(1.2)
        XCTAssertTrue(model.screen == .live && !model.ending, "the strip's END ended the session on screen")
        XCTAssertGreaterThan(Self.samples(of: mine), recorded, "the session on screen stopped recording")
        settle(0.4)
        XCTAssertNil(Self.element("session.unseen", in: root), "the strip stayed after its END")
        model.drawer = .menu
        settle(0.3)
        let since = try XCTUnwrap(Self.element("menu.since", in: root), "no SINCE in the Menu's bar")
        XCTAssertTrue(since.accessibilityLabel?.hasPrefix("SINCE ") == true,
                      "the Menu's bar: \(String(describing: since.accessibilityLabel))")
        model.drawer = nil
        model.endSession()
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

    /// Ends whatever an earlier probe left recording, so each probe counts only its own.
    private static func endEveryRecorder() {
        for engine in Recorders.shared.recording { engine.end(then: {}) }
    }

    private static func dir(of engine: SessionEngine) -> URL {
        LocalSession.sessionsRoot.appendingPathComponent(LocalSession.pendingPrefix + engine.recordingKey)
    }

    /// The samples in an offline engine's recording on disk (its file is the truth).
    private static func samples(of engine: SessionEngine) -> Int {
        let audio = dir(of: engine).appendingPathComponent("audio.pcm")
        let size = (try? FileManager.default.attributesOfItem(atPath: audio.path)[.size] as? NSNumber)?.intValue
        return (size ?? 0) / 2
    }

    private static func meta(of engine: SessionEngine) -> [String: Any]? {
        (try? Data(contentsOf: dir(of: engine).appendingPathComponent("session.json")))
            .flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
    }

    /// Every stored session's `session.json`, as written.
    private static func stored() -> [[String: Any]] {
        let dirs = (try? FileManager.default.contentsOfDirectory(at: LocalSession.sessionsRoot,
                                                                 includingPropertiesForKeys: nil)) ?? []
        return dirs.compactMap { dir in
            (try? Data(contentsOf: dir.appendingPathComponent("session.json")))
                .flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
        }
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
