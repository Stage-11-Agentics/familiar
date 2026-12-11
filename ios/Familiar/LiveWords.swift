@preconcurrency import AVFoundation
import Foundation
import Network
import Speech

// The phone's own words (PROTOCOL.md, "The iPhone app", w6): speech-to-text on this phone, fed the session's recorded
// audio from the capture pipeline, shown on the live screen while Atlas's line for the same speech is on its way.
// Nothing here is stored or sent: *(w16)* the session engine sends each final result as a `words` line, and the
// server decides on it at once (PROTOCOL.md, "The phone's lines, sent"). This file has no UI and no app
// types, so the words relay (`ios/words-relay`) compiles it for macOS and runs the same recognizer on Atlas.

/// One word heard, with its place in the session's stored audio (seconds from the session's first sample). The text
/// is as the recognizer wrote it, with its leading space and any punctuation after it.
struct HeardWord: Codable, Sendable, Equatable {
    let text: String
    let start: Double
    let end: Double

    /// Covered by a line of Atlas's that ends at `end`: the word's middle is no later than that end, give or take
    /// `slack` (Atlas cuts its chunks at silences of at least 0.25 s, so the next sentence's words are later still).
    func covered(by end: Double, slack: Double = 0.3) -> Bool {
        (start + self.end) / 2 <= end + slack
    }
}

extension HeardWord {
    /// A word as the two recognizers can agree on it: lower case, letters and digits only, small numbers and
    /// ordinals spelled out (Whisper writes `4` where the phone writes `four`).
    static func key(_ text: String) -> String {
        let bare = String(text.lowercased().unicodeScalars.filter { CharacterSet.alphanumerics.contains($0) })
        return spelled[bare] ?? bare
    }

    static func keys(_ text: String) -> [String] {
        text.split(whereSeparator: \.isWhitespace).map { key(String($0)) }.filter { !$0.isEmpty }
    }

    private static let spelled: [String: String] = {
        let numbers = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
                       "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
                       "twenty"]
        let ordinals = ["1st": "first", "2nd": "second", "3rd": "third", "4th": "fourth", "5th": "fifth",
                        "6th": "sixth", "7th": "seventh", "8th": "eighth", "9th": "ninth", "10th": "tenth"]
        var out = ordinals
        for (n, word) in numbers.enumerated() { out[String(n)] = word }
        return out
    }()
}

/// What the phone's words show (display only): final words, then the volatile ones after them, less what Atlas's
/// lines have covered. Atlas's line for the same speech takes their place.
struct WordsOnScreen: Equatable, Sendable {
    private(set) var final: [HeardWord] = []
    private(set) var volatile: [HeardWord] = []
    /// The end of the newest of Atlas's lines, in session seconds.
    private(set) var coveredUntil: Double = -.infinity
    /// That line's last three words, as keys.
    private var tail: [String] = []

    /// At most this many final words are kept.
    static let maxWords = 120
    /// A straddling volatile result is cut at the line's last word only among this many words past its time.
    static let reach = 4
    /// An anchor word is at least this long, so `a` or `to` in the next sentence never passes for it.
    static let anchorLength = 3

    mutating func take(_ result: WordsResult) {
        if result.final {
            final += result.words
            // A final takes the place of the volatile words before it, and the next volatile result goes on from its
            // end, so nothing of the old one is kept (a volatile word's time is an estimate, and runs late).
            volatile = []
        } else {
            volatile = result.words
        }
        prune()
    }

    /// One of Atlas's lines: its words take the place of the phone's for the same speech.
    mutating func cover(_ text: String, until end: Double) {
        guard end >= coveredUntil else { return }
        coveredUntil = end
        tail = Array(HeardWord.keys(text).suffix(3))
        prune()
    }

    mutating func clear() {
        final = []
        volatile = []
    }

    /// The words to show: final ones no line of Atlas's covers, then the volatile ones past what it covers.
    var shown: (settled: String, volatile: String) {
        let settled = final.filter { !$0.covered(by: coveredUntil) }.map(\.text).joined()
        return (settled, volatile.dropFirst(coveredCount(volatile)).map(\.text).joined())
    }

    /// How many of the volatile words Atlas's lines cover: those whose middle (an estimate) is covered, and, when the
    /// result began in covered audio, on through the newest line's last word (or, if that is too short to trust, one
    /// of the two before it, and the words after it) if it is among the next few: the estimate runs late when the
    /// result reaches into silence.
    func coveredCount(_ words: [HeardWord]) -> Int {
        var n = 0
        while n < words.count, words[n].covered(by: coveredUntil) { n += 1 }
        guard let first = words.first, first.start < coveredUntil else { return n }
        // The anchor may sit just before the time's cut (the words after it are the short ones) or just after it.
        let window = max(0, n - Self.reach)..<min(words.count, n + Self.reach)
        for (back, anchor) in tail.reversed().enumerated() where anchor.count >= Self.anchorLength {
            if let i = window.last(where: { HeardWord.key(words[$0].text) == anchor }) {
                return max(n, min(words.count, i + 1 + back))
            }
        }
        return n
    }

    private mutating func prune() {
        final.removeAll { $0.covered(by: coveredUntil) }
        if final.count > Self.maxWords { final.removeFirst(final.count - Self.maxWords) }
    }
}

/// A recognizer's result: the words of one stretch of audio, volatile (they may still change) or final.
struct WordsResult: Codable, Sendable, Equatable {
    let words: [HeardWord]
    let final: Bool
    let start: Double
    let end: Double

    var text: String { words.map(\.text).joined() }
}

/// Where the phone's own words stand, for the technical view (`tech.words`).
enum WordsStatus: Sendable, Equatable {
    /// Checking the model, or loading it.
    case starting
    /// Getting the speech model onto the phone (once per device).
    case preparing(String)
    /// Words show as they are heard; the text says by what.
    case listening(String)
    /// Off the record, or the session is ending: the recognizer is stopped and its words are gone.
    case paused(String)
    /// No words on this phone; Atlas's lines show as before. The text says why.
    case unavailable(String)
    /// Turned off at launch (FAMILIAR_WORDS=off).
    case off
    /// (w13) Turned off in the Menu (Words as you speak: OFF).
    case offInMenu

    /// The accessibility value of `tech.words`.
    var value: String {
        switch self {
        case .starting: "starting"
        case .preparing: "preparing"
        case .listening: "listening"
        case .paused: "paused"
        case .unavailable: "unavailable"
        case .off, .offInMenu: "off"
        }
    }

    var reason: String {
        switch self {
        case .starting: "starting the recognizer"
        case .preparing(let why), .listening(let why), .paused(let why), .unavailable(let why): why
        case .off: "turned off at launch"
        case .offInMenu: "turned off in the Menu"
        }
    }

    init(value: String, reason: String) {
        switch value {
        case "preparing": self = .preparing(reason)
        case "listening": self = .listening(reason)
        case "paused": self = .paused(reason)
        case "unavailable": self = .unavailable(reason)
        case "off": self = .off
        default: self = .starting
        }
    }
}

/// What a recognizer run tells its owner, in order.
enum WordsEvent: Sendable, Equatable {
    case status(WordsStatus)
    case result(WordsResult)

    /// One line of the relay's wire format: `{"status", "reason"}` or `{"result": {...}}`.
    struct Wire: Codable {
        var status: String?
        var reason: String?
        var result: WordsResult?
    }

    var wire: Wire {
        switch self {
        case .status(let status): Wire(status: status.value, reason: status.reason)
        case .result(let result): Wire(result: result)
        }
    }

    init?(_ wire: Wire) {
        if let result = wire.result {
            self = .result(result)
        } else if let status = wire.status {
            self = .status(WordsStatus(value: status, reason: wire.reason ?? ""))
        } else {
            return nil
        }
    }
}

/// One recognizer run, from its first sample to its stop. It is fed the capture pipeline's own chunks (PCM s16le mono
/// 16 kHz) with each chunk's sample index in the session; results come back in session seconds through the `report`
/// it was made with. `stop` ends it at once; nothing is reported after.
protocol WordsSource: AnyObject, Sendable {
    func feed(_ pcm: Data, at sample: UInt64)
    func stop()
}

/// The capture pipeline's format.
let pipelineFormat = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16_000, channels: 1, interleaved: true)!

/// The device's own recognizer: SpeechTranscriber (iOS 26 SpeechAnalyzer), on device, with volatile results and a
/// time range on every word. Audio that arrives before the model is ready is not kept: the words start once it is.
final class SpeechWords: WordsSource, @unchecked Sendable {
    private struct Feed {
        let input: AsyncStream<AnalyzerInput>.Continuation
        let format: AVAudioFormat
        let converter: AVAudioConverter?
    }

    private let lock = NSLock()
    private let report: @Sendable (WordsEvent) -> Void
    private let wanted: Locale
    private var feedState: Feed?
    private var analyzer: SpeechAnalyzer?
    private var work: Task<Void, Never>?
    /// The session sample of the first chunk the analyzer was given: its time zero.
    private var origin: UInt64?
    /// Chunks that came before the model was ready (the newest `waiting` seconds): the analyzer gets them first, so
    /// the start of what was said is not lost while it loads.
    private var early: [(sample: UInt64, pcm: Data)] = []
    private var earlySamples = 0
    /// A result came since the last failure: the next failure counts as the first.
    private var heard = false
    private var stopped = false

    /// Seconds of audio kept while the model is not ready yet.
    static let waiting = 10.0

    init(locale: Locale = .current, report: @escaping @Sendable (WordsEvent) -> Void) {
        self.wanted = locale
        self.report = report
        let work = Task { [weak self] in
            guard let self else { return }
            await self.run()
        }
        lock.withLock { self.work = work }
    }

    private var isStopped: Bool { lock.withLock { stopped } }

    private func say(_ event: WordsEvent) {
        guard !isStopped else { return }
        report(event)
    }

    /// A run that fails (an interruption, the model's own error) starts again after 5 s, then 10 s, at most this
    /// many times in all.
    static let attempts = 3

    private func run() async {
        say(.status(.starting))
        let locale: Locale
        switch await Self.model(for: wanted) {
        case .success(let found): locale = found
        case .failure(let why): return say(.status(.unavailable(why.reason)))
        }
        #if os(iOS)
        var asked = false
        #endif
        var failures = 0
        while !isStopped {
            do {
                try await listen(locale)
                return
            } catch {
                guard !isStopped else { return }
                if lock.withLock({ () -> Bool in
                    defer { heard = false }
                    return heard
                }) { failures = 0 }
                #if os(iOS)
                // The analyzer refused while speech recognition was never asked for: ask, once, then try again.
                // (Never on a Mac: the words relay has no Info.plist, and macOS would end it for asking.)
                if !asked, !(error is Unavailable), SFSpeechRecognizer.authorizationStatus() == .notDetermined {
                    asked = true
                    say(.status(.preparing("asking for speech recognition")))
                    _ = await Self.requestAuthorization()
                    restart()
                    continue
                }
                #endif
                failures += 1
                let again = failures < Self.attempts
                say(.status(.unavailable(Self.why(error) + (again ? "; trying again" : ""))))
                guard again else { return }
                restart()
                try? await Task.sleep(for: .seconds(5 * failures))
            }
        }
    }

    /// A reason the device's recognizer cannot run.
    struct Unavailable: Error {
        let reason: String
    }

    /// The locale the device's speech model hears `wanted` in (else US English), or why there is none.
    static func model(for wanted: Locale) async -> Result<Locale, Unavailable> {
        guard SpeechTranscriber.isAvailable else {
            return .failure(Unavailable(reason: "no speech model on this device (SpeechTranscriber)"))
        }
        if let locale = await SpeechTranscriber.supportedLocale(equivalentTo: wanted) { return .success(locale) }
        if let locale = await SpeechTranscriber.supportedLocale(equivalentTo: Locale(identifier: "en-US")) {
            return .success(locale)
        }
        return .failure(Unavailable(reason: "no on-device speech model for \(wanted.identifier)"))
    }

    /// Gets the speech model onto the device ahead of the first session (once per device; the system keeps it).
    /// Returns why it cannot, or nil once it is there.
    static func prepare(_ wanted: Locale = .current) async -> String? {
        let locale: Locale
        switch await model(for: wanted) {
        case .success(let found): locale = found
        case .failure(let why): return why.reason
        }
        let transcriber = SpeechTranscriber(locale: locale, preset: .timeIndexedProgressiveTranscription)
        guard await AssetInventory.status(forModules: [transcriber]) != .installed else { return nil }
        _ = try? await AssetInventory.reserve(locale: locale)
        do {
            if let request = try await AssetInventory.assetInstallationRequest(supporting: [transcriber]) {
                try await request.downloadAndInstall()
            }
        } catch {
            return "the \(locale.identifier) speech model did not download: \(error.localizedDescription)"
        }
        return nil
    }

    /// Forgets a failed analyzer: the next one's time zero is the next chunk fed to it.
    private func restart() {
        let (feed, analyzer): (Feed?, SpeechAnalyzer?) = lock.withLock {
            defer {
                feedState = nil
                self.analyzer = nil
                origin = nil
                early = []
                earlySamples = 0
            }
            return (feedState, self.analyzer)
        }
        feed?.input.finish()
        if let analyzer { Task { await analyzer.cancelAndFinishNow() } }
    }

    private func listen(_ locale: Locale) async throws {
        let transcriber = SpeechTranscriber(locale: locale, preset: .timeIndexedProgressiveTranscription)
        switch await AssetInventory.status(forModules: [transcriber]) {
        case .unsupported:
            return say(.status(.unavailable("no on-device speech model for \(locale.identifier) on this device")))
        case .installed:
            break
        case .supported, .downloading:
            say(.status(.preparing("getting the \(locale.identifier) speech model onto the phone")))
            _ = try? await AssetInventory.reserve(locale: locale)
            do {
                if let request = try await AssetInventory.assetInstallationRequest(supporting: [transcriber]) {
                    try await request.downloadAndInstall()
                }
            } catch {
                throw Unavailable(reason: "the \(locale.identifier) speech model did not download: "
                                  + error.localizedDescription)
            }
            guard await AssetInventory.status(forModules: [transcriber]) == .installed else {
                return say(.status(.unavailable("the \(locale.identifier) speech model did not install")))
            }
        @unknown default:
            return say(.status(.unavailable("the speech model's state is unknown")))
        }
        guard !isStopped else { return }
        guard let format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [transcriber],
                                                                         considering: pipelineFormat) else {
            return say(.status(.unavailable("the speech model takes no audio format")))
        }
        let analyzer = SpeechAnalyzer(modules: [transcriber])
        try await analyzer.prepareToAnalyze(in: format)
        // At most about a minute of audio waits for the model; anything older is dropped, and the times stay right.
        let (stream, input) = AsyncStream<AnalyzerInput>.makeStream(bufferingPolicy: .bufferingNewest(250))
        try await analyzer.start(inputSequence: stream)
        var converter: AVAudioConverter?
        if format != pipelineFormat {
            guard let made = AVAudioConverter(from: pipelineFormat, to: format) else {
                input.finish()
                await analyzer.cancelAndFinishNow()
                return say(.status(.unavailable("the speech model takes \(format), which the pipeline cannot give")))
            }
            converter = made
        }
        let ready: Bool = lock.withLock {
            guard !stopped else { return false }
            let feed = Feed(input: input, format: format, converter: converter)
            feedState = feed
            self.analyzer = analyzer
            for chunk in early { give(chunk.pcm, at: chunk.sample, to: feed) }
            early = []
            earlySamples = 0
            return true
        }
        guard ready else {
            input.finish()
            await analyzer.cancelAndFinishNow()
            return
        }
        say(.status(.listening("on device · \(locale.identifier)")))
        for try await result in transcriber.results {
            guard !isStopped else { return }
            let zero: Double = lock.withLock {
                heard = true
                return Double(origin ?? 0) / pipelineFormat.sampleRate
            }
            say(.result(Self.result(result, from: zero)))
        }
        if !isStopped { throw Unavailable(reason: "the recognizer ended by itself") }
    }

    func feed(_ pcm: Data, at sample: UInt64) {
        lock.lock()
        defer { lock.unlock() }
        guard !stopped, !pcm.isEmpty else { return }
        guard let feed = feedState else {
            early.append((sample, pcm))
            earlySamples += pcm.count / 2
            while earlySamples > Int(Self.waiting * pipelineFormat.sampleRate), !early.isEmpty {
                earlySamples -= early.removeFirst().pcm.count / 2
            }
            return
        }
        give(pcm, at: sample, to: feed)
    }

    /// One chunk to the analyzer, timed from its time zero. Called with `lock` held.
    private func give(_ pcm: Data, at sample: UInt64, to feed: Feed) {
        if origin == nil { origin = sample }
        guard let buffer = Self.buffer(pcm, feed) else { return }
        let offset = Double(sample - min(sample, origin ?? sample)) / pipelineFormat.sampleRate
        feed.input.yield(AnalyzerInput(buffer: buffer,
                                       bufferStartTime: CMTime(seconds: offset, preferredTimescale: 16_000)))
    }

    func stop() {
        let (feed, analyzer, work): (Feed?, SpeechAnalyzer?, Task<Void, Never>?) = lock.withLock {
            guard !stopped else { return (nil, nil, nil) }
            stopped = true
            defer {
                feedState = nil
                self.analyzer = nil
                early = []
            }
            return (feedState, self.analyzer, self.work)
        }
        feed?.input.finish()
        work?.cancel()
        if let analyzer { Task { await analyzer.cancelAndFinishNow() } }
    }

    // MARK: helpers

    /// A pipeline chunk as a buffer in the analyzer's format.
    private static func buffer(_ pcm: Data, _ feed: Feed) -> AVAudioPCMBuffer? {
        let frames = AVAudioFrameCount(pcm.count / 2)
        guard frames > 0, let raw = AVAudioPCMBuffer(pcmFormat: pipelineFormat, frameCapacity: frames),
              let dst = raw.int16ChannelData else { return nil }
        raw.frameLength = frames
        pcm.withUnsafeBytes { src in
            guard let base = src.baseAddress else { return }
            dst[0].update(from: base.assumingMemoryBound(to: Int16.self), count: Int(frames))
        }
        guard let converter = feed.converter else { return raw }
        let capacity = AVAudioFrameCount(Double(frames) * feed.format.sampleRate / pipelineFormat.sampleRate) + 64
        guard let out = AVAudioPCMBuffer(pcmFormat: feed.format, frameCapacity: capacity) else { return nil }
        let once = FirstOnly()
        var error: NSError?
        converter.convert(to: out, error: &error) { _, status in
            guard once.first() else {
                status.pointee = .noDataNow
                return nil
            }
            status.pointee = .haveData
            return raw
        }
        return error == nil && out.frameLength > 0 ? out : nil
    }

    /// A transcriber result in session seconds: each run of its text with a time range is a word; a run without one
    /// (punctuation) joins the word before it.
    static func result(_ result: SpeechTranscriber.Result, from zero: Double) -> WordsResult {
        var words: [HeardWord] = []
        let whole = (result.range.start.seconds + zero, CMTimeRangeGetEnd(result.range).seconds + zero)
        for run in result.text.runs {
            let text = String(result.text[run.range].characters)
            if let range = run.audioTimeRange, range.start.isNumeric, range.duration.isNumeric {
                words += split(text, start: range.start.seconds + zero, end: CMTimeRangeGetEnd(range).seconds + zero)
            } else if let last = words.popLast() {
                words.append(HeardWord(text: last.text + text, start: last.start, end: last.end))
            } else {
                words.append(HeardWord(text: text, start: whole.0, end: whole.1))
            }
        }
        return WordsResult(words: words, final: result.isFinal, start: whole.0, end: whole.1)
    }

    /// A run of several words (a volatile result is one run) as one word each, its time shared out by length, so a
    /// line of Atlas's covers the words it holds and no others.
    static func split(_ text: String, start: Double, end: Double) -> [HeardWord] {
        var pieces: [String] = []
        for ch in text {
            // A space starts the next word, unless the word so far is only spaces.
            let next = ch == " " && !(pieces.last?.allSatisfy { $0 == " " } ?? false)
            if pieces.isEmpty || next {
                pieces.append(String(ch))
            } else {
                pieces[pieces.count - 1].append(ch)
            }
        }
        guard pieces.count > 1 else { return [HeardWord(text: text, start: start, end: end)] }
        let total = Double(pieces.reduce(0) { $0 + $1.count })
        var out: [HeardWord] = []
        var at = start
        for piece in pieces {
            let next = at + (end - start) * Double(piece.count) / total
            out.append(HeardWord(text: piece, start: at, end: next))
            at = next
        }
        return out
    }

    private static func requestAuthorization() async -> SFSpeechRecognizerAuthorizationStatus {
        await withCheckedContinuation { done in
            SFSpeechRecognizer.requestAuthorization { done.resume(returning: $0) }
        }
    }

    private static func why(_ error: Error) -> String {
        if let unavailable = error as? Unavailable { return unavailable.reason }
        let auth = SFSpeechRecognizer.authorizationStatus()
        let refused = auth == .denied || auth == .restricted ? " (speech recognition is not allowed in Settings)" : ""
        return "the recognizer stopped: \(error.localizedDescription)\(refused)"
    }
}

/// The check seam (FAMILIAR_WORDS=relay:<host>:<port>, read by Debug builds only): the same feed and results, with
/// the recognizer on another machine. The simulator has no speech model, so the words check runs `ios/words-relay` on
/// Atlas, the same SpeechWords on Apple silicon. Out, per chunk: the 8-byte big-endian sample index, the 4-byte
/// big-endian byte count, the PCM. In: one JSON `WordsEvent.Wire` per line.
final class RelayWords: WordsSource, @unchecked Sendable {
    private let lock = NSLock()
    private let connection: NWConnection
    private let report: @Sendable (WordsEvent) -> Void
    private let name: String
    private var pending = Data()
    private var stopped = false
    private static let queue = DispatchQueue(label: "com.gregorovich.familiar.words-relay")

    init?(_ address: String, report: @escaping @Sendable (WordsEvent) -> Void) {
        guard let colon = address.lastIndex(of: ":"), let port = NWEndpoint.Port(String(address[address.index(after: colon)...])) else {
            return nil
        }
        let host = String(address[..<colon])
        name = address
        self.report = report
        connection = NWConnection(host: NWEndpoint.Host(host), port: port, using: .tcp)
        connection.stateUpdateHandler = { [weak self] state in
            guard let self else { return }
            switch state {
            case .failed(let error), .waiting(let error):
                self.say(.status(.unavailable("the words relay at \(self.name) is unreachable: \(error)")))
                self.connection.cancel()
            default:
                break
            }
        }
        say(.status(.starting))
        connection.start(queue: Self.queue)
        receive()
    }

    private func say(_ event: WordsEvent) {
        guard !lock.withLock({ stopped }) else { return }
        report(event)
    }

    private func receive() {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 1 << 16) { [weak self] data, _, done, error in
            guard let self else { return }
            if let data { self.take(data) }
            if done || error != nil {
                self.say(.status(.unavailable("the words relay at \(self.name) closed")))
                return
            }
            self.receive()
        }
    }

    private func take(_ data: Data) {
        pending.append(data)
        while let newline = pending.firstIndex(of: 0x0A) {
            let line = pending[pending.startIndex..<newline]
            pending = Data(pending[pending.index(after: newline)...])
            guard let wire = try? JSONDecoder().decode(WordsEvent.Wire.self, from: line),
                  let event = WordsEvent(wire) else { continue }
            if case .status(.listening(let how)) = event {
                say(.status(.listening("by the relay at \(name), \(how)")))
            } else {
                say(event)
            }
        }
    }

    func feed(_ pcm: Data, at sample: UInt64) {
        guard !lock.withLock({ stopped }), !pcm.isEmpty else { return }
        var frame = Data(capacity: 12 + pcm.count)
        withUnsafeBytes(of: sample.bigEndian) { frame.append(contentsOf: $0) }
        withUnsafeBytes(of: UInt32(pcm.count).bigEndian) { frame.append(contentsOf: $0) }
        frame.append(pcm)
        connection.send(content: frame, completion: .idempotent)
    }

    func stop() {
        guard lock.withLock({ () -> Bool in
            defer { stopped = true }
            return !stopped
        }) else { return }
        connection.cancel()
    }
}

/// True the first time only: a converter's input block runs synchronously on the caller's thread.
final class FirstOnly: @unchecked Sendable {
    private var used = false

    func first() -> Bool {
        defer { used = true }
        return !used
    }
}
