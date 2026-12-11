// words-relay: the phone's own recognizer (ios/Familiar/LiveWords.swift, SpeechWords) on a Mac, for the words check on
// Atlas, whose iOS simulator has no speech model. Built by checks/words_relay.py:
// `swiftc -swift-version 6 -O ios/Familiar/LiveWords.swift ios/words-relay/main.swift -o <bin>`.
//
//   words-relay serve --ready <file>
//       Listens on 127.0.0.1 (a free port) and writes {"port": n, "pid": n} to <file> once it does. Each connection is
//       one recognizer run, RelayWords's wire: in, per chunk, an 8-byte big-endian session sample index, a 4-byte
//       big-endian byte count and the PCM (s16le mono 16 kHz); out, one JSON WordsEvent.Wire per line. Every event is
//       also printed on stdout as one JSON line with `at` (local time, with offset), `conn` and the wire fields; each
//       connection's first chunk prints a `fed` line with its sample.
//   words-relay file <wav> [--from-sample N]
//       Feeds <wav> to one SpeechWords in real time, in 0.2 s chunks numbered from session sample N (default 0), and
//       prints each event the same way with `t`, seconds since the first chunk; then `{"done": ...}`. Exit 0.
//
// Stops on SIGTERM or SIGINT.
@preconcurrency import AVFoundation
import Foundation
import Network

func stamp(_ date: Date = Date()) -> String {
    let f = ISO8601DateFormatter()
    f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    f.timeZone = .current
    return f.string(from: date)
}

let printLock = NSLock()

func emit(_ fields: [String: Any]) {
    var row = fields
    if row["at"] == nil { row["at"] = stamp() }
    guard let data = try? JSONSerialization.data(withJSONObject: row, options: [.sortedKeys]) else { return }
    printLock.withLock {
        FileHandle.standardOutput.write(data)
        FileHandle.standardOutput.write(Data("\n".utf8))
    }
}

func fields(_ event: WordsEvent) -> [String: Any] {
    guard let data = try? JSONEncoder().encode(event.wire),
          let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return [:] }
    return object
}

/// One connection: frames in, a SpeechWords run, events out.
final class Session: @unchecked Sendable {
    let id: Int
    let connection: NWConnection
    private var words: SpeechWords?
    private var pending = Data()
    private var fed = false

    init(id: Int, connection: NWConnection) {
        self.id = id
        self.connection = connection
    }

    func start(on queue: DispatchQueue) {
        let id = self.id
        let connection = self.connection
        words = SpeechWords(locale: Locale(identifier: "en-US")) { event in
            var row = fields(event)
            row["conn"] = id
            emit(row)
            guard var line = try? JSONEncoder().encode(event.wire) else { return }
            line.append(0x0A)
            connection.send(content: line, completion: .idempotent)
        }
        connection.stateUpdateHandler = { [weak self] state in
            switch state {
            case .failed, .cancelled: self?.close()
            default: break
            }
        }
        connection.start(queue: queue)
        emit(["conn": id, "open": true])
        receive()
    }

    private func receive() {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 1 << 16) { [weak self] data, _, done, error in
            guard let self else { return }
            if let data { self.take(data) }
            if done || error != nil {
                self.close()
                return
            }
            self.receive()
        }
    }

    private func take(_ data: Data) {
        pending.append(data)
        while pending.count >= 12 {
            let bytes = [UInt8](pending.prefix(12))
            let sample = bytes[0..<8].reduce(UInt64(0)) { $0 << 8 | UInt64($1) }
            let count = Int(bytes[8..<12].reduce(UInt32(0)) { $0 << 8 | UInt32($1) })
            guard pending.count >= 12 + count else { return }
            let pcm = Data(pending.dropFirst(12).prefix(count))
            pending = Data(pending.dropFirst(12 + count))
            if !fed {
                fed = true
                emit(["conn": id, "fed": Int(sample)])
            }
            words?.feed(pcm, at: sample)
        }
    }

    func close() {
        guard let words else { return }
        self.words = nil
        words.stop()
        connection.cancel()
        emit(["conn": id, "closed": true])
    }
}

final class Relay: @unchecked Sendable {
    private let queue = DispatchQueue(label: "words-relay")
    private var sessions: [Session] = []
    private var listener: NWListener?

    func serve(ready: String) throws {
        let parameters = NWParameters.tcp
        parameters.requiredLocalEndpoint = NWEndpoint.hostPort(host: "127.0.0.1", port: .any)
        let listener = try NWListener(using: parameters)
        listener.stateUpdateHandler = { state in
            switch state {
            case .ready:
                let port = Int(listener.port?.rawValue ?? 0)
                let info = ["port": port, "pid": Int(getpid())]
                let data = (try? JSONSerialization.data(withJSONObject: info)) ?? Data()
                FileManager.default.createFile(atPath: ready, contents: data)
                emit(["listening": port])
            case .failed(let error):
                emit(["failed": "\(error)"])
                exit(1)
            default:
                break
            }
        }
        listener.newConnectionHandler = { [weak self] connection in
            guard let self else { return }
            let session = Session(id: self.sessions.count + 1, connection: connection)
            self.sessions.append(session)
            session.start(on: self.queue)
        }
        listener.start(queue: queue)
        self.listener = listener
    }
}

/// Feeds a file in real time to one SpeechWords, numbering chunks from `first`.
func feedFile(_ path: String, first: UInt64) async throws {
    let file = try AVAudioFile(forReading: URL(fileURLWithPath: path))
    guard let whole = AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: AVAudioFrameCount(file.length)) else {
        throw CocoaError(.fileReadCorruptFile)
    }
    try file.read(into: whole)
    guard let converter = AVAudioConverter(from: file.processingFormat, to: pipelineFormat),
          let pcm = AVAudioPCMBuffer(pcmFormat: pipelineFormat, frameCapacity: AVAudioFrameCount(
            Double(whole.frameLength) * 16_000 / file.processingFormat.sampleRate) + 1024) else {
        throw CocoaError(.fileReadCorruptFile)
    }
    let once = FirstOnly()
    var error: NSError?
    converter.convert(to: pcm, error: &error) { _, status in
        guard once.first() else {
            status.pointee = .endOfStream
            return nil
        }
        status.pointee = .haveData
        return whole
    }
    if let error { throw error }
    let t0 = Date()
    let words = SpeechWords(locale: Locale(identifier: "en-US")) { event in
        var row = fields(event)
        row["t"] = (Date().timeIntervalSince(t0) * 1000).rounded() / 1000
        emit(row)
    }
    // Let the model get ready first, as a session's run does while capture starts.
    try await Task.sleep(for: .seconds(2))
    let samples = Int(pcm.frameLength)
    let chunk = 3_200
    var at = 0
    let start = Date()
    while at < samples {
        let n = min(chunk, samples - at)
        let data = Data(bytes: pcm.int16ChannelData![0].advanced(by: at), count: n * 2)
        words.feed(data, at: first + UInt64(at))
        at += n
        let due = start.addingTimeInterval(Double(at) / 16_000)
        let wait = due.timeIntervalSinceNow
        if wait > 0 { try await Task.sleep(for: .seconds(wait)) }
    }
    emit(["fed_s": Double(samples) / 16_000])
    try await Task.sleep(for: .seconds(3))
    words.stop()
    emit(["done": true])
}

signal(SIGTERM) { _ in exit(0) }
signal(SIGINT) { _ in exit(0) }

let arguments = CommandLine.arguments
let relay = Relay()
switch arguments.dropFirst().first {
case "serve":
    guard let i = arguments.firstIndex(of: "--ready"), i + 1 < arguments.count else {
        FileHandle.standardError.write(Data("usage: words-relay serve --ready <file>\n".utf8))
        exit(2)
    }
    do {
        try relay.serve(ready: arguments[i + 1])
    } catch {
        emit(["failed": "\(error)"])
        exit(1)
    }
    dispatchMain()
case "file":
    guard arguments.count >= 3 else {
        FileHandle.standardError.write(Data("usage: words-relay file <wav> [--from-sample N]\n".utf8))
        exit(2)
    }
    let path = arguments[2]
    let first = arguments.firstIndex(of: "--from-sample").flatMap { i in
        i + 1 < arguments.count ? UInt64(arguments[i + 1]) : nil
    } ?? 0
    Task {
        do {
            try await feedFile(path, first: first)
            exit(0)
        } catch {
            emit(["failed": "\(error)"])
            exit(1)
        }
    }
    dispatchMain()
default:
    FileHandle.standardError.write(Data("usage: words-relay serve --ready <file> | file <wav> [--from-sample N]\n".utf8))
    exit(2)
}
