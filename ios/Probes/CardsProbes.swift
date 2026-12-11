import XCTest

/// Feedback sent once, and the card opened in full (w7, seat W7 Cards), on the app's model alone: no server, no
/// engine, so nothing goes out and only the messages a probe hands the model come in.
@MainActor
final class CardsProbes: XCTestCase {
    private func model(pause: TimeInterval = 60) -> AppModel {
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
        config.sendPause = pause
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let model = AppModel(config: config)
        model.link = .live
        return model
    }

    private func receive(_ model: AppModel, _ message: [String: Any]) throws {
        model.received(try JSONSerialization.data(withJSONObject: message))
    }

    /// A card came, and he has seen it: (w13) the 0.8 s in which a rating is ignored after the feed moved by itself
    /// (rule 8, proved in W13Probes) is over before he rates it.
    private func card(_ model: AppModel, _ id: String) throws {
        try receive(model, ["type": "card", "id": id, "kind": "question", "text": "Ask about the first cut.",
                            "emitted_at": Clock.stamp()])
        model.feedMovedAt = nil
    }

    private func recorded(_ model: AppModel, _ id: String, _ fields: [String: Any]) throws {
        try receive(model, ["type": "event", "id": "e1", "kind": "react", "target_id": id, "via": "phone"]
            .merging(fields) { $1 })
    }

    func testAReasonSendsOnceAndOnlyTheServersOwnAnswerShowsSent() throws {
        let m = model()
        try card(m, "c1")
        XCTAssertEqual(m.feedbackLine("c1", at: Date()).state, "open")
        m.give(.like, on: "c1")
        XCTAssertEqual(m.sends["c1"]?.state, .choosing)
        XCTAssertFalse(m.feedbackLocked("c1"))
        XCTAssertFalse(m.reasonGiven("c1"), "a side alone still waits for its reason")
        m.give(.excellent, on: "c1")
        let ref = try XCTUnwrap(m.sends["c1"]?.ref)
        XCTAssertEqual(m.sends["c1"]?.state, .sending)
        XCTAssertTrue(m.feedbackLocked("c1"))
        XCTAssertTrue(ref.count <= 64 && ref.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber) }, ref)
        m.give(.dislike, on: "c1")
        m.give(.miss, on: "c1")
        XCTAssertEqual(m.feedback["c1"], .excellent, "once on its way, it is not changed")
        XCTAssertEqual(m.sends["c1"]?.ref, ref)
        // Another react on the same card (a lens, the web panel) or another ref is not the answer to this one.
        try recorded(m, "c1", ["verdict": "excellent", "ref": "other"])
        try recorded(m, "c2", ["verdict": "excellent", "ref": ref])
        XCTAssertEqual(m.sends["c1"]?.state, .sending)
        try recorded(m, "c1", ["verdict": "excellent", "ref": ref])
        XCTAssertEqual(m.sends["c1"]?.state, .sent)
        XCTAssertEqual(m.feedbackLine("c1", at: Date()).text, "Sent: Like · Excellent")
        m.give(.useful, on: "c1")
        XCTAssertEqual(m.feedback["c1"], .excellent)
    }

    func testAServerThatEchoesNoRefIsMatchedByItsVerdictViaPhone() throws {
        let m = model()
        try card(m, "c1")
        m.give(.dislike, on: "c1")
        m.give(.tooBasic, on: "c1")
        try recorded(m, "c1", ["verdict": "too_basic", "via": "g2"])
        try recorded(m, "c1", ["verdict": "like"])
        XCTAssertEqual(m.sends["c1"]?.state, .sending)
        try recorded(m, "c1", ["verdict": "too_basic"])
        XCTAssertEqual(m.feedbackLine("c1", at: Date()).text, "Sent: Don't like · Too basic")
    }

    func testASideAloneGoesAfterThePauseOrAtASecondTap() async throws {
        let m = model(pause: 3)
        for id in ["c1", "c2"] { try card(m, id) }
        m.give(.like, on: "c1")
        try await Task.sleep(for: .seconds(2))
        m.give(.dislike, on: "c1")              // the other side in the wait replaces it and starts the wait afresh
        try await Task.sleep(for: .seconds(1.5))    // past the first side's wait, well inside the second's
        XCTAssertEqual(m.sends["c1"]?.state, .choosing, "the first side's wait must not send the second")
        try await Task.sleep(for: .seconds(3))
        XCTAssertEqual(m.sends["c1"]?.state, .sending)
        XCTAssertEqual(m.sends["c1"]?.verdict, .dislike)
        XCTAssertTrue(m.reasonGiven("c1"), "a side that has gone is an answer")
        m.give(.like, on: "c2")
        m.give(.like, on: "c2")
        XCTAssertEqual(m.sends["c2"]?.state, .sending)
        XCTAssertEqual(m.sends["c2"]?.words, "Like")
    }

    func testOnceTheSessionIsEndingASideGoesAtOnce() throws {
        let m = model()
        try card(m, "c1")
        m.ending = true
        m.give(.like, on: "c1")
        XCTAssertEqual(m.sends["c1"]?.state, .sending, "no wait outlives an end")
    }

    func testItSaysWhyItHasNotGone() async throws {
        let m = model()
        m.answerWait = 0.5
        try card(m, "c1")
        m.give(.useful, on: "c1")
        let ref = try XCTUnwrap(m.sends["c1"]?.ref)
        try await Task.sleep(for: .seconds(1.5))
        XCTAssertEqual(m.feedbackLine("c1", at: Date()).text, "Sending: Like · Useful", "it has not gone out yet")
        m.feedbackWent("other")
        m.feedbackWent(ref)
        try await Task.sleep(for: .seconds(1.5))
        XCTAssertEqual(m.feedbackLine("c1", at: Date()).text, "Not sent yet: no answer from the server")
        m.feedbackWent(ref)                     // sent again on the same link: still unanswered
        XCTAssertEqual(m.feedbackLine("c1", at: Date()).text, "Not sent yet: no answer from the server")
        m.linkChanged(.reconnecting)
        XCTAssertTrue(m.feedbackLine("c1", at: Date()).text.hasPrefix("Not sent yet: no link"))
        m.linkChanged(.live)
        XCTAssertEqual(m.feedbackLine("c1", at: Date()).text, "Sending: Like · Useful", "a new link, a new wait")
        XCTAssertEqual(m.sends["c1"]?.ref, ref)
        try receive(m, ["type": "error", "code": "unknown_id", "message": "no such card", "ref": "other"])
        XCTAssertEqual(m.sends["c1"]?.state, .sending)
        try receive(m, ["type": "error", "code": "unknown_id", "message": "no such card", "ref": ref])
        XCTAssertEqual(m.feedbackLine("c1", at: Date()).text, "Not sent: no such card")
        XCTAssertEqual(m.feedbackLine("c1", at: Date()).state, "failed")
    }

    /// (w13) A person card is `rendered` once it has been seen with its photo drawn or its wait out: seen while the
    /// photo loads, it waits; a card of words is rendered when its page opens.
    func testAPersonCardWaitsForItsPhotoAndAPageRendersItsCard() throws {
        let m = model()
        try receive(m, ["type": "card", "id": "p1", "kind": "person", "text": "Mara", "emitted_at": Clock.stamp(),
                        "photo_url": "/people/mara/photo", "person": ["slug": "mara", "name": "Mara"]])
        try card(m, "c2")
        m.photos["p1"] = .loading
        m.seen("p1")
        XCTAssertFalse(m.hasReported("p1"), "its photo is still on its way")
        XCTAssertFalse(m.hasReported("c2"), "not seen yet")
        m.openPage("c2")
        XCTAssertTrue(m.hasReported("c2"))
        XCTAssertEqual(m.page, "c2")
    }

    /// (w13) Under a card's page nothing in the feed moves: a card that arrives is counted, and CLOSE returns to the
    /// card he opened.
    func testOpeningAndClosingAPageChangesNothingUnderIt() throws {
        let m = model()
        for id in ["c1", "c2", "c3"] { try card(m, id) }
        XCTAssertEqual(m.surfaced, "c3")
        m.openPage("c3")
        XCTAssertEqual(m.pageCard?.id, "c3")
        XCTAssertTrue(m.cards[2].read)
        try card(m, "c4")
        XCTAssertEqual(m.surfaced, "c3", "the feed does not move under a page")
        XCTAssertEqual(m.missed, 1)
        m.closePage()
        XCTAssertNil(m.page)
        XCTAssertEqual(m.surfaced, "c3")
        m.jumpToLatest()
        XCTAssertEqual(m.surfaced, "c4")
        XCTAssertEqual(m.missed, 0)
        m.openPage("nothing")
        XCTAssertNil(m.page)
    }

    func testAPersonCardAsTheServerSendsItWithAndWithoutTheW7Fields() throws {
        let m = model()
        let base: [String: Any] = ["slug": "mara", "name": "Mara Quillfeather", "one_line": "Runs a lab.",
                                   "look_for": "", "openers": ["Why?"]]
        let more: [String: Any] = [
            "listed_as": "Director", "track": "Commons", "handles": "@mara", "lately": "Shipped a paper.",
            "status": "not coming", "status_note": "The organiser said so.",
            "talks": [["starts_at": "2026-12-05T11:10:00-08:00", "ends_at": "2026-12-05T11:40:00-08:00",
                       "stage": "Stage 2", "title": "Shared memory", "description": "What a team remembers.",
                       "url": "https://example.org/schedule/1"]],
            "site_profile": ["line": "Founder", "about": "One.\n\nTwo.",
                             "links": ["https://example.org", "javascript:alert(1)", "not a link"],
                             "url": "https://example.org/people/1"],
        ]
        for (id, person) in [("c1", base.merging(more) { $1 }), ("c2", base)] {
            try receive(m, ["type": "card", "id": id, "kind": "person", "text": "Mara", "heard": "introduced",
                            "person": person, "emitted_at": Clock.stamp()])
        }
        let full = try XCTUnwrap(m.cards[0].person)
        XCTAssertEqual(m.cards[0].subject, "Mara Quillfeather")
        XCTAssertEqual(m.cards[0].heard, "introduced")
        XCTAssertEqual([full.status, full.statusNote, full.lately], ["not coming", "The organiser said so.",
                                                                     "Shipped a paper."])
        XCTAssertEqual(full.talks.first?.description, "What a team remembers.")
        XCTAssertEqual(full.siteProfile?.about, "One.\n\nTwo.")
        // (w12) Their keys: the profile and the talk's page first, then their own site; nothing that is not a web page.
        XCTAssertEqual(PersonLinks.of(full).map { "\($0.kind.rawValue) \($0.url.absoluteString)" },
                       ["profile https://example.org/people/1", "schedule https://example.org/schedule/1",
                        "site https://example.org"])
        let bare = try XCTUnwrap(m.cards[1].person)
        XCTAssertNil(bare.status)
        XCTAssertNil(bare.siteProfile)
        XCTAssertEqual(PersonLinks.of(bare), [])
    }
}
