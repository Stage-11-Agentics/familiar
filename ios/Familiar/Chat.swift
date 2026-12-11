import Foundation
import Observation
import SwiftUI
import os

/// *(w22 CH)* The free chat, for a check's failed run (`app.log`). His words never go in the log: sizes and outcomes do.
let chatLog = Logger(subsystem: "com.gregorovich.familiar", category: "chat")

/// *(w22 CH)* One message of the free chat: his (`user`) or the agent's (`assistant`).
struct FreeChatMessage: Codable, Equatable, Identifiable, Sendable {
    let id: String
    let role: String
    var text: String
    let at: Date

    var mine: Bool { role == "user" }
}

/// *(w22 CH)* The free chat with the agent, apart from the room, the cards and any session (PROTOCOL.md, "Free chat"):
/// the conversation is kept in `Application Support/Familiar/chat.json` and sent whole on each turn (`POST /chat`). No
/// deadline: the phone waits as long as the model takes (the request may sit 30 minutes before the link counts as
/// lost). A turn that got no answer stays; TRY AGAIN sends it again, and words typed meanwhile join it.
@MainActor @Observable
final class ChatStore {
    /// Where the phone keeps the conversation; probes point it at a file of their own.
    nonisolated(unsafe) static var file: URL?
    static var defaultFile: URL { file ?? LocalSession.root.appendingPathComponent("chat.json") }

    let path: URL
    private(set) var chatID: String
    private(set) var messages: [FreeChatMessage] = []
    /// Since when an answer has been awaited; nil when none is.
    private(set) var waitingSince: Date?
    /// Why the last turn got no answer, in words; nil when it did.
    private(set) var failure: String?

    @ObservationIgnored private var task: Task<Void, Never>?

    init(path: URL = ChatStore.defaultFile) {
        self.path = path
        chatID = Self.newID()
        load()
    }

    var waiting: Bool { waitingSince != nil }

    /// His words, kept and sent with the whole conversation. False when there is nothing to send or an answer is
    /// already awaited.
    @discardableResult
    func send(_ text: String, agent: Agent, url: URL?) -> Bool {
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty, !waiting else { return false }
        if let last = messages.last, last.mine {
            // The last turn got no answer: what he types now joins it, so turns still alternate.
            messages[messages.count - 1].text = last.text + "\n\n" + words
        } else {
            messages.append(FreeChatMessage(id: UUID().uuidString, role: "user", text: words, at: Date()))
        }
        save()
        ask(agent: agent, url: url)
        return true
    }

    /// TRY AGAIN: the unanswered turn, sent again.
    func retry(agent: Agent, url: URL?) {
        guard !waiting, messages.last?.mine == true else { return }
        ask(agent: agent, url: url)
    }

    /// NEW CHAT: the conversation put away (the server keeps its copy) and a fresh one begun.
    func startOver() {
        task?.cancel()
        task = nil
        waitingSince = nil
        failure = nil
        messages = []
        chatID = Self.newID()
        save()
        chatLog.notice("chat: new \(self.chatID, privacy: .public)")
    }

    private func ask(agent: Agent, url: URL?) {
        guard let url else {
            failure = "No server to ask."
            return
        }
        failure = nil
        waitingSince = Date()
        let body: [String: Any] = [
            "id": chatID, "agent": agent.rawValue,
            "messages": messages.map { ["role": $0.role, "text": $0.text] },
        ]
        let payload = (try? JSONSerialization.data(withJSONObject: body)) ?? Data()
        let id = chatID
        let count = messages.count
        chatLog.notice("chat: asking \(id, privacy: .public), \(count) messages")
        task = Task { [weak self] in
            let outcome = await Self.exchange(url, body: payload)
            guard let self, !Task.isCancelled, self.chatID == id else { return }
            self.waitingSince = nil
            switch outcome {
            case .success(let text):
                self.messages.append(FreeChatMessage(id: UUID().uuidString, role: "assistant", text: text, at: Date()))
                self.save()
                chatLog.notice("chat: answered \(id, privacy: .public), \(text.count) characters")
            case .failure(let why):
                self.failure = why.message
                chatLog.error("chat: no answer \(id, privacy: .public): \(why.message, privacy: .public)")
            }
        }
    }

    struct Failed: Error { let message: String }

    nonisolated private static let session: URLSession = {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.urlCache = nil
        configuration.timeoutIntervalForRequest = 1800     // the server sends nothing until the model has answered
        configuration.timeoutIntervalForResource = 3600
        configuration.waitsForConnectivity = false     // no link: say so at once (TRY AGAIN), never sit on THINKING
        return URLSession(configuration: configuration)
    }()

    nonisolated private static func exchange(_ url: URL, body: Data) async -> Result<String, Failed> {
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 1800)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = body
        do {
            let (data, response) = try await session.data(for: request)
            let object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
            switch (response as? HTTPURLResponse)?.statusCode ?? 0 {
            case 200:
                guard let text = object?["text"] as? String, !text.isEmpty else {
                    return .failure(Failed(message: "The answer came back empty."))
                }
                return .success(text)
            case 404: return .failure(Failed(message: "This server has no chat yet (it comes with the next deploy)."))
            case let code: return .failure(Failed(message: (object?["error"] as? String) ?? "HTTP \(code)"))
            }
        } catch {
            return .failure(Failed(message: error.localizedDescription))
        }
    }

    private struct Kept: Codable {
        let id: String
        let messages: [FreeChatMessage]
    }

    private func load() {
        guard let data = try? Data(contentsOf: path),
              let kept = try? JSONDecoder().decode(Kept.self, from: data) else { return }
        chatID = kept.id
        messages = kept.messages
        // Closed while an answer was awaited: say so, so TRY AGAIN is there (the server keeps the answer if it came).
        if messages.last?.mine == true { failure = "The app closed before the answer came." }
    }

    private func save() {
        do {
            try FileManager.default.createDirectory(at: path.deletingLastPathComponent(), withIntermediateDirectories: true)
            try JSONEncoder().encode(Kept(id: chatID, messages: messages)).write(to: path, options: .atomic)
        } catch {
            chatLog.error("chat: not written: \(error.localizedDescription, privacy: .public)")
        }
    }

    nonisolated static func newID() -> String {
        "c" + (0..<16).map { _ in String(Int.random(in: 0..<16), radix: 16) }.joined()
    }
}

/// *(w22 CH)* CHAT in the Menu's place: the conversation, newest at the foot, and the box with SEND under it. No session
/// needed, on or off the record. Identifiers: `chat.view` (the sheet), `chat.free.message.<n>` (label its text, value
/// `you` or `agent`), `chat.free.thinking`, `chat.free.failed`, `chat.free.retry`, `chat.free.field`, `chat.free.send`,
/// `chat.free.new` (NEW CHAT, in the bar).
struct ChatSheet: View {
    let model: AppModel
    static let draftKey = "chat.free"

    @Environment(\.still) private var still
    @FocusState private var typing: Bool
    @State private var draft = ""

    var body: some View {
        let store = model.chat
        let empty = draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        VStack(spacing: 0) {
            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 18) {
                        if store.messages.isEmpty {
                            Caption("Just you and \(model.agent.displayName). No cards, no clock.", size: 11,
                                    color: Theme.text2)
                                .padding(.top, 6)
                        }
                        ForEach(Array(store.messages.enumerated()), id: \.element.id) { n, message in
                            bubble(message, n)
                        }
                        if let since = store.waitingSince {
                            TimelineView(.periodic(from: since, by: 1)) { context in
                                Caption("\(model.agent.displayName) · thinking · \(Self.clock(context.date.timeIntervalSince(since)))",
                                        size: 11, color: Theme.accent)
                                    .monospacedDigit()
                            }
                            .accessibilityIdentifier("chat.free.thinking")
                        }
                        if let failure = store.failure {
                            VStack(alignment: .leading, spacing: 8) {
                                Text("No answer: \(failure)")
                                    .font(Theme.sans(14))
                                    .foregroundStyle(Theme.accent)
                                    .fixedSize(horizontal: false, vertical: true)
                                    .accessibilityIdentifier("chat.free.failed")
                                Button("Try again") { model.retryChat() }
                                    .buttonStyle(FlatButtonStyle(inverted: false, height: 40))
                                    .frame(width: 140)
                                    .accessibilityIdentifier("chat.free.retry")
                            }
                        }
                        Color.clear.frame(height: 1).id("foot")
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 14)
                }
                .scrollDismissesKeyboard(.interactively)
                .onAppear { proxy.scrollTo("foot", anchor: .bottom) }
                .onChange(of: store.messages.count) { _, _ in
                    withAnimation(still ? nil : .easeOut(duration: 0.2)) { proxy.scrollTo("foot", anchor: .bottom) }
                }
                .onChange(of: store.waiting) { _, _ in proxy.scrollTo("foot", anchor: .bottom) }
                .onChange(of: store.failure) { _, _ in
                    // After the failure's line is drawn, so it is in view, not under the fold of a long answer.
                    DispatchQueue.main.async { proxy.scrollTo("foot", anchor: .bottom) }
                }
            }
            HStack(alignment: .bottom, spacing: 8) {
                TextField("", text: $draft, prompt: Text("Say anything").foregroundStyle(Theme.dim), axis: .vertical)
                    .font(Theme.sans(17))
                    .lineLimit(1...8)
                    .focused($typing)
                    .padding(10)
                    .background(Theme.field)
                    .overlay(Rectangle().stroke(typing ? Theme.ink : Theme.edge, lineWidth: 1))
                    .accessibilityIdentifier("chat.free.field")
                Button("Send", action: send)
                    .buttonStyle(FlatButtonStyle(inverted: true, height: 44))
                    .frame(width: 84)
                    .disabled(empty || store.waiting)
                    .opacity(empty || store.waiting ? 0.45 : 1)
                    .accessibilityIdentifier("chat.free.send")
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
            .overlay(alignment: .top) { Rectangle().fill(Theme.edge).frame(height: 1) }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .onAppear { draft = model.drafts[Self.draftKey] ?? "" }
        .onChange(of: draft) { _, text in model.drafts[Self.draftKey] = text.isEmpty ? nil : text }
    }

    private func bubble(_ message: FreeChatMessage, _ n: Int) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Caption(message.mine ? "You · \(Self.time(message.at))" : "\(model.agent.displayName) · \(Self.time(message.at))",
                    size: 10.5, color: message.mine ? Theme.text2 : Theme.accent)
            Text(Self.rendered(message.text))
                .font(Theme.sans(message.mine ? 16 : 17))
                .foregroundStyle(message.mine ? Theme.text2 : Theme.text)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.leading, message.mine ? 28 : 0)
        .accessibilityElement(children: .combine)
        .accessibilityLabel(message.text)
        .accessibilityValue(message.mine ? "you" : "agent")
        .accessibilityIdentifier("chat.free.message.\(n)")
    }

    /// The text with its inline markdown (bold, italic, code, links) drawn, its line breaks kept.
    static func rendered(_ text: String) -> AttributedString {
        (try? AttributedString(markdown: text, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace)))
            ?? AttributedString(text)
    }

    /// A message's time on his 12-hour clock (`10:02 AM`), with the day when it is not today.
    static func time(_ date: Date) -> String {
        Calendar.current.isDateInToday(date)
            ? date.formatted(date: .omitted, time: .shortened)
            : date.formatted(.dateTime.weekday(.abbreviated).hour().minute())
    }

    nonisolated static func clock(_ seconds: TimeInterval) -> String {
        let s = max(0, Int(seconds))
        return String(format: "%d:%02d", s / 60, s % 60)
    }

    private func send() {
        guard model.sendChat(draft) else { return }
        draft = ""
    }

    /// The bar's label: NEW CHAT once there is a conversation, else CHAT.
    @ViewBuilder
    static func barLabel(_ model: AppModel) -> some View {
        if model.chat.messages.isEmpty {
            Caption("Chat", size: 11, color: Theme.text)
                .accessibilityIdentifier("drawer.title")
        } else {
            BarTag(words: "New chat") { model.chat.startOver() }
                .accessibilityIdentifier("chat.free.new")
        }
    }
}

/// *(w22 CH)* The right half of the FEEDBACK row: CHAT, the free chat in the Menu's place.
struct ChatDoor: View {
    let model: AppModel

    var body: some View {
        let value = model.chat.waiting ? "Thinking" : model.chat.messages.isEmpty ? "" : "\(model.chat.messages.count)"
        Button { model.drawer = .chat } label: {
            HStack(spacing: 10) {
                Text("Chat").font(Theme.sans(17, .medium)).foregroundStyle(Theme.text)
                    .lineLimit(1)
                    .fixedSize()
                Text(value.uppercased())
                    .font(Theme.mono(11, .semibold))
                    .tracking(0.66)
                    .foregroundStyle(model.chat.waiting ? Theme.accent : Theme.text2)
                    .lineLimit(1)
                    .frame(maxWidth: .infinity, alignment: .trailing)
                Text("→").font(Theme.mono(12, .semibold)).foregroundStyle(Theme.text)
            }
            .padding(.leading, 12)
            .frame(maxWidth: .infinity, minHeight: 48, maxHeight: 48)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .frame(maxWidth: .infinity)
        .accessibilityLabel("Chat with \(model.agent.displayName)")
        .accessibilityValue(value)
        .accessibilityIdentifier("chat.free.open")
    }
}
