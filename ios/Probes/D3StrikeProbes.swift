import XCTest

/// (d3) Strike the last minute: the server's `strike` event takes the span's lines and cards off the screen and out of
/// the phone's own files (the transcript it keeps, its feed), and the engine silences the phone's own recording of it
/// in place. Only while the server says it strikes (`status.strike`); an older or switched-off server never sends one,
/// and one that comes without the switch changes nothing. Every line here is made up.
final class D3StrikeProbes: XCTestCase {
    private let session = "d3-strike-probe"

    private func wipe() {
        try? FileManager.default.removeItem(at: LocalSession.sessionsRoot)
    }

    override func setUp() {
        super.setUp()
        wipe()
    }

    override func tearDown() {
        wipe()
        super.tearDown()
    }

    @MainActor private func model() throws -> AppModel {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let m = AppModel(config: config)
        m.screen = .live
        m.link = .live
        m.capturing = true
        m.startedAt = Date().addingTimeInterval(-600)
        m.sessionID = session
        try FileManager.default.createDirectory(at: LocalSession.sessionsRoot.appendingPathComponent(session),
                                                withIntermediateDirectories: true)
        return m
    }

    @MainActor private func receive(_ m: AppModel, _ message: [String: Any]) throws {
        m.received(try JSONSerialization.data(withJSONObject: message))
    }

    @MainActor private func room(_ m: AppModel, strike: Bool) throws {
        var status: [String: Any] = ["type": "status", "session_id": session, "realm": "personal",
                                     "agent": "gregorovich", "canon": "private", "mode": "casual", "ai_out": false,
                                     "spend_usd": 0.0, "samples": 0, "say_cards": false, "speaker": false]
        if strike { status["strike"] = true }
        try receive(m, status)
        for (id, start, end, text) in [("t1", 1.0, 4.0, "The ferry timetable changed in the spring."),
                                       ("t2", 45.0, 50.0, "My cousin smuggled a brass lamp across the border."),
                                       ("t3", 51.0, 55.0, "Nobody at the crossing ever asked about it.")] {
            try receive(m, ["type": "transcript", "id": id, "text": text, "audio_start": start, "audio_end": end,
                            "final": true, "emitted_at": Clock.stamp(Date())])
        }
        try receive(m, ["type": "card", "id": "c1", "kind": "comment", "text": "Ask which spring it changed.",
                        "emitted_at": Clock.stamp(Date())])
        try receive(m, ["type": "card", "id": "c2", "kind": "fact", "text": "Brass lamps fetch a lot at auction.",
                        "emitted_at": Clock.stamp(Date())])
        try receive(m, ["type": "event", "id": "e9", "kind": "strike", "at": Clock.stamp(Date()), "from": 44.0,
                        "to": 60.0, "lines": ["t2", "t3"], "words": [], "cards": ["c2"], "refs": []])
    }

    private func storedCards(_ id: String) -> [String] {
        LocalSession.flushFeeds()                             // (train 103e) after the feed's own writes, never racing them
        return LocalSession.feed(of: id).cards.compactMap {
            ((try? JSONSerialization.jsonObject(with: Data($0.msg.utf8))) as? [String: Any])?["id"] as? String
        }
    }

    /// The span's lines and its card go from the screen, from the transcript the phone keeps and from its feed; the
    /// line and the card before it stay, and the same event again (a history replayed) changes nothing more.
    @MainActor func testAStrikeTakesItsLinesAndCardsOffThePhone() throws {
        let m = try model()
        try room(m, strike: true)
        XCTAssertEqual(m.lines.map(\.id), ["t1"])
        XCTAssertEqual(LocalSession.lines(of: session).map(\.id), ["t1"], "a relaunch would show the struck lines")
        XCTAssertEqual(m.cards.map(\.id), ["c1"])
        XCTAssertEqual(storedCards(session), ["c1"], "a relaunch would show the struck card")
        try receive(m, ["type": "event", "id": "e9", "kind": "strike", "at": Clock.stamp(Date()), "from": 44.0,
                        "to": 60.0, "lines": ["t2", "t3"], "words": [], "cards": ["c2"], "refs": []])
        XCTAssertEqual(m.lines.map(\.id), ["t1"])
        XCTAssertEqual(m.cards.map(\.id), ["c1"])
    }

    /// (Merge's verifier N3g) MORE asked of a card from before the span while the span was under way: the strike takes
    /// its answer (`mores`), the card stays. The answer leaves the screen and the feed the phone keeps, so a relaunch
    /// does not bring it back; another card's MORE stays.
    @MainActor func testAStrikeTakesAMoreAnswerItNames() throws {
        let m = try model()
        try receive(m, ["type": "status", "session_id": session, "realm": "personal", "agent": "gregorovich",
                        "canon": "private", "mode": "casual", "ai_out": false, "spend_usd": 0.0, "samples": 0,
                        "say_cards": false, "speaker": false, "strike": true])
        try receive(m, ["type": "card", "id": "c1", "kind": "fact", "text": "Ferries ran hourly in the spring.",
                        "emitted_at": Clock.stamp(Date())])
        try receive(m, ["type": "card", "id": "c3", "kind": "fact", "text": "The north pier reopened in May.",
                        "emitted_at": Clock.stamp(Date())])
        try receive(m, ["type": "more", "id": "c3", "text": "It was rebuilt after the winter storms."])
        try receive(m, ["type": "more", "id": "c1", "text": "Your cousin's brass lamp crossed on the last one."])
        XCTAssertEqual(m.mores["c1"], .here("Your cousin's brass lamp crossed on the last one."),
                       "the control failed: no MORE on c1")
        LocalSession.flushFeeds()
        XCTAssertEqual(LocalSession.feed(of: session).cards.first?.more,
                       "Your cousin's brass lamp crossed on the last one.", "the control failed: MORE was not kept")

        try receive(m, ["type": "event", "id": "e9", "kind": "strike", "at": Clock.stamp(Date()), "from": 44.0,
                        "to": 60.0, "lines": [], "words": [], "cards": [], "refs": [], "mores": ["c1"]])
        XCTAssertNil(m.mores["c1"], "the struck MORE answer stayed on the card's page")
        XCTAssertEqual(m.mores["c3"], .here("It was rebuilt after the winter storms."), "a MORE outside it went")
        XCTAssertEqual(m.cards.map(\.id), ["c1", "c3"], "a card whose MORE was struck went")
        LocalSession.flushFeeds()
        let kept = LocalSession.feed(of: session).cards
        XCTAssertEqual(storedCards(session), ["c1", "c3"])
        XCTAssertNil(kept.first?.more, "the feed the phone keeps holds the struck MORE answer")
        XCTAssertEqual(kept.last?.more, "It was rebuilt after the winter storms.")
    }

    /// (Astra on a1ea8994, item 1) Every resume sends the session's strike events again. One taken already changes
    /// nothing: a MORE he asked again, after the strike, on the card whose answer it took stays on screen and in the
    /// feed the phone keeps, and so it does after a relaunch, which reads the events taken from that feed.
    @MainActor func testAStrikeSentAgainNeverTakesAMoreAskedAfterIt() throws {
        let m = try model()
        try receive(m, ["type": "status", "session_id": session, "realm": "personal", "agent": "gregorovich",
                        "canon": "private", "mode": "casual", "ai_out": false, "spend_usd": 0.0, "samples": 0,
                        "say_cards": false, "speaker": false, "strike": true])
        try receive(m, ["type": "card", "id": "c1", "kind": "fact", "text": "Ferries ran hourly in the spring.",
                        "emitted_at": Clock.stamp(Date())])
        try receive(m, ["type": "more", "id": "c1", "text": "Your cousin's brass lamp crossed on the last one."])
        let strike: [String: Any] = ["type": "event", "id": "e9", "kind": "strike", "at": Clock.stamp(Date()),
                                     "from": 44.0, "to": 60.0, "lines": [], "words": [], "cards": [], "refs": [],
                                     "mores": ["c1"]]
        try receive(m, strike)
        XCTAssertNil(m.mores["c1"], "the control failed: the strike left its MORE answer")
        let again = "The timetable went hourly in April."
        try receive(m, ["type": "more", "id": "c1", "text": again])   // MORE asked again after the strike
        try receive(m, strike)                                         // the link back: the server sends it again
        XCTAssertEqual(m.mores["c1"], .here(again), "a strike sent again took a MORE asked after it")
        LocalSession.flushFeeds()
        XCTAssertEqual(LocalSession.feed(of: session).cards.first?.more, again,
                       "a strike sent again took a MORE asked after it from the feed the phone keeps")

        // A relaunch: the session is one of the day's earlier ones, read from its feed, and the strike comes again.
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let back = AppModel(config: config)
        back.struckAfterEnd(try JSONSerialization.data(withJSONObject: strike), session: session)
        LocalSession.flushFeeds()
        XCTAssertEqual(back.mores["\(session)/c1"], .here(again), "after a relaunch the strike took it again")
        XCTAssertEqual(LocalSession.feed(of: session).cards.first?.more, again,
                       "after a relaunch the strike took it from the feed the phone keeps")
    }

    // MARK: (d3; Astra on 1a756d96, item 6) his notes on the phone

    private static let notesFile = FileManager.default.temporaryDirectory.appendingPathComponent("d3-strike-notes.json")

    /// His notes on the phone at a file of their own; nil: as before.
    private func notesAt(_ file: URL?) {
        try? FileManager.default.removeItem(at: Self.notesFile)
        NoteStore.file = file
    }

    /// Before the span: Ben's card with a note of his, and Wren's with one. Inside it, two notes he typed in CHAT, each
    /// answered by its person's card (with its ref): one more on Wren, one on Juno Vale, whom nobody knew before.
    @MainActor private func notesTyped(_ m: AppModel) throws {
        try receive(m, ["type": "status", "session_id": session, "realm": "personal", "agent": "gregorovich",
                        "canon": "private", "mode": "casual", "ai_out": false, "spend_usd": 0.0, "samples": 0,
                        "say_cards": false, "speaker": false, "strike": true])
        let ben = W21NotesProbes.note("n-ben", "Lends out his canoe in the summer.", minutesAgo: 90)
        let old = W21NotesProbes.note("n-old", "Owes me the memory paper.", minutesAgo: 60)
        let lamp = W21NotesProbes.note("n-lamp", "Her cousin smuggled a brass lamp.", minutesAgo: 0.5)
        try receive(m, W21NotesProbes.personCard("c1", slug: "ben-okafor", name: "Ben Okafor", notes: [ben], count: 1))
        try receive(m, W21NotesProbes.personCard("c2", slug: "wren-ito", name: "Wren Ito", notes: [old], count: 1))
        try receive(m, W21NotesProbes.personCard("c4", slug: "wren-ito", name: "Wren Ito", notes: [lamp, old], count: 2,
                                                 ref: "s1"))
        let juno = W21NotesProbes.note("n-juno", "Carried the brass lamp.", minutesAgo: 0.4)
        try receive(m, W21NotesProbes.personCard("c5", slug: "note-juno-vale", name: "Juno Vale", kind: "noted",
                                                 oneLine: "", notes: [juno], count: 1, ref: "s2"))
        XCTAssertEqual(m.notes.known["wren-ito"]?.notes.map(\.id), ["n-lamp", "n-old"], "the control failed: no note")
        XCTAssertNotNil(m.notes.known["note-juno-vale"], "the control failed: Juno is not kept")
        let disk = try String(contentsOf: Self.notesFile, encoding: .utf8)
        XCTAssertTrue(disk.contains("brass"), "the control failed: notes.json lacks the typed note")
    }

    /// The strike of the span: its two cards, his two typed lines and the two notes they made.
    private func struckNotes() -> [String: Any] {
        ["type": "event", "id": "e9", "kind": "strike", "at": Clock.stamp(Date()), "from": 44.0, "to": 60.0,
         "lines": [], "words": [], "cards": ["c4", "c5"], "refs": ["s1", "s2"], "notes": ["n-lamp", "n-juno"]]
    }

    /// What the strike leaves of his notes, in memory and as a relaunch reads them: Ben and his note whole, Wren with
    /// the note from before the span but no person from the struck card, and nothing of Juno or the brass lamp.
    @MainActor private func assertNotesStruck(_ m: AppModel) throws {
        for (what, store) in [("the phone", m.notes), ("a relaunch", NoteStore(path: Self.notesFile))] {
            XCTAssertEqual(store.known["wren-ito"]?.notes.map(\.id), ["n-old"], "\(what) keeps the struck note")
            XCTAssertEqual(store.known["wren-ito"]?.notesCount, 1, "\(what) counts the struck note")
            XCTAssertNil(store.known["wren-ito"]?.person, "\(what) keeps the person the struck card brought")
            XCTAssertNil(store.known["note-juno-vale"], "\(what) keeps someone noted only in the span")
            XCTAssertEqual(store.known["ben-okafor"]?.notes.map(\.id), ["n-ben"], "\(what) lost a note from before")
            XCTAssertNotNil(store.known["ben-okafor"]?.person, "\(what) lost the person a card before the span brought")
            XCTAssertEqual(Set(store.people.map(\.slug)), ["wren-ito", "ben-okafor"], "\(what): People changed")
        }
        let disk = try String(contentsOf: Self.notesFile, encoding: .utf8).lowercased()
        XCTAssertFalse(disk.contains("brass"), "notes.json keeps the struck note's words")
        XCTAssertFalse(disk.contains("juno"), "notes.json keeps the name he typed in the span")
        XCTAssertTrue(disk.contains("memory paper") && disk.contains("canoe"), "notes.json lost a note from before")
    }

    /// (Astra on 1a756d96, item 6) A note he typed in CHAT inside the span made a person card, and the phone keeps the
    /// notes and the person a card carries for People (`NoteStore`, notes.json). The strike that takes the note
    /// (`notes`) and the card (`cards`) takes them there too, and someone noted only in the span goes whole; a note
    /// and a person card from before the span stay. The same event again changes nothing more.
    @MainActor func testAStrikeTakesAChatNoteOffThePhonesNotes() throws {
        notesAt(Self.notesFile)
        defer { notesAt(nil) }
        let m = try model()
        try notesTyped(m)
        try receive(m, struckNotes())
        try assertNotesStruck(m)
        try receive(m, struckNotes())
        try assertNotesStruck(m)
    }

    /// (item 6) The same when the strike comes after End, the next session under way: the ended session's cards and
    /// notes go from his notes on the phone as at a strike before End.
    @MainActor func testAStrikeAfterEndTakesAChatNoteOffThePhonesNotes() throws {
        notesAt(Self.notesFile)
        defer { notesAt(nil) }
        let m = try model()
        try notesTyped(m)
        LocalSession.flushFeeds()
        m.sessionID = "d3-strike-probe-next"
        m.struckAfterEnd(try JSONSerialization.data(withJSONObject: struckNotes()), session: session)
        try assertNotesStruck(m)
    }

    /// With the server's switch off (no `status.strike`), a strike event is not acted on.
    @MainActor func testWithTheSwitchOffNothingIsStruck() throws {
        let m = try model()
        try room(m, strike: false)
        XCTAssertEqual(m.lines.map(\.id), ["t1", "t2", "t3"])
        XCTAssertEqual(m.cards.map(\.id), ["c1", "c2"])
    }

    /// The phone's own recording of the span goes silent in place: the file keeps its length, and the audio before and
    /// after it is as recorded.
    func testTheRecordingIsSilencedInPlace() throws {
        let store = try LocalSession.begin(startID: "d3-strike", server: URL(string: "ws://127.0.0.1:9/ws")!,
                                           realm: .personal, mode: .casual, agent: "gregorovich", consented: true,
                                           offRecord: false)
        let sound = Data((0..<(16_000 * 4)).flatMap { _ in [UInt8(7), UInt8(1)] })   // 4 s, never silence
        try store.append(sound)
        XCTAssertEqual(try store.silence(from: 16_000, to: 40_000), 24_000)
        let after = try store.read(from: 0, count: 16_000 * 4)
        XCTAssertEqual(after.count, sound.count)
        XCTAssertEqual(after.prefix(32_000), sound.prefix(32_000))
        XCTAssertEqual(after[32_000..<80_000], Data(count: 48_000))
        XCTAssertEqual(after[80_000...], sound[80_000...])
        XCTAssertEqual(try store.silence(from: 70_000, to: 90_000), 0, "past what was recorded: nothing")
    }
}
