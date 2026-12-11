import SwiftUI
import UIKit
import XCTest

/// *(w21)* His notes on people (PROTOCOL.md, "The iPhone app", w21): a NOTE key on every person card (file person, met,
/// noted) that opens the field; SAVE shows the note on the card at once as sending and sends `note` `{slug, name, text,
/// at, ref}` on a link of its own; the server's person card with the ref keeps it; a server without notes (`error`
/// `bad_message`, "unknown message type 'note'") leaves it saved on the phone, and it goes again; offline it is kept
/// across a relaunch and goes when the link returns; People lists the met and the noted; a person answered in a
/// conversation has NOTE; a card offered to pick fills the field. Fake people only. Pictures go to
/// `/tmp/familiar-shots/w21-notes-*.png` on the machine running the simulator.
/// Run: `checks/on_atlas.sh ../ios/probe.py W21NotesProbes`.
@MainActor
final class W21NotesProbes: XCTestCase {
    nonisolated(unsafe) private var room: URL!
    nonisolated(unsafe) private var file: URL!

    override func setUpWithError() throws {
        try super.setUpWithError()
        room = try W18.setUp("w21-notes")
        file = FileManager.default.temporaryDirectory.appendingPathComponent("w21-notes-\(UUID().uuidString).json")
        NoteStore.file = file
        NoteStore.sending = false
        NoteStore.fetching = false
        NoteStore.answerWait = 2
        NoteStore.retryGap = 1
    }

    override func tearDown() {
        W18.tearDown(room)
        if let file { try? FileManager.default.removeItem(at: file) }
        NoteStore.file = nil
        NoteStore.sending = false
        NoteStore.fetching = false
        NoteStore.answerWait = 10
        NoteStore.retryGap = 30
        NoteStore.failNextWrite = false
        super.tearDown()
    }

    // MARK: fixtures (fake people)

    static func personCard(_ id: String, slug: String, name: String, kind: String? = nil,
                           oneLine: String = "Builds memory tools for agents.", openers: [String] = [],
                           notes: [[String: Any]]? = nil, count: Int? = nil, ref: String? = nil,
                           pick: String? = nil) -> [String: Any] {
        var person: [String: Any] = ["slug": slug, "name": name, "one_line": oneLine, "openers": openers]
        if let kind { person["kind"] = kind }
        if let notes { person["notes"] = notes }
        if let count { person["notes_count"] = count }
        var msg: [String: Any] = ["type": "card", "id": id, "kind": "person", "text": name,
                                  "emitted_at": Clock.stamp(), "person": person, "heard": "mentioned"]
        if let ref { msg["ref"] = ref }
        if let pick { msg["note_pick"] = ["text": pick] }
        return msg
    }

    static func note(_ id: String, _ text: String, minutesAgo: Double) -> [String: Any] {
        ["id": id, "at": Clock.stamp(Date().addingTimeInterval(-minutesAgo * 60)), "text": text]
    }

    private func receive(_ m: AppModel, _ msg: [String: Any]) {
        m.received(try! JSONSerialization.data(withJSONObject: msg))
        m.feedMovedAt = nil
    }

    private func model(_ server: URL = URL(string: "ws://127.0.0.1:9/ws")!) -> AppModel {
        AppModel(config: W18.config(room, server: server))
    }

    /// Every `note` the fake server heard on the note links (a link's first message is its hello), in order.
    private func notesHeard(_ server: FakeServer) -> [[String: Any]] {
        (server.greetings + server.messages("")).filter { $0["type"] as? String == "note" }
    }

    private func person(_ m: AppModel, _ id: String) throws -> Person {
        try XCTUnwrap(m.cards.first { $0.id == id }?.person, "no person card \(id)")
    }

    /// The element with this identifier, reached as VoiceOver and XCTest reach it (ScheduleProbes' walk): accessibility
    /// elements, a scroll view's automation elements, and subviews.
    static func find(_ id: String, in root: NSObject) -> NSObject? {
        var visited = Set<ObjectIdentifier>()
        func walk(_ node: NSObject) -> NSObject? {
            guard visited.insert(ObjectIdentifier(node)).inserted else { return nil }
            if node.responds(to: Selector(("accessibilityIdentifier"))),
               node.value(forKey: "accessibilityIdentifier") as? String == id { return node }
            var kids = (node.accessibilityElements as? [NSObject]) ?? []
            if kids.isEmpty {
                let count = node.accessibilityElementCount()
                if count > 0, count != NSNotFound {
                    kids = (0..<count).compactMap { node.accessibilityElement(at: $0) as? NSObject }
                }
            }
            if node.responds(to: Selector(("automationElements"))),
               let more = node.value(forKey: "automationElements") as? [NSObject] { kids += more }
            if let view = node as? UIView { kids += view.subviews }
            for kid in kids { if let found = walk(kid) { return found } }
            return nil
        }
        return walk(root)
    }

    /// A person's card as the feed draws it, hosted alone (TalkSignalProbes' way: a hostless bundle does not hand a
    /// scroll view's content to the accessibility walk).
    private func feedCard(_ m: AppModel, _ slug: String) throws -> UIWindow {
        let entry = try XCTUnwrap(m.feed.first { $0.card.person?.slug == slug }, "no feed card for \(slug)")
        let window = W18.host(FeedCard(entry: entry, model: m))
        W18.settle(0.4)
        return window
    }

    /// A card's page body (what CardPage scrolls), hosted alone.
    private func pageBody(_ m: AppModel, _ id: String) throws -> UIWindow {
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == id }, "no feed card \(id)")
        let window = W18.host(CardBody(card: entry.card, model: m, key: entry.key))
        W18.settle(0.4)
        return window
    }

    // MARK: the NOTE key

    /// A NOTE key on every person card in the feed (a file person, a stranger met, someone only noted) and on a
    /// person's page; it opens the field for that person; CANCEL closes it with nothing kept.
    func testEveryPersonCardHasANoteKeyThatOpensTheField() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        receive(m, Self.personCard("p1", slug: "mara-vance", name: "Mara Vance", openers: ["Ask about tide tables."]))
        receive(m, Self.personCard("p2", slug: "met-wren", name: "Wren Ito", kind: "met",
                                   oneLine: "Met Fri 3:42 PM: builds memory tools for agents."))
        receive(m, Self.personCard("p3", slug: "note-dana-kole", name: "Dana Kole", kind: "noted",
                                   notes: [Self.note("n-1", "Wants to compare notes on kite knots.", minutesAgo: 5)],
                                   count: 1))
        for (slug, name) in [("mara-vance", "Mara Vance"), ("met-wren", "Wren Ito"), ("note-dana-kole", "Dana Kole")] {
            let window = try feedCard(m, slug)
            defer { window.isHidden = true }
            let key = try XCTUnwrap(Self.find("person.\(slug).note", in: window), "no NOTE key on \(name)'s card")
            XCTAssertEqual(key.accessibilityLabel, "Note on \(name)")
            XCTAssertTrue(key.accessibilityActivate(), "NOTE did not activate on \(name)'s card")
            XCTAssertEqual(m.noteTarget?.slug, slug, "NOTE on \(name)'s card opened the field for someone else")
            XCTAssertEqual(m.noteTarget?.name, name)
            XCTAssertEqual(m.noteTarget?.text, "", "the field opened with words in it")
            m.cancelNote()
            XCTAssertNil(m.noteTarget, "CANCEL left the field open")
        }
        XCTAssertTrue(m.notes.drafts.isEmpty, "CANCEL kept a note")
        // The noted person's newest note shows on their card in the feed, in an opener's place.
        let window = try feedCard(m, "note-dana-kole")
        defer { window.isHidden = true }
        let line = try XCTUnwrap(Self.find("person.note-dana-kole.notes", in: window), "no note on the noted card")
        XCTAssertEqual(line.accessibilityLabel, "Wants to compare notes on kite knots.")
        XCTAssertEqual(line.accessibilityValue, "kept")

        // On a person's page: NOTES with NOTE at its head.
        let page = try pageBody(m, "p3")
        defer { page.isHidden = true }
        let full = try XCTUnwrap(Self.find("full.note", in: page), "no NOTE key on the person's page")
        XCTAssertEqual(Self.find("full.notes", in: page)?.accessibilityValue, "1")
        XCTAssertEqual(Self.find("full.note.0", in: page)?.accessibilityLabel, "Wants to compare notes on kite knots.")
        XCTAssertTrue(full.accessibilityActivate())
        XCTAssertEqual(m.noteTarget?.slug, "note-dana-kole")
    }

    /// The field: SAVE with no words keeps nothing and stays; with words it closes, and the note is on the card at once
    /// as sending, before any link (none here).
    func testTheFieldSavesAndTheNoteShowsAtOnceAsSending() throws {
        try W18.enableAccessibility()
        let m = model()
        receive(m, Self.personCard("p1", slug: "met-wren", name: "Wren Ito", kind: "met"))
        let wren = try person(m, "p1")
        m.openNote(wren)
        XCTAssertFalse(m.saveNote("   \n "), "SAVE with no words kept a note")
        XCTAssertNotNil(m.noteTarget, "SAVE with no words closed the field")
        // The field's own SAVE key saves what the field holds (here the words it opened with), trimmed.
        m.openNote(wren, prefill: "  Wants to meet again Saturday; works on agent memory.  ")
        let target = try XCTUnwrap(m.noteTarget)
        let window = W18.host(NoteEditor(model: m, target: target))
        defer { window.isHidden = true }
        W18.settle(0.4)
        XCTAssertNotNil(Self.find("note.view", in: window), "no field")
        XCTAssertEqual(Self.find("note.name", in: window)?.accessibilityLabel, "Wren Ito")
        XCTAssertNotNil(Self.find("note.cancel", in: window), "no CANCEL")
        let save = try XCTUnwrap(Self.find("note.save", in: window), "no SAVE")
        XCTAssertTrue(save.accessibilityActivate(), "SAVE did not activate")
        XCTAssertTrue(W18.wait(1) { m.noteTarget == nil }, "SAVE did not close the field")
        let shown = m.notesShown(wren)
        XCTAssertEqual(shown.count, 1)
        XCTAssertEqual(shown.first?.text, "Wants to meet again Saturday; works on agent memory.", "the words were not trimmed")
        XCTAssertEqual(shown.first?.state, .waiting, "the note is not shown as on its way")
        XCTAssertEqual(NoteTime.head(try XCTUnwrap(shown.first)).hasSuffix("SENDING"), true)
        // Over the limit: cut to 1,000 characters.
        m.openNote(wren)
        XCTAssertTrue(m.saveNote(String(repeating: "a", count: 1_200)))
        XCTAssertEqual(m.notes.drafts.last?.text.count, NoteStore.maxLength)
    }

    // MARK: the wire

    /// SAVE sends `note` {slug, name, text, at, ref} on a link of its own (no session); the server's person card with
    /// that ref keeps it: the card's notes are the server's, nothing waits, and the copy on disk holds no draft.
    func testSaveSendsTheNoteAndTheServersCardKeepsIt() throws {
        NoteStore.sending = true
        let server = try FakeServer()
        defer { server.close() }
        let m = model(server.url)
        receive(m, Self.personCard("p1", slug: "mara-vance", name: "Mara Vance"))
        let mara = try person(m, "p1")
        m.openNote(mara)
        XCTAssertTrue(m.saveNote("Ask her about the harbour tide tables."))
        XCTAssertEqual(m.notesShown(mara).first?.state, .waiting)
        XCTAssertTrue(W18.wait(5) { self.notesHeard(server).count == 1 }, "no `note` reached the server")
        let sent = try XCTUnwrap(notesHeard(server).first)
        XCTAssertEqual(sent["slug"] as? String, "mara-vance")
        XCTAssertEqual(sent["name"] as? String, "Mara Vance")
        XCTAssertEqual(sent["text"] as? String, "Ask her about the harbour tide tables.")
        let ref = try XCTUnwrap(sent["ref"] as? String)
        XCTAssertNotNil(ref.range(of: "^[A-Za-z0-9_-]{1,64}$", options: .regularExpression), "a bad ref: \(ref)")
        let at = try XCTUnwrap((sent["at"] as? String).flatMap(Clock.parse), "no `at`, or one that does not parse")
        XCTAssertLessThan(abs(at.timeIntervalSinceNow), 10)
        XCTAssertNil(server.greetings.first { $0["type"] as? String == "start" }, "a note started a session")
        XCTAssertEqual(Set(sent.keys), ["type", "slug", "name", "text", "at", "ref"], "fields beyond the brief: \(sent.keys)")

        server.send(Self.personCard("c7", slug: "mara-vance", name: "Mara Vance",
                                    notes: [["id": "n-a1", "at": sent["at"]!, "text": "Ask her about the harbour tide tables."],
                                            Self.note("n-a0", "Spoke at the morning plenary.", minutesAgo: 90)],
                                    count: 2, ref: ref), to: "")
        XCTAssertTrue(W18.wait(5) { m.notes.drafts.isEmpty }, "the server's card did not keep the note")
        let shown = m.notesShown(mara)
        XCTAssertEqual(shown.map(\.id), ["n-a1", "n-a0"], "the card does not show the server's notes, newest first")
        XCTAssertEqual(shown.map(\.state), [.kept, .kept])
        XCTAssertEqual(m.notesCount(mara), 2)
        XCTAssertTrue(W18.wait(4) { !m.notes.linking }, "the link stayed open")
        XCTAssertEqual(m.notes.last, "kept 1")
        let copy = try XCTUnwrap(NoteStore.read(file))
        XCTAssertTrue(copy.drafts.isEmpty, "the copy on disk still holds the note as waiting")
        XCTAssertEqual(copy.known["mara-vance"]?.notes.count, 2, "the copy on disk lost the server's notes")
    }

    /// Today's server, without notes: `error` `bad_message` "unknown message type 'note'" with no ref, the link open.
    /// The note stays on the phone, its card says so in his words, it is on disk; the next front sends it again, and
    /// a server with notes keeps it.
    func testAServerWithoutNotesLeavesItSavedOnThePhoneAndItGoesAgain() throws {
        try W18.enableAccessibility()
        NoteStore.sending = true
        let server = try FakeServer()
        defer { server.close() }
        let m = model(server.url)
        receive(m, Self.personCard("p1", slug: "met-wren", name: "Wren Ito", kind: "met"))
        let wren = try person(m, "p1")
        m.openNote(wren)
        XCTAssertTrue(m.saveNote("Introduce him to the memory group."))
        XCTAssertTrue(W18.wait(5) { self.notesHeard(server).count == 1 }, "no `note` reached the server")
        server.send(["type": "error", "code": "bad_message", "message": "unknown message type 'note'"], to: "")
        XCTAssertTrue(W18.wait(5) { m.notes.drafts.first?.state == .oldServer }, "the old server's answer was not read")
        XCTAssertTrue(W18.wait(4) { !m.notes.linking })
        XCTAssertEqual(m.notes.last, "old server")
        let shown = try XCTUnwrap(m.notesShown(wren).first)
        XCTAssertEqual(shown.text, "Introduce him to the memory group.")
        XCTAssertEqual(shown.state, .oldServer)
        XCTAssertEqual(shown.stateLine, "Saved on the phone; reaches Familiar after the next update")
        XCTAssertEqual(NoteStore.read(file)?.drafts.first?.state, .oldServer, "not kept on disk")
        let page = try pageBody(m, "p1")
        defer { page.isHidden = true }
        XCTAssertEqual(Self.find("full.note.0", in: page)?.accessibilityValue, "old_server")
        // Nothing goes again by itself (no timer hammers an old server) ...
        W18.settle(2.5)
        XCTAssertEqual(notesHeard(server).count, 1, "the note went again by itself to a server that takes none")
        // ... but at the front, after an update, it goes, and is kept.
        m.foregrounded()
        XCTAssertTrue(W18.wait(5) { self.notesHeard(server).count == 2 }, "the front did not send the note again")
        let again = try XCTUnwrap(notesHeard(server).last)
        XCTAssertEqual(again["ref"] as? String, m.notes.drafts.first?.ref, "it went again under another ref")
        server.send(Self.personCard("c2", slug: "met-wren", name: "Wren Ito", kind: "met",
                                    notes: [["id": "n-w1", "at": again["at"]!, "text": "Introduce him to the memory group."]],
                                    count: 1, ref: again["ref"] as? String), to: "")
        XCTAssertTrue(W18.wait(5) { m.notes.drafts.isEmpty }, "the updated server's card did not keep it")
        XCTAssertEqual(m.notesShown(wren).first?.state, .kept)
    }

    /// Offline: the note waits on disk; a relaunch shows it on the card as sending and sends it when the link returns
    /// (the front); a server with FAMILIAR_NOTES off answers nothing, and the note waits and goes again.
    func testOfflineTheNoteSurvivesARelaunchAndGoesWhenTheLinkReturns() throws {
        NoteStore.sending = true
        let offline = model()                       // nothing listens there
        receive(offline, Self.personCard("p1", slug: "mara-vance", name: "Mara Vance"))
        offline.openNote(try person(offline, "p1"))
        XCTAssertTrue(offline.saveNote("Owes me the tide table paper."))
        XCTAssertTrue(W18.wait(5) { !offline.notes.linking && offline.notes.last.hasPrefix("failed") },
                      "the failed link was not noted: \(offline.notes.last)")
        let ref = try XCTUnwrap(offline.notes.drafts.first?.ref)
        XCTAssertEqual(offline.notes.drafts.first?.state, .waiting)

        // A relaunch: a new model reads the copy on disk; the note is on Mara's card before any link.
        let server = try FakeServer()
        defer { server.close() }
        let m = model(server.url)
        XCTAssertEqual(m.notes.drafts.map(\.ref), [ref], "the relaunch lost the note")
        let mara = Person(slug: "mara-vance", name: "Mara Vance", oneLine: "", lookFor: "", openers: [], photo: nil)
        XCTAssertEqual(m.notesShown(mara).first?.state, .waiting)
        // FAMILIAR_NOTES off: the server answers nothing; the note goes again after the wait.
        m.foregrounded()
        XCTAssertTrue(W18.wait(5) { self.notesHeard(server).count == 1 }, "the front did not send the waiting note")
        XCTAssertEqual(notesHeard(server).first?["ref"] as? String, ref, "the relaunch sent it under another ref")
        XCTAssertTrue(W18.wait(8) { self.notesHeard(server).count >= 2 }, "a note with no answer never went again")
        XCTAssertEqual(m.notes.drafts.first?.state, .waiting)
        server.send(Self.personCard("c1", slug: "mara-vance", name: "Mara Vance",
                                    notes: [Self.note("n-m1", "Owes me the tide table paper.", minutesAgo: 0)],
                                    count: 1, ref: ref), to: "")
        XCTAssertTrue(W18.wait(5) { m.notes.drafts.isEmpty }, "the answer did not keep it")
    }

    /// An `error` carrying the note's ref refuses it: shown as not kept, with why, and never sent again.
    func testAnErrorWithTheRefRefusesTheNote() throws {
        NoteStore.sending = true
        let server = try FakeServer()
        defer { server.close() }
        let m = model(server.url)
        receive(m, Self.personCard("p1", slug: "mara-vance", name: "Mara Vance"))
        m.openNote(try person(m, "p1"))
        XCTAssertTrue(m.saveNote("A note."))
        XCTAssertTrue(W18.wait(5) { self.notesHeard(server).count == 1 })
        let ref = try XCTUnwrap(notesHeard(server).first?["ref"] as? String)
        server.send(["type": "error", "code": "bad_message", "message": "a note is 1 to 1000 characters", "ref": ref], to: "")
        XCTAssertTrue(W18.wait(5) { m.notes.drafts.first?.state == .refused })
        XCTAssertEqual(m.notes.drafts.first?.why, "a note is 1 to 1000 characters")
        m.foregrounded()
        W18.settle(1)
        XCTAssertEqual(notesHeard(server).count, 1, "a refused note went again")
    }

    /// (Merge's review of 624d310e, item 2) Two notes with the same words are two notes: a card holding a note with
    /// those words keeps neither; the first's receipt (its `ref`) keeps the first alone; the second, saved while the
    /// first's answer was on its way, still goes and is kept by its own receipt.
    func testTwoNotesWithTheSameWordsAreTwoNotes() throws {
        NoteStore.sending = true
        let server = try FakeServer()
        defer { server.close() }
        let m = model(server.url)
        receive(m, Self.personCard("p1", slug: "mara-vance", name: "Mara Vance"))
        let mara = try person(m, "p1")
        m.openNote(mara)
        XCTAssertTrue(m.saveNote("Bring the spare kite line."))
        XCTAssertTrue(W18.wait(5) { self.notesHeard(server).count == 1 }, "the first note did not go")
        let first = try XCTUnwrap(notesHeard(server).first?["ref"] as? String)
        m.openNote(mara)
        XCTAssertTrue(m.saveNote("Bring the spare kite line."))
        XCTAssertEqual(m.notes.drafts.count, 2, "the second note with the same words was not kept")
        let second = try XCTUnwrap(m.notes.drafts.first { $0.ref != first }?.ref)

        receive(m, Self.personCard("c8", slug: "mara-vance", name: "Mara Vance",
                                   notes: [["id": "n-s1", "at": Clock.stamp(), "text": "Bring the spare kite line."]],
                                   count: 1))
        XCTAssertEqual(m.notes.drafts.count, 2, "a card with the same words took a note it never answered")

        var receipt = Self.personCard("c9", slug: "mara-vance", name: "Mara Vance",
                                      notes: [["id": "n-s1", "at": Clock.stamp(), "text": "Bring the spare kite line."]],
                                      count: 1, ref: first)
        receipt["note_id"] = "n-s1"
        server.send(receipt, to: "")
        XCTAssertTrue(W18.wait(5) { m.notes.drafts.map(\.ref) == [second] }, "the first's receipt took the second too")
        XCTAssertTrue(W18.wait(8) { self.notesHeard(server).contains { $0["ref"] as? String == second } },
                      "the second note never went")
        receipt = Self.personCard("c10", slug: "mara-vance", name: "Mara Vance",
                                  notes: [["id": "n-s2", "at": Clock.stamp(), "text": "Bring the spare kite line."],
                                          ["id": "n-s1", "at": Clock.stamp(Date().addingTimeInterval(-5)),
                                           "text": "Bring the spare kite line."]],
                                  count: 2, ref: second)
        receipt["note_id"] = "n-s2"
        server.send(receipt, to: "")
        XCTAssertTrue(W18.wait(5) { m.notes.drafts.isEmpty }, "the second's receipt did not keep it")
        XCTAssertEqual(m.notesShown(mara).map(\.id), ["n-s2", "n-s1"], "two notes with the same words do not both show")
    }

    /// (Merge's review, items 1 and 3) A note the phone cannot write (its storage full) is not kept and the field stays
    /// open with his words, saying so; SAVE again with the disk back keeps it. The copy is kept out of iCloud Backup.
    func testAFailedWriteKeepsTheFieldOpenAndSaysSo() throws {
        try W18.enableAccessibility()
        let m = model()
        receive(m, Self.personCard("p1", slug: "met-wren", name: "Wren Ito", kind: "met"))
        m.openNote(try person(m, "p1"), prefill: "Bring the spare kite line.")
        let target = try XCTUnwrap(m.noteTarget)
        let window = W18.host(NoteEditor(model: m, target: target))
        defer { window.isHidden = true }
        W18.settle(0.4)
        XCTAssertEqual(Self.find("note.hint", in: window)?.accessibilityValue, "", "the field says a save failed at once")
        NoteStore.failNextWrite = true
        XCTAssertTrue(try XCTUnwrap(Self.find("note.save", in: window)).accessibilityActivate())
        W18.settle(0.3)
        XCTAssertNotNil(m.noteTarget, "a save that was not written closed the field")
        XCTAssertEqual(m.noteTarget?.failed, true)
        XCTAssertTrue(m.notes.drafts.isEmpty, "a note not written shows as saved")
        XCTAssertTrue(m.notesShown(try person(m, "p1")).isEmpty)
        let hint = try XCTUnwrap(Self.find("note.hint", in: window), "no hint line")
        XCTAssertEqual(hint.accessibilityValue, "failed")
        XCTAssertEqual(hint.accessibilityLabel, NoteStore.writeFailedLine)

        XCTAssertTrue(try XCTUnwrap(Self.find("note.save", in: window)).accessibilityActivate())
        XCTAssertTrue(W18.wait(1) { m.noteTarget == nil }, "SAVE again did not close the field")
        XCTAssertEqual(m.notes.drafts.map(\.text), ["Bring the spare kite line."])
        XCTAssertEqual(NoteStore.read(file)?.drafts.count, 1, "not on disk")
        let values = try file.resourceValues(forKeys: [.isExcludedFromBackupKey])
        XCTAssertEqual(values.isExcludedFromBackup, true, "the copy of his notes goes to iCloud Backup")
    }

    /// (Merge's review, item 4) FAMILIAR_RESET forgets the notes on the phone, those waiting to go included.
    func testResetForgetsTheNotes() throws {
        let m = model()
        receive(m, Self.personCard("p1", slug: "met-wren", name: "Wren Ito", kind: "met",
                                   notes: [Self.note("n-1", "Runs the Saturday rowing club.", minutesAgo: 10)], count: 1))
        m.openNote(try person(m, "p1"))
        XCTAssertTrue(m.saveNote("Bring the spare kite line."))
        XCTAssertEqual(NoteStore.read(file)?.drafts.count, 1)
        var config = W18.config(room)
        config.reset = true
        let again = AppModel(config: config)
        XCTAssertEqual(again.notes.drafts.count, 1, "the control failed: the copy was not read at launch")
        again.launched()
        XCTAssertTrue(again.notes.drafts.isEmpty, "FAMILIAR_RESET kept the notes waiting")
        XCTAssertTrue(again.notes.known.isEmpty, "FAMILIAR_RESET kept the people and their notes")
        XCTAssertNil(NoteStore.read(file), "FAMILIAR_RESET left the copy on disk")
    }

    /// (Captain's ruling) Room audio and session data go only to our own nodes: the app's whole data folder is out of
    /// iCloud Backup after a launch, after a launch with FAMILIAR_RESET, and when the folder had to be made again.
    func testTheDataFolderIsKeptOutOfBackup() throws {
        func excluded() throws -> Bool? {
            try LocalSession.root.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup
        }
        let fm = FileManager.default
        try? fm.removeItem(at: LocalSession.root)
        model().launched()
        XCTAssertEqual(try excluded(), true, "the data folder goes to iCloud Backup after a launch")

        var config = W18.config(room)
        config.reset = true
        try? fm.removeItem(at: LocalSession.root)
        AppModel(config: config).launched()
        XCTAssertEqual(try excluded(), true, "the data folder goes to iCloud Backup after FAMILIAR_RESET")

        try? fm.removeItem(at: LocalSession.root)
        _ = try LocalSession.begin(startID: "backup-probe", server: URL(string: "ws://127.0.0.1:9/ws")!, realm: .personal,
                                   mode: .casual, agent: "gregorovich", consented: true, offRecord: false)
        XCTAssertEqual(try excluded(), true, "a folder made again at a Start goes to iCloud Backup")
    }

    /// (Merge's check) NOTES · 3 on a page shows all three; past five, MORE says how many in all.
    func testThePageShowsEveryNoteItCounts() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        receive(m, Self.personCard("p1", slug: "mara-vance", name: "Mara Vance",
                                   notes: [Self.note("n-2", "Owes me the tide table paper.", minutesAgo: 30),
                                           Self.note("n-1", "Asked about buoy sensors.", minutesAgo: 200)],
                                   count: 2))
        m.openNote(try person(m, "p1"))
        XCTAssertTrue(m.saveNote("Introduce her to the rowing club."))
        let page = try pageBody(m, "p1")
        defer { page.isHidden = true }
        XCTAssertEqual(Self.find("full.notes", in: page)?.accessibilityValue, "3")
        XCTAssertEqual((0..<3).map { Self.find("full.note.\($0)", in: page)?.accessibilityLabel },
                       ["Introduce her to the rowing club.", "Owes me the tide table paper.", "Asked about buoy sensors."],
                       "NOTES · 3 does not show all three, newest first")
        XCTAssertNil(Self.find("full.notes.more", in: page), "MORE with every note shown")

        let five = (0..<5).map { Self.note("n-x\($0)", "Kite note \($0).", minutesAgo: Double(10 + $0)) }
        receive(m, Self.personCard("p2", slug: "otto-lind", name: "Otto Lind", notes: five, count: 7))
        let many = try pageBody(m, "p2")
        defer { many.isHidden = true }
        XCTAssertEqual(Self.find("full.notes", in: many)?.accessibilityValue, "7")
        XCTAssertNotNil(Self.find("full.note.4", in: many))
        XCTAssertNotNil(Self.find("full.notes.more", in: many), "seven notes, five shown, and no MORE")
        m.endSession()
    }

    // MARK: People, CHAT

    /// People lists everyone met and everyone noted, the noted-but-not-met marked NOTED, with their notes; a file
    /// person with no notes and never met is not listed. The server's `GET /people` body reads.
    func testPeopleListsTheMetAndTheNoted() throws {
        try W18.enableAccessibility()
        let m = model()
        receive(m, Self.personCard("p1", slug: "met-wren", name: "Wren Ito", kind: "met"))
        receive(m, Self.personCard("p2", slug: "mara-vance", name: "Mara Vance"))      // neither met nor noted
        receive(m, Self.personCard("p3", slug: "otto-lind", name: "Otto Lind",
                                   notes: [Self.note("n-o1", "Runs the Saturday rowing club.", minutesAgo: 20)], count: 1))
        m.openNote(Person(slug: "note-dana-kole", name: "Dana Kole", oneLine: "", lookFor: "", openers: [], photo: nil))
        XCTAssertTrue(m.saveNote("Wants to meet; builds kites from recycled sails."))
        let people = m.notes.people
        XCTAssertEqual(Set(people.map(\.slug)), ["met-wren", "otto-lind", "note-dana-kole"])
        XCTAssertEqual(people.first?.slug, "note-dana-kole", "the newest note is not first")
        XCTAssertEqual(m.notes.summary, "1 met · 2 noted")
        m.openPeople()
        XCTAssertEqual(m.drawer, .people)
        let window = W18.host(PeopleView(model: m, scrolls: false))
        defer { window.isHidden = true }
        W18.settle(0.5)
        XCTAssertEqual(Self.find("people.row.note-dana-kole", in: window)?.accessibilityValue, "noted")
        XCTAssertEqual(people.first.map(PeopleView.tag), "Noted")
        XCTAssertEqual(people.first { $0.slug == "met-wren" }.map(PeopleView.tag)?.hasPrefix("Met"), true)
        XCTAssertEqual(Self.find("people.row.otto-lind", in: window)?.accessibilityValue, "noted")
        XCTAssertEqual(Self.find("people.row.met-wren", in: window)?.accessibilityValue, "met")
        XCTAssertNil(Self.find("people.row.mara-vance", in: window))
        // A row opens their page, with NOTE.
        m.openPeoplePerson("note-dana-kole")
        XCTAssertEqual(m.peoplePage, "note-dana-kole")
        let card = try XCTUnwrap(m.peopleCard("note-dana-kole"))
        XCTAssertEqual(card.person?.name, "Dana Kole")

        let body = Data(#"{"people": [{"slug": "met-wren", "name": "Wren Ito", "kind": "met", "met": true, "met_at": "2026-12-04T15:42:00.000-08:00", "one_line": "x", "photo_url": null, "notes": [{"id": "n-1", "at": "2026-12-04T16:00:00.000-08:00", "text": "Follow up."}], "notes_count": 1}, {"slug": "note-ada", "name": "Ada", "kind": "noted", "met": false, "notes": [], "notes_count": 0}]}"#.utf8)
        let listed = try XCTUnwrap(NoteStore.people(body))
        XCTAssertEqual(listed.map(\.slug), ["met-wren", "note-ada"])
        XCTAssertEqual(listed[0].notes.first?.text, "Follow up.")
        XCTAssertFalse(listed[0].notedOnly)
        XCTAssertTrue(listed[1].notedOnly)
        XCTAssertEqual(PeopleView.tag(listed[1]), "Noted")
    }

    /// CHAT: a note typed as a line, answered with the person's card carrying the say's ref, is that person in the
    /// conversation with NOTE; a card offered to pick (`note_pick`, no ref) fills the field with his words.
    func testChatAnswersDrawThePersonWithANoteKey() throws {
        try W18.enableAccessibility()
        let m = W18.started(room)
        XCTAssertTrue(m.ask("note on Wren Ito: introduce him to the memory group", on: nil))
        let key = try XCTUnwrap(m.page)
        let ref = try XCTUnwrap(m.threads[key]?.waiting)
        receive(m, Self.personCard("c5", slug: "met-wren", name: "Wren Ito", kind: "met",
                                   notes: [Self.note("n-w1", "introduce him to the memory group", minutesAgo: 0)],
                                   count: 1, ref: ref))
        let message = try XCTUnwrap(m.threads[key]?.messages.last)
        XCTAssertEqual(message.person?.slug, "met-wren", "the person answered is not kept with the reply")
        XCTAssertEqual(message.role, .agent)
        let index = try XCTUnwrap(m.threads[key]?.messages.count) - 1
        let window = W18.host(ThreadPersonRow(message: message, person: try XCTUnwrap(message.person), index: index,
                                              model: m))
        defer { window.isHidden = true }
        W18.settle(0.4)
        let row = try XCTUnwrap(Self.find("chat.message.\(index)", in: window), "no reply in the conversation")
        XCTAssertEqual(row.accessibilityValue, "person")
        let note = try XCTUnwrap(Self.find("chat.message.\(index).note", in: window), "no NOTE on the person answered")
        XCTAssertTrue(note.accessibilityActivate())
        XCTAssertEqual(m.noteTarget?.slug, "met-wren")
        m.cancelNote()

        // Several matches: each candidate's card, no ref, with his words to pick.
        receive(m, Self.personCard("c6", slug: "otto-lind", name: "Otto Lind",
                                   pick: "runs the Saturday rowing club"))
        m.page = nil
        let live = try feedCard(m, "otto-lind")
        defer { live.isHidden = true }
        let offered = try XCTUnwrap(Self.find("person.otto-lind.note", in: live), "no NOTE on the card offered")
        XCTAssertEqual(offered.accessibilityValue, "offered")
        XCTAssertTrue(offered.accessibilityActivate())
        XCTAssertEqual(m.noteTarget?.text, "runs the Saturday rowing club", "the field did not open with his words")
    }

    // MARK: pictures

    /// A person's page with notes (kept, sending, saved on the phone), the NOTE field, a feed card with a note, and
    /// People with a noted person.
    func testPictures() throws {
        let m = W18.started(room)
        receive(m, Self.personCard("p1", slug: "mara-vance", name: "Mara Vance",
                                   oneLine: "Oceanographer; maps tide tables for small harbours.",
                                   openers: ["How did the harbour tables go wrong?"],
                                   notes: [Self.note("n-2", "Owes me the tide table paper; follow up Saturday.", minutesAgo: 30),
                                           Self.note("n-1", "Met at the morning plenary; asked about buoy sensors.", minutesAgo: 200)],
                                   count: 2))
        m.openNote(try person(m, "p1"))
        m.saveNote("Introduce her to the memory group before Sunday.")
        receive(m, Self.personCard("p2", slug: "met-wren", name: "Wren Ito", kind: "met",
                                   oneLine: "Met Fri 3:42 PM: builds memory tools for agents."))
        m.openNote(Person(slug: "note-dana-kole", name: "Dana Kole", oneLine: "", lookFor: "", openers: [], photo: nil))
        m.saveNote("Want to meet; builds kites from recycled sails and wants a flying field for Sunday.")
        // The page's body as it scrolls (all three notes), not the page cut at the screen's foot.
        let entry = try XCTUnwrap(m.feed.first { $0.card.id == "p1" })
        try shoot("w21-notes-card", ScrollView { CardBody(card: entry.card, model: m, key: entry.key).padding(.horizontal, 16) })
        m.surfaced = "p1"
        try shoot("w21-notes-feed", LiveView(model: m))
        m.openNote(try person(m, "p2"))
        let target = try XCTUnwrap(m.noteTarget)
        try shoot("w21-notes-field", NoteEditor(model: m, target: AppModel.NoteTarget(
            slug: target.slug, name: target.name, text: "Builds memory tools for agents; send him the Familiar notes doc.")))
        m.cancelNote()
        m.openPeople()
        try shoot("w21-notes-people", LiveView(model: m, drawer: .people))
    }

    private func shoot(_ name: String, _ view: some View) throws {
        let window = W18.host(view)
        RunLoop.current.run(until: Date().addingTimeInterval(0.8))
        window.rootViewController?.view.layoutIfNeeded()
        let format = UIGraphicsImageRendererFormat()
        format.scale = 3
        let image = UIGraphicsImageRenderer(bounds: window.bounds, format: format).image { context in
            UIColor(Theme.surface).setFill()
            context.fill(window.bounds)
            window.rootViewController?.view.layer.render(in: context.cgContext)
        }
        let out = URL(fileURLWithPath: "/tmp/familiar-shots")
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        try XCTUnwrap(image.pngData()).write(to: out.appendingPathComponent("\(name).png"))
        window.isHidden = true
    }
}
