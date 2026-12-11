@preconcurrency import AVFoundation
import Foundation

/// Voices a `speak` with the system synthesizer, then reports when it started and ended. FAMILIAR_SPEECH=silent
/// renders the same utterance to buffers instead of the speaker and keeps its timing: it ends when the rendered
/// audio would have finished playing, and each utterance is logged to `Library/Application Support/Familiar/
/// speech.jsonl` (`id`, `text`, `sample_rate`, `samples`, `started_at`, `ended_at`).
@MainActor
final class Voice: NSObject {
    struct Spoken: Sendable {
        let id: String
        let startedAt: Date
        let endedAt: Date
    }

    private struct Item {
        let id: String
        let text: String
        let agent: Agent
        let started: () -> Void
        let finished: (Spoken) -> Void
        let cut: () -> Void
    }

    private let silent: Bool
    private let logURL: URL
    private let synthesizer = AVSpeechSynthesizer()
    private var queue: [Item] = []
    private var current: (item: Item, utterance: AVSpeechUtterance, startedAt: Date)?

    /// Silent-log lines that could not be written, newest last (each also reported on stderr).
    private(set) var logFailures: [String] = []

    init(silent: Bool, logURL: URL = LocalSession.root.appendingPathComponent("speech.jsonl")) {
        self.silent = silent
        self.logURL = logURL
        super.init()
        synthesizer.delegate = self
    }

    /// Voices `text` after anything already queued. `started` runs when it begins (not while it waits), `finished`
    /// gets the times once it has been said in full, and `cut` runs if the system cuts it off or pauses it first
    /// (never after `stop`).
    func say(_ id: String, _ text: String, agent: Agent = .gregorovich, started: @escaping () -> Void = {},
             finished: @escaping (Spoken) -> Void, cut: @escaping () -> Void = {}) {
        queue.append(Item(id: id, text: text, agent: agent, started: started, finished: finished, cut: cut))
        next()
    }

    /// Silences the voice at once: what is being said is cut off and what waits is dropped. Neither is reported
    /// or logged, since neither was said in full.
    func stop() {
        queue.removeAll()
        guard current != nil else { return }
        current = nil
        if !silent { synthesizer.stopSpeaking(at: .immediate) }
    }

    /// Silences one line at once (Atin's tap on it): cut off if it is being said, dropped if it waits; what waits
    /// behind it is said next. Like `stop()`, it is neither reported nor logged.
    func stop(_ id: String) {
        queue.removeAll { $0.id == id }
        guard let current, current.item.id == id else { return }
        self.current = nil
        if !silent { synthesizer.stopSpeaking(at: .immediate) }
        next()
    }

    /// The installed voices, as the chooser sees them.
    static var installedVoices: [VoiceOption] {
        AVSpeechSynthesisVoice.speechVoices().map { VoiceOption(identifier: $0.identifier, language: $0.language) }
    }

    /// The utterance `agent` says `text` with: its voice, pitch and rate from `VoiceChooser` over `voices`, so the
    /// two agents differ even when only one English voice is installed.
    static func utterance(_ text: String, agent: Agent, voices: [VoiceOption] = installedVoices) -> AVSpeechUtterance {
        let utterance = AVSpeechUtterance(string: text)
        let choice = VoiceChooser.choose(agent, from: voices)
        utterance.voice = choice.identifier.flatMap { AVSpeechSynthesisVoice(identifier: $0) }
            ?? AVSpeechSynthesisVoice(language: "en-US")
        utterance.pitchMultiplier = choice.pitch
        utterance.rate = choice.rate
        return utterance
    }

    private func next() {
        guard current == nil, !queue.isEmpty else { return }
        let item = queue.removeFirst()
        let utterance = Self.utterance(item.text, agent: item.agent)
        current = (item, utterance, Date())
        item.started()
        if silent {
            render(utterance)
        } else {
            synthesizer.speak(utterance)
        }
    }

    /// Renders to buffers and waits out the rendered duration, so a silent voice takes as long as a spoken one.
    private func render(_ utterance: AVSpeechUtterance) {
        let tally = RenderTally()
        synthesizer.write(utterance) { [weak self] buffer in
            guard let pcm = buffer as? AVAudioPCMBuffer else { return }
            if pcm.frameLength > 0 {
                tally.add(Int(pcm.frameLength), rate: pcm.format.sampleRate)
                return
            }
            // A zero-length buffer marks the end of the utterance (it may come more than once).
            guard tally.end() else { return }
            let (samples, rate) = tally.total
            Task { @MainActor in self?.finishSilent(utterance, samples: samples, rate: rate) }
        }
    }

    /// Waits until the rendered audio would have finished playing, logs the utterance, then reports it.
    private func finishSilent(_ utterance: AVSpeechUtterance, samples: Int, rate: Double) {
        guard let current, current.utterance === utterance else { return }
        let seconds = rate > 0 ? Double(samples) / rate : 0
        let end = current.startedAt.addingTimeInterval(seconds)
        Task { @MainActor in
            let wait = end.timeIntervalSinceNow
            if wait > 0 { try? await Task.sleep(for: .seconds(wait)) }
            guard self.current?.utterance === utterance else { return }   // stopped meanwhile
            self.log(["id": current.item.id, "text": current.item.text,
                      "voice": utterance.voice?.identifier ?? AVSpeechSynthesisVoice(language: "en-US")?.identifier ?? "default",
                      "sample_rate": Int(rate), "samples": samples,
                      "started_at": Clock.stamp(current.startedAt), "ended_at": Clock.stamp(end)])
            self.finish(utterance, endedAt: end)
        }
    }

    private func finish(_ utterance: AVSpeechUtterance, endedAt: Date = Date()) {
        guard let current, current.utterance === utterance else { return }
        self.current = nil
        current.item.finished(Spoken(id: current.item.id, startedAt: current.startedAt, endedAt: endedAt))
        next()
    }

    /// Appends one utterance to the silent log. A line that cannot be written is kept in `logFailures` and reported
    /// on stderr, never dropped silently; the utterance is still reported as said.
    private func log(_ row: [String: Any]) {
        do {
            try SpeechLog.append(row, to: logURL)
        } catch {
            let report = "speech log write failed (\(logURL.path)): \(error)"
            logFailures.append(report)
            FileHandle.standardError.write(Data("familiar: \(report)\n".utf8))
        }
    }
}

/// The silent speech log: one JSON object per line, appended.
enum SpeechLog {
    struct Unencodable: Error {}

    /// Appends `row` as one line to `url`, creating the file and its folder. Throws when the row is not JSON or
    /// the file cannot be created, opened or written; a failure never leaves a half line behind unreported.
    static func append(_ row: [String: Any], to url: URL) throws {
        guard JSONSerialization.isValidJSONObject(row) else { throw Unencodable() }
        var line = try JSONSerialization.data(withJSONObject: row, options: [.sortedKeys])
        line.append(0x0A)
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        if FileManager.default.fileExists(atPath: url.path) {
            let handle = try FileHandle(forWritingTo: url)
            defer { try? handle.close() }
            try handle.seekToEnd()
            try handle.write(contentsOf: line)
        } else {
            try line.write(to: url)
        }
    }
}

/// An installed voice, as the chooser sees it.
struct VoiceOption: Equatable, Sendable {
    let identifier: String
    let language: String
}

/// The voice, pitch and rate one agent speaks with. `identifier` nil means the default en-US voice.
struct VoiceChoice: Equatable, Sendable {
    let identifier: String?
    let pitch: Float
    let rate: Float
}

/// Each agent's own voice: a preferred installed voice, else the first English voice by identifier that the other
/// agent does not take. The same device always gives the same two choices. With two English voices the agents use
/// different voices; with one (or none) they share it and Phosphor speaks higher and a little faster, so they
/// still differ.
enum VoiceChooser {
    static let defaultRate: Float = 0.5                    // AVSpeechUtteranceDefaultSpeechRate
    static let sharedVoicePitch: Float = 1.3
    static let sharedVoiceRate: Float = 0.54

    static func choose(_ agent: Agent, from voices: [VoiceOption]) -> VoiceChoice {
        let english = voices.filter { $0.language.hasPrefix("en") }.sorted { $0.identifier < $1.identifier }
        func installed(_ id: String) -> VoiceOption? { english.first { $0.identifier == id } }
        let first = installed("com.apple.voice.compact.en-US.Samantha") ?? english.first
        switch agent {
        case .gregorovich:
            return VoiceChoice(identifier: first?.identifier, pitch: 1.0, rate: defaultRate)
        case .phosphor:
            let other = installed("com.apple.voice.compact.en-GB.Daniel").flatMap { $0 == first ? nil : $0 }
                ?? english.first { $0.identifier != first?.identifier }
            if let other {
                return VoiceChoice(identifier: other.identifier, pitch: 1.0, rate: defaultRate)
            }
            return VoiceChoice(identifier: first?.identifier, pitch: sharedVoicePitch, rate: sharedVoiceRate)
        }
    }
}

extension Voice: AVSpeechSynthesizerDelegate {
    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didStart utterance: AVSpeechUtterance) {
        let key = UtteranceKey(utterance)
        Task { @MainActor in
            guard !self.silent else { return }  // a silent render keeps its own timing
            if let current = self.current, current.utterance === key.utterance {
                self.current = (current.item, current.utterance, Date())
            }
        }
    }

    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        let key = UtteranceKey(utterance)
        Task { @MainActor in
            guard !self.silent else { return }  // a silent render keeps its own timing
            self.finish(key.utterance)
        }
    }

    /// Cut off by something other than `stop()` (an interruption): not said in full, so not reported; move on.
    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
        let key = UtteranceKey(utterance)
        Task { @MainActor in self.interrupted(key.utterance, stop: false) }
    }

    /// Paused by the system (a call): treated as cut off, so a line never hangs half-said.
    nonisolated func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didPause utterance: AVSpeechUtterance) {
        let key = UtteranceKey(utterance)
        Task { @MainActor in self.interrupted(key.utterance, stop: true) }
    }

    private func interrupted(_ utterance: AVSpeechUtterance, stop: Bool) {
        guard !silent, let current, current.utterance === utterance else { return }
        self.current = nil
        if stop { synthesizer.stopSpeaking(at: .immediate) }
        current.item.cut()
        next()
    }
}

/// Carries the synthesizer's utterance to the main actor, where it is only compared by identity.
private struct UtteranceKey: @unchecked Sendable {
    let utterance: AVSpeechUtterance
    init(_ utterance: AVSpeechUtterance) { self.utterance = utterance }
}

/// Samples rendered so far and their rate, added from the synthesizer's thread.
private final class RenderTally: @unchecked Sendable {
    private let lock = NSLock()
    private var samples = 0
    private var rate = 0.0
    private var ended = false

    /// True the first time the end is marked.
    func end() -> Bool {
        lock.lock()
        defer { ended = true; lock.unlock() }
        return !ended
    }

    func add(_ frames: Int, rate: Double) {
        lock.lock()
        samples += frames
        self.rate = rate
        lock.unlock()
    }

    var total: (samples: Int, rate: Double) {
        lock.lock()
        defer { lock.unlock() }
        return (samples, rate)
    }
}
