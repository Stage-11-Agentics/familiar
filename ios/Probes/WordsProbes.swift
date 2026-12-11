import XCTest

/// The phone's own words on screen (`WordsOnScreen`): Atlas's line takes their place. The word times are those the
/// real recognizer gave in the first W6 run on Atlas (Nov 30), where volatile words outlived the line that held them.
final class WordsProbes: XCTestCase {
    private func words(_ items: [(String, Double, Double)]) -> [HeardWord] {
        items.map { HeardWord(text: $0.0, start: $0.1, end: $0.2) }
    }

    private func volatile(_ items: [(String, Double, Double)]) -> WordsResult {
        WordsResult(words: words(items), final: false, start: items.first?.1 ?? 0, end: items.last?.2 ?? 0)
    }

    func testLineTakesThePlaceOfVolatileWordsThatRunLate() {
        var screen = WordsOnScreen()
        // Volatile words reaching into the silence after "farming", their times stretched to 5.6 s.
        screen.take(volatile([("Good", 0.48, 0.9), (" morning", 0.9, 1.5), (" and", 1.5, 1.8), (" welcome", 1.8, 2.4),
                              (" to", 2.4, 2.6), (" the", 2.6, 2.9), (" session", 2.9, 3.3), (" on", 3.3, 3.55),
                              (" the", 3.55, 3.84), (" futureuture", 3.84, 4.72), (" of", 4.72, 4.94),
                              (" Farming.", 4.94, 5.6)]))
        screen.cover("Good morning, and welcome to the session on the future of farming.", until: 4.14)
        XCTAssertEqual(screen.shown.settled, "")
        XCTAssertEqual(screen.shown.volatile, "", "the line's own words must not stay beside it")
    }

    func testNextSentenceStaysUntilItsLine() {
        var screen = WordsOnScreen()
        screen.take(WordsResult(words: words([("Good", 0.48, 0.8), (" farming.", 3.84, 4.5)]), final: true,
                                start: 0.48, end: 4.56))
        screen.take(volatile([(" Our", 4.56, 5.27), (" 1st", 5.27, 5.97), (" speaker", 5.97, 7.39)]))
        screen.cover("Good morning, and welcome to the session on the future of farming.", until: 4.14)
        XCTAssertEqual(screen.shown.settled, "")
        XCTAssertEqual(screen.shown.volatile, " Our 1st speaker")
    }

    func testFinalDropsTheVolatileWordsBeforeIt() {
        var screen = WordsOnScreen()
        screen.take(volatile([(" Please", 20.5, 21.25), (" the", 24.63, 24.99), (" panel", 24.99, 25.53),
                              (" at", 25.53, 25.79), (" four.", 25.79, 26.33)]))
        screen.cover("Please bring your questions about pancakes to the panel at 4.", until: 25.081)
        XCTAssertEqual(screen.shown.volatile, "", "`four` ends the line that says `4`")
        screen.take(WordsResult(words: words([(" Please", 21.04, 21.5), (" at", 24.7, 24.88), (" four.", 24.88, 25.3)]),
                                final: true, start: 21.04, end: 25.42))
        XCTAssertEqual(screen.shown.settled, "")
        XCTAssertEqual(screen.shown.volatile, "", "a final leaves no volatile word behind")
    }

    func testLineEndingInShortWordsStillTakesTheirPlace() {
        var screen = WordsOnScreen()
        screen.take(volatile([(" Please", 30.0, 30.6), (" bring", 30.6, 31.1), (" your", 31.1, 31.5),
                              (" questions", 31.5, 32.4), (" about", 32.4, 32.9), (" pancakes", 32.9, 33.9),
                              (" to", 33.9, 34.2), (" me.", 34.2, 34.9)]))
        screen.cover("Please bring your questions about pancakes to me.", until: 33.2)
        XCTAssertEqual(screen.shown.volatile, "", "`to me` are too short to anchor; `pancakes` and the two after it go")
        screen.take(volatile([(" Please", 30.0, 30.6), (" pancakes", 32.9, 33.9), (" to", 33.9, 34.2),
                              (" me.", 34.2, 34.6), (" Thanks", 34.6, 35.8)]))
        XCTAssertEqual(screen.shown.volatile, " Thanks", "a word after the line's own stays")
    }

    func testWordsBeforeAnyLineShowWhole() {
        var screen = WordsOnScreen()
        screen.take(WordsResult(words: words([("Good", 0.48, 0.8), (" morning.", 0.8, 1.26)]), final: true,
                                start: 0.48, end: 1.26))
        screen.take(volatile([(" The", 1.26, 2.0), (" talk", 2.0, 3.0)]))
        XCTAssertEqual(screen.shown.settled, "Good morning.")
        XCTAssertEqual(screen.shown.volatile, " The talk")
        screen.clear()
        XCTAssertEqual(screen.shown.settled + screen.shown.volatile, "")
    }

    func testKeysAndSplit() {
        XCTAssertEqual(HeardWord.keys("panel at 4."), ["panel", "at", "four"])
        XCTAssertEqual(HeardWord.key(" Farming."), "farming")
        XCTAssertEqual(HeardWord.key("1st"), "first")
        let split = SpeechWords.split(" The 1st talk", start: 1, end: 4)
        XCTAssertEqual(split.map(\.text), [" The", " 1st", " talk"])
        XCTAssertEqual(split.first?.start, 1)
        XCTAssertEqual(split.last?.end ?? 0, 4, accuracy: 1e-9)
    }

    func testRelayWireRoundTrips() throws {
        let events: [WordsEvent] = [.status(.listening("on device · en_US")), .status(.unavailable("no model")),
                                    .result(volatile([(" The", 1, 2)]))]
        for event in events {
            let data = try JSONEncoder().encode(event.wire)
            XCTAssertEqual(WordsEvent(try JSONDecoder().decode(WordsEvent.Wire.self, from: data)), event)
        }
    }
}
