import Foundation
import Network

/// *(w10)* A WebSocket server on 127.0.0.1 that says nothing until told: it keeps each connection's first message
/// (the app's hello, `start` with its `start_id`); `name` sends `started` for one session and `stop` sends `stopped`,
/// as a server does once it has confirmed an end (*(w12)* after an `ack` of every sample). Nothing else is answered
/// (no `status`), so no audio is sent.
/// *(w12)* `status` lets audio and messages go, `send` sends any message, and `heard` lists what came after each
/// hello, in order: audio frames (their first sample and count) and messages (their type). `greetings` keeps each hello
/// as sent, `acking` acks every audio frame as it arrives, and `drop` cuts a session's link. *(w15 review)*
/// `messages` keeps every message the app sent after its hello, whole.
final class FakeServer: @unchecked Sendable {
    struct Failed: Error {}

    private let queue = DispatchQueue(label: "com.gregorovich.familiar.probes.fake-server")
    private let listener: NWListener
    private let lock = NSLock()
    private var connections: [(startID: String, connection: NWConnection)] = []
    /// *(w12)* What each session sent after its hello, in arrival order.
    private var log: [String: [Heard]] = [:]
    private var helloLog: [[String: Any]] = []
    /// *(w16)* Every message after each hello, as sent (JSON objects), in arrival order.
    private var messageLog: [String: [[String: Any]]] = [:]
    private var acksAudio = false

    /// *(w12)* One frame from the app: audio (`sample`, `count`) or a message (`type`, and `text` for a `say`;
    /// *(w13)* `id` for one that names a card, such as a `react`, with its `ref` and `verdict`; *(w13 My Card)* a
    /// `leave`'s place as its `sample`).
    struct Heard: Equatable {
        var type: String
        var sample: UInt64 = 0
        var count: Int = 0
        var text: String = ""
        var id: String = ""
        var ref: String = ""
        var verdict: String = ""
    }
    private var all: [NWConnection] = []
    private(set) var port: UInt16 = 0

    init() throws {
        let parameters = NWParameters.tcp
        let websocket = NWProtocolWebSocket.Options()
        websocket.autoReplyPing = true
        parameters.defaultProtocolStack.applicationProtocols.insert(websocket, at: 0)
        parameters.requiredLocalEndpoint = .hostPort(host: .ipv4(.loopback), port: .any)
        let listener = try NWListener(using: parameters)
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
            throw Failed()
        }
        self.port = port
    }

    deinit { close() }

    var url: URL { URL(string: "ws://127.0.0.1:\(port)/ws")! }

    /// The `start_id` of every hello received, in order (one per connection; a reconnect says hello again).
    var hellos: [String] { lock.withLock { connections.map(\.startID) } }

    /// Sends `stopped` on every connection whose hello named `startID`. *(w12)* An `ack` of every sample goes first: a
    /// server confirms an end only once it holds all of it, and the app tries once more on a `stopped` with audio
    /// unsent.
    func stop(_ startID: String) {
        send(#"{"type":"ack","samples":1099511627776}"#, to: startID)
        send(#"{"type":"stopped"}"#, to: startID)
    }

    /// *(w12)* Every hello received, in order, as the app sent it (`start` or `resume`).
    var greetings: [[String: Any]] { lock.withLock { helloLog } }

    /// *(w12)* When on, every audio frame is acked as it arrives (`ack` with the sample after it), as a server that
    /// keeps up does: the app's `stop` waits for the ack of its last sample.
    var acking: Bool {
        get { lock.withLock { acksAudio } }
        set { lock.withLock { acksAudio = newValue } }
    }

    /// *(w12)* Cuts every connection whose hello named `startID`, as a lost link does: the app says hello again.
    func drop(_ startID: String) {
        lock.withLock { connections.filter { $0.startID == startID }.map(\.connection) }.forEach { $0.cancel() }
    }

    /// *(w12)* A `status` with the gate on: the session may send its audio and messages.
    func status(_ startID: String) {
        send(#"{"type":"status","ai_out":false,"mode":"casual"}"#, to: startID)
    }

    /// *(w15 review)* Every message the app sent after its hello on the connections whose hello named `startID`
    /// (audio frames aside), in order: the same log as *(w16)* `messages(_:)`.
    func messages(from startID: String) -> [[String: Any]] {
        messages(startID)
    }

    /// *(w15 review)* Sends one JSON message on every connection whose hello named `startID` (a `status`, an `event`).
    func send(_ object: [String: Any], to startID: String) {
        guard let data = try? JSONSerialization.data(withJSONObject: object) else { return }
        send(String(decoding: data, as: UTF8.self), to: startID)
    }

    /// *(w12)* What the session whose hello carried `startID` sent after it, in order.
    func heard(_ startID: String) -> [Heard] {
        lock.withLock { log[startID] ?? [] }
    }

    /// *(w16)* The messages (not audio) the session whose hello carried `startID` sent after it, whole, in order.
    func messages(_ startID: String) -> [[String: Any]] {
        lock.withLock { messageLog[startID] ?? [] }
    }

    /// Names the session whose hello carried `startID`: `started` with `sessionID`.
    func name(_ startID: String, as sessionID: String) {
        send(#"{"type":"started","session_id":"\#(sessionID)","next_sample":0}"#, to: startID)
    }

    func send(_ text: String, to startID: String) {
        let targets = lock.withLock { connections.filter { $0.startID == startID }.map(\.connection) }
        for connection in targets { Self.send(text, on: connection) }
    }

    private static func send(_ text: String, on connection: NWConnection) {
        let metadata = NWProtocolWebSocket.Metadata(opcode: .text)
        let context = NWConnection.ContentContext(identifier: "message", metadata: [metadata])
        connection.send(content: Data(text.utf8), contentContext: context, isComplete: true,
                        completion: .contentProcessed { _ in })
    }

    func close() {
        listener.cancel()
        lock.withLock { all }.forEach { $0.cancel() }
    }

    private func accept(_ connection: NWConnection) {
        lock.withLock { all.append(connection) }
        connection.start(queue: queue)
        receive(connection, first: true)
    }

    private func receive(_ connection: NWConnection, first: Bool) {
        connection.receiveMessage { [weak self] data, context, _, error in
            guard let self, error == nil else { return }
            var first = first
            if first, let data,
               let hello = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any], hello["type"] != nil {
                let startID = hello["start_id"] as? String ?? hello["session_id"] as? String ?? ""
                self.lock.withLock {
                    self.connections.append((startID, connection))
                    self.helloLog.append(hello)
                }
                first = false
            } else if !first, let data {
                let metadata = context?.protocolMetadata(definition: NWProtocolWebSocket.definition)
                    as? NWProtocolWebSocket.Metadata
                var heard = Heard(type: "audio")
                var sent: [String: Any]?
                if metadata?.opcode == .binary, data.count >= 8 {
                    heard.sample = data.prefix(8).reduce(0) { $0 << 8 | UInt64($1) }
                    heard.count = (data.count - 8) / 2
                    if self.acking {
                        Self.send(#"{"type":"ack","samples":\#(heard.sample + UInt64(heard.count))}"#, on: connection)
                    }
                } else if let msg = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] {
                    heard = Heard(type: msg["type"] as? String ?? "",
                                  sample: (msg["sample"] as? NSNumber)?.uint64Value ?? 0,   // (w13 My Card) a leave's
                                  text: msg["text"] as? String ?? "",
                                  id: msg["id"] as? String ?? "", ref: msg["ref"] as? String ?? "",
                                  verdict: msg["verdict"] as? String ?? "")
                    sent = msg
                }
                self.lock.withLock {
                    if let startID = self.connections.first(where: { $0.connection === connection })?.startID {
                        self.log[startID, default: []].append(heard)
                        if let sent { self.messageLog[startID, default: []].append(sent) }
                    }
                }
            }
            self.receive(connection, first: first)
        }
    }
}
