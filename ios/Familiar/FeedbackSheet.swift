import Foundation
import Observation
import SwiftUI
import os

/// *(w22 D3)* His feedback by a FEEDBACK key, for a check's failed run (`app.log`). His words never go in the log: the
/// item's ref and its state do.
let feedbackLog = Logger(subsystem: "com.gregorovich.familiar", category: "feedback")

/// *(w22 D3)* One line of his for the Captain, as the phone keeps it: on its way (`waiting`), held because the server
/// does not take the key's message yet (`oldServer`), refused (`refused`, with why), or logged there (`noted`).
struct FeedbackItem: Equatable, Sendable, Identifiable {
    enum State: String, Sendable { case waiting, oldServer = "old_server", refused, noted }

    let ref: String
    let text: String
    /// The card whose page he wrote it on, as a `say` names its subject (`{id, kind, text}`).
    var about: [String: String]?
    let at: String
    /// The session he wrote it in, when the server had named it.
    var session: String?
    var state: State = .waiting
    var why = ""

    var id: String { ref }

    var message: [String: Any] {
        var message: [String: Any] = ["type": "feedback", "ref": ref, "text": text, "at": at]
        if let about { message["about"] = about }
        if let session { message["session_id"] = session }
        return message
    }

    /// Its state under its words on the FEEDBACK sheet.
    var stateLine: String {
        switch state {
        case .waiting: "Saved on the phone · sending"
        case .oldServer: "Saved on the phone · goes after the server update"
        case .refused: "Not noted: \(why)"
        case .noted: "Noted for the Captain"
        }
    }

    /// The same in the few words the box on a card's page has room for.
    var shortLine: String {
        switch state {
        case .waiting: "Saved · sending"
        case .oldServer: "Saved on phone"
        case .refused: "Not noted"
        case .noted: "Noted"
        }
    }
}

/// *(w22 D3)* The outbox of the FEEDBACK keys (PROTOCOL.md, "Day 2 (w22)", D3), made as the notes' is (`NoteStore`): an
/// item is written first to `Application Support/Familiar/feedback.json` and sent as `feedback` on a WebSocket link of
/// its own, so it goes with a session or none, on the record or off. It goes at SEND, at launch, at the front, on each
/// session link that comes up, and while one waits after a link that failed or an answer that never came (30 s, doubling
/// to 5 minutes), until the server answers it: the `feedback` card carrying its `ref` (noted), or an `error` with that
/// ref (refused, never sent again). A server without the message answers `bad_message` naming it, with no ref: the items
/// stay on the phone. The server logs an item once however often its ref arrives.
@MainActor @Observable
final class FeedbackStore {
    /// Where the phone keeps what waits; probes point it at a file of their own.
    nonisolated(unsafe) static var file: URL?
    static var defaultFile: URL { file ?? LocalSession.root.appendingPathComponent("feedback.json") }
    /// Whether items go to the server at all: off under the probes unless one turns it on.
    nonisolated(unsafe) static var sending = !LaunchConfig.underTest
    /// How long a link waits for the answers to what it sent (probes shorten it).
    nonisolated(unsafe) static var answerWait: TimeInterval = 10
    /// The first wait before an item that got no answer goes again; doubled after each, to 5 minutes.
    nonisolated(unsafe) static var retryGap: TimeInterval = 30
    /// Probes: the next write fails, as on a full disk.
    nonisolated(unsafe) static var failNextWrite = false

    let path: URL
    /// What waits on the phone, and what was noted since the app started, in the order sent.
    private(set) var items: [FeedbackItem] = []
    /// A link is open, sending.
    private(set) var linking = false
    /// The last link's outcome, for the probes: `noted 1`, `old server`, `no answer`, `failed: <why>`.
    private(set) var last = ""
    /// The last item could not be written: nothing was kept, and the box still holds his words.
    private(set) var writeFailed = false

    /// The server's confirmation card for an item, as it came.
    @ObservationIgnored var confirmed: ((Data) -> Void)?
    @ObservationIgnored private var server: URL?
    @ObservationIgnored private var again = false
    @ObservationIgnored private var failures = 0
    @ObservationIgnored private var retry: Task<Void, Never>?
    @ObservationIgnored private var socket: URLSessionWebSocketTask?
    @ObservationIgnored private let session = URLSession(configuration: .ephemeral)

    init(path: URL = FeedbackStore.defaultFile) {
        self.path = path
        items = Self.read(path)
    }

    /// Those not on the server yet and not refused.
    var waiting: [FeedbackItem] { items.filter { $0.state == .waiting || $0.state == .oldServer } }

    func item(_ ref: String) -> FeedbackItem? { items.first { $0.ref == ref } }

    /// He sent an item: written on the phone, then sent. Empty words keep nothing; nor does a phone that cannot write
    /// (`writeFailed`): nil.
    @discardableResult
    func save(text: String, about: [String: String]?, session id: String?, server: URL?,
              now: Date = Date()) -> FeedbackItem? {
        writeFailed = false
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty else { return nil }
        let ref = "k" + UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        let item = FeedbackItem(ref: ref, text: words, about: about, at: Clock.stamp(now), session: id)
        items.append(item)
        guard write() else {
            items.removeAll { $0.ref == ref }
            writeFailed = true
            return nil
        }
        feedbackLog.notice("item \(ref, privacy: .public) saved")
        flush(server, why: "send")
        return item
    }

    /// What waits is sent. One link at a time; one asked for while it is open goes when it closes.
    func flush(_ server: URL?, why: String) {
        if let server { self.server = server }
        guard Self.sending, let url = self.server else { return }
        let batch = waiting
        guard !batch.isEmpty else { return }
        guard !linking else {
            again = true
            return
        }
        retry?.cancel()
        retry = nil
        linking = true
        let task = session.webSocketTask(with: url)
        task.maximumMessageSize = 8 << 20
        socket = task
        task.resume()
        feedbackLog.notice("a link for \(batch.count) (\(why, privacy: .public))")
        let deadline = Task { @MainActor [weak self] in
            try? await Task.sleep(for: .seconds(Self.answerWait))
            guard !Task.isCancelled, self?.socket === task else { return }
            task.cancel(with: .normalClosure, reason: nil)
        }
        Task { @MainActor [weak self] in
            var unanswered = Set(batch.map(\.ref))
            var outcome = "no answer"
            do {
                for item in batch {
                    let data = try JSONSerialization.data(withJSONObject: item.message)
                    try await task.send(.string(String(decoding: data, as: UTF8.self)))
                }
                while !unanswered.isEmpty {
                    let data: Data
                    switch try await task.receive() {
                    case .string(let text): data = Data(text.utf8)
                    case .data(let bytes): data = bytes
                    @unknown default: continue
                    }
                    guard let self else { break }
                    switch self.answered(data, sent: unanswered) {
                    case .settled(let ref): unanswered.remove(ref)
                    case .oldServer:
                        outcome = "old server"
                        unanswered = []
                    case .nothing: break
                    }
                }
                if outcome != "old server" { outcome = "noted \(batch.count)" }
            } catch {
                if (error as? URLError)?.code != .cancelled, task.closeCode == .invalid {
                    outcome = "failed: \(error.localizedDescription)"
                }
            }
            deadline.cancel()
            task.cancel(with: .normalClosure, reason: nil)
            self?.closed(task, outcome: outcome)
        }
    }

    private enum Answer { case settled(String), oldServer, nothing }

    private func answered(_ data: Data, sent: Set<String>) -> Answer {
        guard let msg = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return .nothing }
        let ref = msg["ref"] as? String
        switch msg["type"] as? String {
        case "card":
            guard let ref, sent.contains(ref) else { return .nothing }
            settle(ref, .noted)
            confirmed?(data)
            return .settled(ref)
        case "error":
            let words = msg["message"] as? String ?? ""
            if let ref, sent.contains(ref) {
                settle(ref, .refused, why: words)
                return .settled(ref)
            }
            guard msg["code"] as? String == "bad_message", words.contains("'feedback'") else { return .nothing }
            for ref in sent { settle(ref, .oldServer) }
            return .oldServer
        default:
            return .nothing
        }
    }

    private func settle(_ ref: String, _ state: FeedbackItem.State, why: String = "") {
        guard let i = items.firstIndex(where: { $0.ref == ref }) else { return }
        items[i].state = state
        items[i].why = why
        write()
        feedbackLog.notice("item \(ref, privacy: .public) \(state.rawValue, privacy: .public)")
    }

    private func closed(_ task: URLSessionWebSocketTask, outcome: String) {
        guard socket === task else { return }
        socket = nil
        linking = false
        last = outcome
        feedbackLog.notice("link closed, \(outcome, privacy: .public); \(self.waiting.count) waiting")
        if outcome.hasPrefix("noted") || outcome == "old server" { failures = 0 }
        if again {
            again = false
            flush(nil, why: "asked meanwhile")
            return
        }
        // One with no answer, or a link that failed, goes again later; an old server is asked again at the next front.
        guard items.contains(where: { $0.state == .waiting }) else { return }
        failures += 1
        let wait = min(Self.retryGap * pow(2, Double(failures - 1)), 300)
        retry = Task { @MainActor [weak self] in
            try? await Task.sleep(for: .seconds(wait))
            guard !Task.isCancelled else { return }
            self?.flush(nil, why: "again")
        }
    }

    // MARK: on disk

    /// FAMILIAR_RESET: what waits goes, and the file with it.
    func forget() {
        retry?.cancel()
        retry = nil
        socket?.cancel(with: .normalClosure, reason: nil)
        socket = nil
        linking = false
        again = false
        failures = 0
        items = []
        try? FileManager.default.removeItem(at: path)
    }

    /// What waits at `path`, leniently; nothing when there is no file or it does not read.
    nonisolated static func read(_ path: URL) -> [FeedbackItem] {
        guard let data = try? Data(contentsOf: path),
              let object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return [] }
        return (object["items"] as? [Any] ?? []).compactMap { entry in
            guard let d = entry as? [String: Any], let ref = d["ref"] as? String, let text = d["text"] as? String,
                  let at = d["at"] as? String else { return nil }
            var item = FeedbackItem(ref: ref, text: text, about: d["about"] as? [String: String], at: at,
                                    session: d["session_id"] as? String)
            item.state = (d["state"] as? String).flatMap(FeedbackItem.State.init(rawValue:)) ?? .waiting
            item.why = d["why"] as? String ?? ""
            return item
        }
    }

    /// What is not yet on the server, written atomically and kept out of iCloud Backup. False when it could not be.
    @discardableResult
    private func write() -> Bool {
        let kept = items.filter { $0.state != .noted }.map { item -> [String: Any] in
            var entry = item.message
            entry["type"] = nil
            entry["state"] = item.state.rawValue
            entry["why"] = item.why
            return entry
        }
        do {
            if Self.failNextWrite {
                Self.failNextWrite = false
                throw CocoaError(.fileWriteOutOfSpace)
            }
            try FileManager.default.createDirectory(at: path.deletingLastPathComponent(), withIntermediateDirectories: true)
            try JSONSerialization.data(withJSONObject: ["version": 1, "items": kept], options: [.sortedKeys])
                .write(to: path, options: .atomic)
            // An atomic write is a new file each time: the flag goes on each one.
            var url = path
            var values = URLResourceValues()
            values.isExcludedFromBackup = true
            try? url.setResourceValues(values)
            return true
        } catch {
            feedbackLog.error("could not write the outbox: \(error.localizedDescription, privacy: .public)")
            return false
        }
    }
}

/// *(w22 D3)* FEEDBACK, the Menu's first row that opens a view (live, and on the start screen's Menu): `feedback.open`,
/// its value what waits on the phone.
struct FeedbackDoor: View {
    let model: AppModel

    /// *(w22 CH)* The row is shared: FEEDBACK on the left half, CHAT (the free chat) on the right, so the Menu still fits
    /// a 402 x 874 phone with no scroll. `feedback.open` keeps its label and value.
    var body: some View {
        let waiting = model.captainBox.waiting.count
        let value = waiting == 0 ? "To the Captain" : "\(waiting) on the phone"
        HStack(spacing: 0) {
            Button { model.drawer = .feedback } label: {
                HStack(spacing: 10) {
                    Text("Feedback").font(Theme.sans(17, .medium)).foregroundStyle(Theme.text)
                        .lineLimit(1)
                        .fixedSize()
                    Text(waiting == 0 ? "" : "\(waiting) WAITING")
                        .font(Theme.mono(11, .semibold))
                        .tracking(0.66)
                        .foregroundStyle(Theme.text2)
                        .lineLimit(1)
                        .frame(maxWidth: .infinity, alignment: .trailing)
                    Text("→").font(Theme.mono(12, .semibold)).foregroundStyle(Theme.text)
                }
                .padding(.trailing, 12)
                .frame(maxWidth: .infinity, minHeight: 48, maxHeight: 48)
                .contentShape(Rectangle())
            }
            .buttonStyle(PressDim())
            .frame(maxWidth: .infinity)
            .accessibilityLabel("Feedback")
            .accessibilityValue(value)
            .accessibilityIdentifier("feedback.open")
            Rectangle().fill(Theme.ruleSoft).frame(width: 1, height: 28)
            ChatDoor(model: model)
        }
        .frame(height: 48)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
    }
}

/// *(w22 D3)* FEEDBACK in the Menu's place: the box with the keyboard up, SEND, and under them what he sent, newest
/// first, each with what became of it. It needs no session and works off the record. Identifiers: `feedback.field`,
/// `feedback.send`, `feedback.failed`, `feedback.item.<n>` (label its words, value its state; 0 the newest).
struct FeedbackSheet: View {
    let model: AppModel
    /// The key its unsent words are kept under (`AppModel.drafts`).
    static let draftKey = "feedback"
    static let shown = 3

    @Environment(\.still) private var still
    @FocusState private var typing: Bool
    @State private var draft = ""
    /// The keyboard on its way up; SEND and leaving the sheet call it off.
    @State private var focusing: Task<Void, Never>?

    var body: some View {
        let empty = draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        VStack(alignment: .leading, spacing: 10) {
            Caption("A note about Familiar, for the Captain", size: 11, color: Theme.accent)
            TextField("", text: $draft, prompt: Text("What should be different?").foregroundStyle(Theme.dim),
                      axis: .vertical)
                .font(Theme.sans(19))
                .lineLimit(5, reservesSpace: true)
                .focused($typing)
                .padding(10)
                .background(Theme.field)
                .overlay(Rectangle().stroke(typing ? Theme.ink : Theme.edge, lineWidth: 1))
                .accessibilityIdentifier("feedback.field")
            Button("Send", action: send)
                .buttonStyle(FlatButtonStyle(inverted: true, height: 52))
                .disabled(empty)
                .opacity(empty ? 0.45 : 1)
                .accessibilityIdentifier("feedback.send")
            if model.captainBox.writeFailed {
                Text("Not saved: the phone could not write it. Your words are still here; SEND again.")
                    .font(Theme.sans(14))
                    .foregroundStyle(Theme.accent)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("feedback.failed")
            }
            ForEach(Array(model.captainBox.items.reversed().prefix(Self.shown).enumerated()), id: \.element.ref) { n, item in
                row(item, n)
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 12)
        .padding(.top, 14)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .onAppear {
            draft = model.drafts[Self.draftKey] ?? ""
            focusing = Task { @MainActor in
                // After the sheet has come to rest.
                try? await Task.sleep(for: .milliseconds(still ? 0 : 280))
                if !Task.isCancelled { typing = true }
            }
        }
        .onDisappear { focusing?.cancel() }
        .onChange(of: draft) { _, text in model.drafts[Self.draftKey] = text.isEmpty ? nil : text }
    }

    private func row(_ item: FeedbackItem, _ n: Int) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(item.text)
                .font(Theme.sans(15))
                .foregroundStyle(Theme.text)
                .lineLimit(2)
            Caption(item.stateLine, size: 10.5, color: item.state == .noted ? Theme.text2 : Theme.accent)
                .lineLimit(1)
        }
        .frame(maxWidth: .infinity, minHeight: 58, alignment: .leading)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(item.text)
        .accessibilityValue(item.state.rawValue)
        .accessibilityIdentifier("feedback.item.\(n)")
    }

    /// SEND: kept and on its way; the keyboard goes down so what became of it is in view.
    private func send() {
        focusing?.cancel()
        guard model.sendFeedback(draft) != nil else { return }
        draft = ""
        typing = false
    }
}
