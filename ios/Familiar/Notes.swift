import Foundation
import Observation
import os

/// *(w21)* His notes on people, for a check's failed run (`app.log`). A note's words never go in the log: its ref,
/// its person's slug and its state do.
let notesLog = Logger(subsystem: "com.gregorovich.familiar", category: "notes")

/// *(w21)* One note on a person as a card shows it: the server's (`kept`, its `id` the server's), or one of his still
/// on the phone (its `id` the note's `ref`): on its way (`waiting`), held because the server cannot take notes yet
/// (`oldServer`), or refused by the server (`refused`, with why).
struct PersonNote: Equatable, Sendable, Identifiable {
    enum State: String, Sendable { case kept, waiting, oldServer = "old_server", refused }

    let id: String
    let at: Date
    let text: String
    var state: State = .kept
    var why = ""

    /// The server's `notes` (`[{id, at, text}]`), leniently: an entry with no id or text is left out; newest first.
    nonisolated static func list(_ value: Any?) -> [PersonNote] {
        (value as? [Any] ?? []).compactMap { item -> PersonNote? in
            guard let note = item as? [String: Any], let id = note["id"] as? String, !id.isEmpty,
                  let text = note["text"] as? String, !text.isEmpty else { return nil }
            return PersonNote(id: id, at: (note["at"] as? String).flatMap(Clock.parse) ?? .distantPast, text: text)
        }.sorted { $0.at > $1.at }
    }

    /// The words of the state on a card: nothing for a kept note.
    var stateWords: String {
        switch state {
        case .kept: ""
        case .waiting: "Sending"
        case .oldServer: "Saved on the phone"
        case .refused: "Not kept"
        }
    }

    /// The line under a note not kept on the server, in his words: nil for a kept or a sending one.
    var stateLine: String? {
        switch state {
        case .oldServer: NoteStore.oldServerLine
        case .refused: why.isEmpty ? "Familiar did not keep it." : "Familiar did not keep it: \(why)"
        default: nil
        }
    }
}

/// *(w21)* A note he saved on the phone that the server has not kept yet: `note` `{slug, name, text, at, ref}`.
struct NoteDraft: Equatable, Sendable {
    let ref: String
    let slug: String
    let name: String
    let text: String
    /// When he saved it, ISO 8601 with its offset, as it goes.
    let at: String
    var state: PersonNote.State = .waiting
    var why = ""

    var message: [String: Any] { ["type": "note", "slug": slug, "name": name, "text": text, "at": at, "ref": ref] }

    var note: PersonNote {
        PersonNote(id: ref, at: Clock.parse(at) ?? .distantPast, text: text, state: state, why: why)
    }
}

/// *(w21)* Someone for the People screen: met, noted, or both. From the server's `GET /people`, or, while the server
/// has no such route (off, older, unreachable), from what the phone has seen: person cards that carried notes or were
/// for someone met (`person.kind` `met`), a `remember` card's `met`, and his own notes.
struct NotedPerson: Equatable, Sendable, Identifiable {
    let slug: String
    var name: String
    /// `file` (in the people file), `met` (a stranger met), `noted` (only noted), as the server says; `file` when the
    /// phone does not know.
    var kind = "file"
    var met = false
    var metAt: Date?
    var oneLine = ""
    /// The person's photo on the server, as it gives it (`photo_url`), or nil.
    var photoURL: String?
    /// The server's notes on them, newest first (all from `GET /people`; a card's newest 5 otherwise).
    var notes: [PersonNote] = []
    var notesCount = 0
    /// When the phone last heard of them (a card, an answer, a note of his): the list's order with no notes.
    var seen = Date.distantPast
    /// The `person` the last card about them carried (JSON), to draw their page with no session.
    var person: Data?
    /// *(d3; Astra on 1a756d96, item 6)* The session card `person` came from, `<session>/<id>` (nil: from the notes'
    /// own link or the server's list): a strike that takes that card takes it.
    var card: String?

    var id: String { slug }

    /// `NOTED`: noted, never met.
    var notedOnly: Bool { !met && kind != "met" }
}

/// *(Dec 6)* One person of the people file, as `GET /people/all` lists them (ALL RESEARCH): what a row shows, and the
/// `person` a card would carry (JSON), to draw their page.
struct ResearchPerson: Equatable, Sendable, Identifiable {
    let slug: String
    let name: String
    let oneLine: String
    /// `speaker` (speakers, organisers, likely attendees), `attendee` or `agent`, as the server says.
    let group: String
    /// Whether the file gives them a talk.
    let speaks: Bool
    let photoURL: String?
    let person: Data

    var id: String { slug }

    /// The row's tag.
    var tag: String { speaks ? "Speaker" : group == "attendee" ? "Attendee" : group == "agent" ? "Agent" : "" }
}

/// *(w21)* His notes on people, on the phone (PROTOCOL.md, "The iPhone app", w21). A note he saves (the NOTE key on any
/// person card) shows on that person's cards at once and goes to the server as `note` on a WebSocket link of its own,
/// with no session, so it goes the same with a session or none, on the record or off: it is written first to
/// `Application Support/Familiar/notes.json` (atomically), and sent at the save, at launch, at the front and on each
/// session link that comes up, and while one waits after a link that failed or an answer that never came (30 s,
/// doubling to 5 minutes), until the server answers it: its `person` card carrying the note's `ref` (kept: the card's
/// notes are the server's), or an `error` with that ref (refused, never sent again). A server without notes answers
/// `error` `bad_message` ("unknown message type 'note'") with no ref: every note on that link stays on the phone,
/// marked as saved there ("Saved on the phone; reaches Familiar after the next update"), and goes again at the next
/// save, launch, front or link. A server with FAMILIAR_NOTES off answers nothing: the note waits and goes again.
///
/// The People screen asks `GET /people` (everyone met and everyone noted), MORE on a card `GET /people/<slug>/notes`;
/// a 404 (FAMILIAR_NOTES off, an older server) or no answer leaves the phone's own lists, quietly.
@MainActor @Observable
final class NoteStore {
    /// Where the phone keeps its copy; probes point it at a file of their own.
    nonisolated(unsafe) static var file: URL?
    static var defaultFile: URL { file ?? LocalSession.root.appendingPathComponent("notes.json") }
    /// Whether notes go to the server at all: off under the probes unless one turns it on.
    nonisolated(unsafe) static var sending = !LaunchConfig.underTest
    /// Whether `GET /people` and `GET /people/<slug>/notes` go: off under the probes unless one turns it on.
    nonisolated(unsafe) static var fetching = !LaunchConfig.underTest
    /// How long a link waits for the answers to what it sent (probes shorten it).
    nonisolated(unsafe) static var answerWait: TimeInterval = 10
    /// The first wait before a note that got no answer goes again; doubled after each, to 5 minutes.
    nonisolated(unsafe) static var retryGap: TimeInterval = 30
    /// How long an HTTP read waits.
    nonisolated(unsafe) static var timeout: TimeInterval = 10

    /// A note's words at most (the server's limit).
    static let maxLength = 1_000
    /// A card shows this many notes at most; MORE shows all.
    static let shown = 5
    /// The line under a note an older server could not take.
    nonisolated static let oldServerLine = "Saved on the phone; reaches Familiar after the next update"
    /// The NOTE field's line when the phone could not write the note (its storage full): nothing was kept.
    nonisolated static let writeFailedLine = "Not saved: the phone could not write it. Your words are still here; SAVE again."
    /// Probes: the next write fails, as on a full disk.
    nonisolated(unsafe) static var failNextWrite = false

    /// Whether the server's `/people` routes answer: not yet known, on, off (404).
    enum Route: String, Sendable { case unknown, on, off }

    let path: URL
    /// His notes not kept on the server yet, in the order saved.
    private(set) var drafts: [NoteDraft] = []
    /// Everyone met or noted the phone knows of, by slug.
    private(set) var known: [String: NotedPerson] = [:]
    /// The server's People list as last read (nil: never read, or the route is off).
    private(set) var listed: [NotedPerson]?
    private(set) var route: Route = .unknown
    /// Every note on a person as `GET /people/<slug>/notes` last gave them (MORE), by slug.
    private(set) var all: [String: [PersonNote]] = [:]
    /// The slugs whose MORE is being read.
    private(set) var reading: Set<String> = []
    /// *(Dec 6)* The whole people file as `GET /people/all` last gave it (the copy on disk until it answers); empty
    /// from a server without the route.
    private(set) var research: [ResearchPerson] = []
    /// `GET /people/all` is being read.
    private(set) var researchReading = false
    @ObservationIgnored private var researchRead = false
    @ObservationIgnored private var researchBusy = false
    /// The last read got no list (an older server's 404, no network): the next goes quietly, with no loading line.
    @ObservationIgnored private var researchMissed = false
    @ObservationIgnored private var researchBySlug: [String: ResearchPerson] = [:]
    /// A link is open, sending notes.
    private(set) var linking = false
    /// The last link's outcome, for Tech and the probes: `kept 1`, `old server`, `no answer`, `failed: <why>`.
    private(set) var last = ""
    /// Links opened in this process (the probes read it).
    private(set) var links = 0
    /// The copy on disk has been read (at launch, before anything goes).
    private(set) var loaded = false
    /// The last save could not be written: the note was not kept (the NOTE field stays open and says so).
    private(set) var writeFailed = false

    @ObservationIgnored private var server: URL?
    @ObservationIgnored private var again = false
    @ObservationIgnored private var failures = 0
    @ObservationIgnored private var retry: Task<Void, Never>?
    @ObservationIgnored private var socket: URLSessionWebSocketTask?
    @ObservationIgnored private let session = URLSession(configuration: .ephemeral)

    init(path: URL = NoteStore.defaultFile) {
        self.path = path
        take(Self.read(path))
    }

    // MARK: what a card shows

    /// A person's notes as a card shows them, newest first: the server's (MORE's whole list when read, else the newest
    /// known, the card's own when newer), then his own still on the phone.
    func notes(for slug: String, card: [PersonNote] = []) -> [PersonNote] {
        var kept = all[slug] ?? []
        if kept.isEmpty {
            let mine = known[slug]?.notes ?? []
            kept = (card.first?.at ?? .distantPast) > (mine.first?.at ?? .distantPast) ? card : mine
        }
        // Never matched by words: two notes may say the same thing (Merge, w21 review, item 2).
        let waiting = drafts.filter { $0.slug == slug }.map(\.note)
        return (waiting + kept).sorted { $0.at > $1.at }
    }

    /// How many notes the server holds on them (its `notes_count`), at least as many as known here.
    func count(for slug: String, card: Int = 0) -> Int {
        max(card, known[slug]?.notesCount ?? 0, all[slug]?.count ?? 0, notes(for: slug).count)
    }

    // MARK: saving

    /// He saved a note on a person: kept on disk, on their cards at once, and sent. Empty words save nothing; words
    /// over the limit are cut to it.
    /// A note the phone could not write (its storage full) is not kept at all, in memory or on disk, and nothing goes:
    /// nil, with `writeFailed` set, so the field stays open with his words and says so.
    @discardableResult
    func save(slug: String, name: String, text: String, server: URL?, now: Date = Date()) -> NoteDraft? {
        writeFailed = false
        let words = String(text.trimmingCharacters(in: .whitespacesAndNewlines).prefix(Self.maxLength))
        guard !words.isEmpty, !slug.isEmpty else { return nil }
        let draft = NoteDraft(ref: "note-" + UUID().uuidString.replacingOccurrences(of: "-", with: "").prefix(16).lowercased(),
                              slug: slug, name: name, text: words, at: Clock.stamp(now))
        let before = known[slug]
        drafts.append(draft)
        var person = known[slug] ?? NotedPerson(slug: slug, name: name)
        if person.name.isEmpty { person.name = name }
        person.seen = now
        known[slug] = person
        guard save() else {
            drafts.removeAll { $0.ref == draft.ref }
            known[slug] = before
            writeFailed = true
            notesLog.error("note \(draft.ref, privacy: .public) on \(slug, privacy: .public) not saved: the write failed")
            return nil
        }
        notesLog.notice("note \(draft.ref, privacy: .public) on \(slug, privacy: .public) saved")
        flush(server, why: "save")
        return draft
    }

    // MARK: what the server says

    /// A person card arrived, on the session's link or this one's: what it says of the person is kept when they are
    /// met or noted (or already known), and a note of his it now holds is kept. `msg` is the whole `card` message;
    /// `card`, a session's card as a strike names it (`<session>/<id>`), nil on the notes' own link.
    func saw(_ msg: [String: Any], card: String? = nil, now: Date = Date()) {
        if let met = msg["met"] as? [Any] {                     // (w14) a `remember` card's people met
            for item in met {
                guard let entry = item as? [String: Any], let slug = entry["slug"] as? String, !slug.isEmpty else { continue }
                var person = known[slug] ?? NotedPerson(slug: slug, name: entry["name"] as? String ?? slug)
                person.met = true
                person.metAt = person.metAt ?? (msg["emitted_at"] as? String).flatMap(Clock.parse) ?? now
                person.seen = max(person.seen, now)
                known[slug] = person
            }
        }
        guard let p = msg["person"] as? [String: Any], let slug = p["slug"] as? String, !slug.isEmpty else {
            if msg["met"] != nil { save() }
            return
        }
        let notes = PersonNote.list(p["notes"] ?? msg["notes"])
        let count = Self.int(p["notes_count"] ?? msg["notes_count"]) ?? notes.count
        let kind = p["kind"] as? String
        let mine = drafts.contains { $0.slug == slug }
        guard !notes.isEmpty || kind == "met" || known[slug] != nil || mine else { return }
        var person = known[slug] ?? NotedPerson(slug: slug, name: p["name"] as? String ?? slug)
        person.name = p["name"] as? String ?? person.name
        if kind == "met" {
            person.kind = "met"
            person.met = true
            person.metAt = person.metAt ?? (msg["emitted_at"] as? String).flatMap(Clock.parse)
        }
        person.oneLine = p["one_line"] as? String ?? person.oneLine
        if let photo = msg["photo_url"] as? String, !photo.isEmpty { person.photoURL = photo }
        if !notes.isEmpty || p["notes"] != nil || msg["notes"] != nil {
            person.notes = notes
            person.notesCount = max(count, notes.count)
        }
        person.seen = max(person.seen, now)
        person.person = try? JSONSerialization.data(withJSONObject: p)
        person.card = card
        known[slug] = person
        // A note of his still on the phone leaves it only by its own receipt (the answer carrying its `ref`), never
        // because a card holds a note with the same words: a second note saying the same is a note of its own.
        save()
    }

    // MARK: a strike

    /// *(d3; Astra on 1a756d96, item 6)* A span struck at his tap: the notes it took (`notes`, the server's ids of
    /// those he typed in CHAT as lines it struck: the event's `notes`) leave every list here and the person objects
    /// that carry them, and a person object that came from a card it took (`cards`, `<session>/<id>`) goes; someone
    /// the phone knew only by them (no note left, never met, nothing of his on the way) goes whole, so neither a
    /// note's words nor a name he typed in the span stays. Written at once, so a relaunch shows none of it; a second
    /// time changes nothing. His notes from the NOTE key were no line of the session: the strike names none, and they
    /// stay. Returns the notes taken.
    @discardableResult
    func struck(cards: Set<String>, notes ids: Set<String>) -> Int {
        guard !cards.isEmpty || !ids.isEmpty else { return 0 }
        var taken = 0, changed = false
        for slug in Array(known.keys) {
            guard var person = known[slug] else { continue }
            let before = person.notes.count
            let held = Self.strip(&person, ids)
            let fromCard = person.card.map(cards.contains) ?? false
            if fromCard {
                person.person = nil
                person.card = nil
            }
            guard held || fromCard else { continue }
            taken += before - person.notes.count
            changed = true
            known[slug] = bare(person) ? nil : person
        }
        if let list = listed {                                // the server's list as last read: read again at People
            listed = list.compactMap { person in
                var person = person
                return Self.strip(&person, ids) && bare(person) ? nil : person
            }
        }
        for (slug, list) in all where list.contains(where: { ids.contains($0.id) }) {
            all[slug] = list.filter { !ids.contains($0.id) }
        }
        if changed {
            save()
            notesLog.notice("notes: a strike took \(taken) notes")
        }
        return taken
    }

    /// The notes `ids` out of a person: their list, their count and the person object's own. Whether any held one.
    private static func strip(_ person: inout NotedPerson, _ ids: Set<String>) -> Bool {
        guard !ids.isEmpty else { return false }
        let before = person.notes.count
        person.notes.removeAll { ids.contains($0.id) }
        let gone = before - person.notes.count
        if gone > 0 { person.notesCount = max(person.notesCount - gone, person.notes.count) }
        var held = gone > 0
        if let data = person.person, var p = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
           let list = p["notes"] as? [Any] {
            let left = list.filter { (($0 as? [String: Any])?["id"] as? String).map { !ids.contains($0) } ?? true }
            if left.count < list.count {
                p["notes"] = left
                if let n = int(p["notes_count"]) { p["notes_count"] = max(n - (list.count - left.count), left.count) }
                person.person = try? JSONSerialization.data(withJSONObject: p)
                held = true
            }
        }
        return held
    }

    /// Someone with nothing left to keep them: no note, never met, no note of his on the way.
    private func bare(_ person: NotedPerson) -> Bool {
        person.notes.isEmpty && person.notesCount == 0 && !person.met && person.kind != "met"
            && !drafts.contains { $0.slug == person.slug }
    }

    // MARK: the link

    /// What waits is sent (a note refused is never sent again): at the save, at launch, at the front, on each session
    /// link that comes up. One link at a time; one asked for while it is open goes when it closes.
    func flush(_ server: URL?, why: String) {
        if let server { self.server = server }
        guard Self.sending, loaded, let url = self.server else { return }
        let batch = drafts.filter { $0.state != .refused }
        guard !batch.isEmpty else { return }
        guard !linking else {
            again = true
            return
        }
        retry?.cancel()
        retry = nil
        linking = true
        links += 1
        let task = session.webSocketTask(with: url)
        task.maximumMessageSize = 8 << 20
        socket = task
        task.resume()
        let refs = Set(batch.map(\.ref))
        notesLog.notice("notes: a link for \(batch.count) (\(why, privacy: .public))")
        let deadline = Task { @MainActor [weak self] in
            try? await Task.sleep(for: .seconds(Self.answerWait))
            guard !Task.isCancelled, self?.socket === task else { return }
            task.cancel(with: .normalClosure, reason: nil)
        }
        Task { @MainActor [weak self] in
            var waiting = refs
            var outcome = "no answer"
            var oldServer = false
            do {
                for draft in batch {
                    let data = try JSONSerialization.data(withJSONObject: draft.message)
                    try await task.send(.string(String(decoding: data, as: UTF8.self)))
                }
                while !waiting.isEmpty {
                    let message = try await task.receive()
                    let data: Data
                    switch message {
                    case .string(let text): data = Data(text.utf8)
                    case .data(let bytes): data = bytes
                    @unknown default: continue
                    }
                    guard let self, let msg = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
                        continue
                    }
                    switch self.answered(msg, sent: waiting) {
                    case .settled(let ref): waiting.remove(ref)
                    case .oldServer:
                        oldServer = true
                        waiting = []
                    case .nothing: break
                    }
                }
                outcome = oldServer ? "old server" : "kept \(batch.count)"
            } catch {
                if !waiting.isEmpty, outcome == "no answer", (error as? URLError)?.code != .cancelled,
                   task.closeCode == .invalid {
                    outcome = "failed: \(error.localizedDescription)"
                }
            }
            deadline.cancel()
            task.cancel(with: .normalClosure, reason: nil)
            self?.closed(task, outcome: outcome, unanswered: waiting)
        }
    }

    private enum Answer { case settled(String), oldServer, nothing }

    /// One message on the link: a card carrying a note's ref keeps it; an `error` with one refuses it; an `error`
    /// `bad_message` with none, about `note`, says the server takes no notes yet.
    private func answered(_ msg: [String: Any], sent: Set<String>) -> Answer {
        switch msg["type"] as? String {
        case "card":
            saw(msg)
            guard let ref = msg["ref"] as? String, sent.contains(ref) else { return .nothing }
            if let i = drafts.firstIndex(where: { $0.ref == ref }) {
                // Kept by its receipt. The card's person may be under another slug than the one sent: the note shows
                // under the one sent too, by the server's id for it (`note_id`).
                let draft = drafts.remove(at: i)
                let id = msg["note_id"] as? String ?? draft.ref
                let cardSlug = (msg["person"] as? [String: Any])?["slug"] as? String
                var person = known[draft.slug] ?? NotedPerson(slug: draft.slug, name: draft.name)
                if cardSlug != draft.slug, !person.notes.contains(where: { $0.id == id }) {
                    person.notes.insert(PersonNote(id: id, at: Clock.parse(draft.at) ?? Date(), text: draft.text), at: 0)
                    person.notesCount = max(person.notesCount + 1, person.notes.count)
                }
                known[draft.slug] = person
                save()
            }
            all[(msg["person"] as? [String: Any])?["slug"] as? String ?? ""] = nil   // MORE reads again
            notesLog.notice("note \(ref, privacy: .public) kept")
            return .settled(ref)
        case "error":
            if let ref = msg["ref"] as? String, sent.contains(ref) {
                let why = msg["message"] as? String ?? msg["code"] as? String ?? ""
                if let i = drafts.firstIndex(where: { $0.ref == ref }) {
                    drafts[i].state = .refused
                    drafts[i].why = why
                    save()
                }
                notesLog.notice("note \(ref, privacy: .public) refused: \(why, privacy: .public)")
                return .settled(ref)
            }
            let words = msg["message"] as? String ?? ""
            if msg["code"] as? String == "bad_message", words.contains("'note'") || words.contains("\"note\"") {
                for i in drafts.indices where sent.contains(drafts[i].ref) { drafts[i].state = .oldServer }
                save()
                notesLog.notice("notes: the server takes no notes yet; \(sent.count) kept on the phone")
                return .oldServer
            }
            return .nothing
        default:
            return .nothing
        }
    }

    private func closed(_ task: URLSessionWebSocketTask, outcome: String, unanswered: Set<String>) {
        guard socket === task else { return }
        socket = nil
        linking = false
        last = outcome
        notesLog.notice("notes: link closed, \(outcome, privacy: .public); \(self.drafts.count) on the phone")
        // A note it sent that is still waiting (no answer, a failed link) was not taken: it goes again later.
        let stillWaiting = drafts.contains { $0.state == .waiting }
        if outcome.hasPrefix("kept") || outcome == "old server" { failures = 0 }
        if again {
            again = false
            flush(nil, why: "asked meanwhile")
            return
        }
        guard stillWaiting, !unanswered.isEmpty || outcome.hasPrefix("failed") else { return }
        failures += 1
        let wait = min(Self.retryGap * pow(2, Double(failures - 1)), 300)
        retry = Task { @MainActor [weak self] in
            try? await Task.sleep(for: .seconds(wait))
            guard !Task.isCancelled else { return }
            self?.flush(nil, why: "again")
        }
    }

    // MARK: People and MORE (HTTP)

    /// `GET /people`: everyone met and everyone noted, as the server keeps them. A 404 says the route is off (the
    /// phone's own list stays); no answer leaves everything as it was.
    func readPeople(_ url: URL?) {
        guard Self.fetching, let url else { return }
        Task { @MainActor [weak self] in
            let (status, body) = await Self.get(url)
            guard let self else { return }
            if status == 404 {
                self.route = .off
                self.listed = nil
                return
            }
            guard status == 200, let body, let people = Self.people(body) else { return }
            self.route = .on
            self.listed = people
            for person in people {
                var mine = self.known[person.slug] ?? person
                mine.name = person.name
                mine.kind = person.kind
                mine.met = person.met
                mine.metAt = person.metAt ?? mine.metAt
                mine.oneLine = person.oneLine.isEmpty ? mine.oneLine : person.oneLine
                mine.photoURL = person.photoURL ?? mine.photoURL
                mine.notes = person.notes
                mine.notesCount = person.notesCount
                self.known[person.slug] = mine
                // His notes still on the phone stay until their own receipts come (never matched by words).
            }
            self.save()
        }
    }

    /// `GET /people/<slug>/notes`: every note on them, for MORE. Nothing changes without a 200.
    func readAll(_ slug: String, from url: URL?) {
        guard Self.fetching, let url, !reading.contains(slug) else { return }
        reading.insert(slug)
        Task { @MainActor [weak self] in
            let (status, body) = await Self.get(url)
            guard let self else { return }
            self.reading.remove(slug)
            if status == 404 { self.route = .off }
            guard status == 200, let body, let object = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any]
            else { return }
            self.all[slug] = PersonNote.list(object["notes"])
        }
    }

    /// *(Dec 6)* Where the phone keeps the last `GET /people/all` it read, beside the notes.
    var researchFile: URL { path.deletingPathExtension().appendingPathExtension("research.json") }

    /// *(Dec 6)* `GET /people/all`: the whole people file, once a process (asked again only until it answers). The
    /// copy on disk shows meanwhile and with no network; a server without the route (404) leaves what there was.
    func readResearch(_ url: URL?) {
        guard !researchRead, !researchBusy else { return }
        researchBusy = true
        let file = researchFile
        let fetch = Self.fetching ? url : nil
        researchReading = fetch != nil && !researchMissed
        Task { @MainActor [weak self] in
            if self?.research.isEmpty == true {
                let cached = await Task.detached { (try? Data(contentsOf: file)).flatMap(Self.research) }.value
                if let self, let cached, self.research.isEmpty { self.takeResearch(cached) }
            }
            guard let fetch else {
                self?.researchBusy = false
                return
            }
            let (status, body) = await Self.get(fetch)
            let people = status == 200 ? await Task.detached { body.flatMap(Self.research) }.value : nil
            guard let self else { return }
            self.researchReading = false
            self.researchBusy = false
            self.researchMissed = people == nil
            guard let people, let body else { return }
            self.researchRead = true
            self.takeResearch(people)
            try? body.write(to: file, options: .atomic)
        }
    }

    private func takeResearch(_ people: [ResearchPerson]) {
        research = people
        researchBySlug = Dictionary(people.map { ($0.slug, $0) }, uniquingKeysWith: { a, _ in a })
    }

    /// *(Dec 6)* A person of the people file, when ALL RESEARCH has been read.
    func researched(_ slug: String) -> ResearchPerson? { researchBySlug[slug] }

    /// The server's `GET /people/all` body, leniently; nil when it does not read.
    nonisolated static func research(_ body: Data) -> [ResearchPerson]? {
        guard let object = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any],
              let list = object["people"] as? [Any] else { return nil }
        return list.compactMap { item -> ResearchPerson? in
            guard let row = item as? [String: Any], let p = row["person"] as? [String: Any],
                  let slug = p["slug"] as? String, !slug.isEmpty,
                  let data = try? JSONSerialization.data(withJSONObject: p) else { return nil }
            let line = (p["one_line"] as? String).flatMap { $0.isEmpty ? nil : $0 }
                ?? (p["site_profile"] as? [String: Any])?["line"] as? String ?? ""
            let speaks = !((p["talks"] as? [Any]) ?? []).isEmpty || !((p["speaking"] as? String) ?? "").isEmpty
            return ResearchPerson(slug: slug, name: p["name"] as? String ?? slug, oneLine: line,
                                  group: row["group"] as? String ?? "", speaks: speaks,
                                  photoURL: row["photo_url"] as? String, person: data)
        }
    }

    /// The People screen's list: the server's when it has the route, with his notes still on the phone; else the
    /// phone's own. People with notes first, newest note first; then the rest, newest first.
    var people: [NotedPerson] {
        var out: [String: NotedPerson] = [:]
        for person in known.values where person.met || person.kind == "met" || !person.notes.isEmpty { out[person.slug] = person }
        for person in listed ?? [] { out[person.slug] = known[person.slug] ?? person }
        for draft in drafts where out[draft.slug] == nil {
            out[draft.slug] = known[draft.slug] ?? NotedPerson(slug: draft.slug, name: draft.name)
        }
        return out.values.sorted { a, b in
            let x = newest(a), y = newest(b)
            return x != y ? x > y : a.name.localizedCaseInsensitiveCompare(b.name) == .orderedAscending
        }
    }

    /// When they were last noted, met or heard of.
    private func newest(_ person: NotedPerson) -> Date {
        max(notes(for: person.slug).first?.at ?? .distantPast, person.metAt ?? .distantPast, person.seen)
    }

    /// The People row's value in the Menu: `3 MET · 2 NOTED`.
    var summary: String {
        let list = people
        let met = list.filter { !$0.notedOnly }.count
        let noted = list.filter { !notes(for: $0.slug).isEmpty }.count
        if list.isEmpty { return "None yet" }
        return "\(met) met · \(noted) noted"
    }

    /// *(Dec 6)* The People row's value once ALL RESEARCH has been read: `331 RESEARCHED · 4 MET`; else `summary`.
    var doorSummary: String {
        guard !research.isEmpty else { return summary }
        return "\(research.count) researched · \(people.filter { !$0.notedOnly }.count) met"
    }

    /// The server's `GET /people` body, leniently; nil when it does not read.
    nonisolated static func people(_ body: Data) -> [NotedPerson]? {
        guard let object = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any],
              let list = object["people"] as? [Any] else { return nil }
        return list.compactMap { item -> NotedPerson? in
            guard let p = item as? [String: Any], let slug = p["slug"] as? String, !slug.isEmpty else { return nil }
            var person = NotedPerson(slug: slug, name: p["name"] as? String ?? slug)
            person.kind = p["kind"] as? String ?? "file"
            person.met = p["met"] as? Bool ?? (person.kind == "met")
            person.metAt = (p["met_at"] as? String).flatMap(Clock.parse)
            person.oneLine = p["one_line"] as? String ?? ""
            person.photoURL = (p["photo_url"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            person.notes = PersonNote.list(p["notes"])
            person.notesCount = int(p["notes_count"]) ?? person.notes.count
            person.person = try? JSONSerialization.data(withJSONObject: p)
            return person
        }
    }

    nonisolated private static func int(_ value: Any?) -> Int? { (value as? NSNumber)?.intValue }

    nonisolated private static func get(_ url: URL) async -> (Int, Data?) {
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: timeout)
        request.httpMethod = "GET"
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              let http = response as? HTTPURLResponse else { return (0, nil) }
        return (http.statusCode, data)
    }

    // MARK: on disk

    /// FAMILIAR_RESET: everything the phone holds of notes and people goes, the notes waiting to go included, and the
    /// copy on disk with them.
    func forget() {
        retry?.cancel()
        retry = nil
        socket?.cancel(with: .normalClosure, reason: nil)
        socket = nil
        linking = false
        again = false
        failures = 0
        drafts = []
        known = [:]
        listed = nil
        all = [:]
        route = .unknown
        takeResearch([])
        researchRead = false
        try? FileManager.default.removeItem(at: researchFile)
        try? FileManager.default.removeItem(at: path)
        notesLog.notice("notes: forgotten (reset)")
    }

    struct Copy: Sendable {
        var drafts: [NoteDraft]
        var known: [String: NotedPerson]
    }

    private func take(_ copy: Copy?) {
        if let copy {
            drafts = copy.drafts
            known = copy.known
        }
        loaded = true
    }

    /// The copy at `path`, leniently; nil when there is none or it does not read.
    nonisolated static func read(_ path: URL) -> Copy? {
        guard let data = try? Data(contentsOf: path),
              let object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return nil }
        var drafts: [NoteDraft] = []
        for item in object["drafts"] as? [Any] ?? [] {
            guard let d = item as? [String: Any], let ref = d["ref"] as? String, let slug = d["slug"] as? String,
                  let text = d["text"] as? String, let at = d["at"] as? String else { continue }
            var draft = NoteDraft(ref: ref, slug: slug, name: d["name"] as? String ?? slug, text: text, at: at)
            draft.state = (d["state"] as? String).flatMap(PersonNote.State.init(rawValue:)) ?? .waiting
            draft.why = d["why"] as? String ?? ""
            drafts.append(draft)
        }
        var known: [String: NotedPerson] = [:]
        for item in object["people"] as? [Any] ?? [] {
            guard let p = item as? [String: Any], let slug = p["slug"] as? String else { continue }
            var person = NotedPerson(slug: slug, name: p["name"] as? String ?? slug)
            person.kind = p["kind"] as? String ?? "file"
            person.met = p["met"] as? Bool ?? false
            person.metAt = (p["met_at"] as? String).flatMap(Clock.parse)
            person.oneLine = p["one_line"] as? String ?? ""
            person.photoURL = p["photo_url"] as? String
            person.notes = PersonNote.list(p["notes"])
            person.notesCount = int(p["notes_count"]) ?? person.notes.count
            person.seen = (p["seen"] as? String).flatMap(Clock.parse) ?? .distantPast
            person.person = (p["person"] as? [String: Any]).flatMap { try? JSONSerialization.data(withJSONObject: $0) }
            person.card = p["card"] as? String
            known[slug] = person
        }
        return Copy(drafts: drafts, known: known)
    }

    /// The copy on disk, written atomically after every change and kept out of iCloud Backup (the server holds his
    /// notes; the copy is only the phone's outbox and cache). False when it could not be written.
    @discardableResult
    private func save() -> Bool {
        let people = known.values.sorted { $0.slug < $1.slug }.map { person -> [String: Any] in
            var p: [String: Any] = ["slug": person.slug, "name": person.name, "kind": person.kind, "met": person.met,
                                    "one_line": person.oneLine, "notes_count": person.notesCount,
                                    "seen": Clock.stamp(person.seen == .distantPast ? Date(timeIntervalSince1970: 0) : person.seen),
                                    "notes": person.notes.map { ["id": $0.id, "at": Clock.stamp($0.at), "text": $0.text] }]
            if let at = person.metAt { p["met_at"] = Clock.stamp(at) }
            if let photo = person.photoURL { p["photo_url"] = photo }
            if let data = person.person, let json = try? JSONSerialization.jsonObject(with: data) { p["person"] = json }
            if let card = person.card { p["card"] = card }
            return p
        }
        let object: [String: Any] = [
            "version": 1,
            "drafts": drafts.map { d -> [String: Any] in
                ["ref": d.ref, "slug": d.slug, "name": d.name, "text": d.text, "at": d.at, "state": d.state.rawValue,
                 "why": d.why]
            },
            "people": people,
        ]
        do {
            if Self.failNextWrite {
                Self.failNextWrite = false
                throw CocoaError(.fileWriteOutOfSpace)
            }
            try FileManager.default.createDirectory(at: path.deletingLastPathComponent(), withIntermediateDirectories: true)
            try JSONSerialization.data(withJSONObject: object, options: [.sortedKeys]).write(to: path, options: .atomic)
            // An atomic write is a new file each time: the flag goes on each one.
            var url = path
            var values = URLResourceValues()
            values.isExcludedFromBackup = true
            do { try url.setResourceValues(values) } catch {
                notesLog.error("notes: could not keep the copy out of backup: \(error.localizedDescription, privacy: .public)")
            }
            return true
        } catch {
            notesLog.error("notes: could not write the copy on disk: \(error.localizedDescription, privacy: .public)")
            return false
        }
    }
}
