@preconcurrency import AVFoundation
import Foundation
import os

/// The phone's audio input through one AVAudioEngine. A microphone is tapped at the engine's input node; a file
/// (FAMILIAR_INPUT_FILE) plays in real time through a player node and is tapped there. Either way the same converter
/// turns it into PCM s16le mono 16 kHz and hands it to `sink`; only the source differs.
///
/// A file's URL may carry a media fragment `#t=<seconds>`: playback begins that far into the file (its real-time
/// position after a relaunch), and a position past the end plays nothing.
final class AudioCapture: @unchecked Sendable {
    static let sampleRate = 16_000.0

    let source: InputSource
    private let engine = AVAudioEngine()
    private let sink: @Sendable (Data) -> Void
    private var player: AVAudioPlayerNode?
    private var tap: TapState?
    /// Set by `close()` (under `closing`): an open still waiting never starts the audio system.
    private let closing = NSLock()
    private var closed = false
    /// The input is running (on `lifecycle` only): a close has something to stop.
    private var running = false
    /// *(Mic Astra 1)* The recorder this input belongs to (its `SessionEngine`): an audio session this input leaves
    /// active for another of its inputs is that recorder's, and only that recorder lets it go.
    private let holder: Holder

    /// *(Astra on 12168ac1)* A recorder's token, unique for the life of the process. An ObjectIdentifier is unique
    /// only while its object lives: an engine freed after End can leave its address to the next Start, and a late
    /// close of the old engine's input would then let go of what the new one kept.
    typealias Holder = Int
    static func newHolder() -> Holder { holders.withLock { $0 += 1; return $0 } }
    private static let holders = OSAllocatedUnfairLock(initialState: 0)

    init(source: InputSource, holder: Holder, sink: @escaping @Sendable (Data) -> Void) {
        self.source = source
        self.holder = holder
        self.sink = sink
    }

    /// The live input's name, as `input.live` reports it: `file:<basename>` for a file, else the route's input.
    var inputName: String {
        switch source {
        case .file(let url):
            return "file:" + url.lastPathComponent
        case .microphone:
            return Self.microphoneName()
        }
    }

    static func microphoneName() -> String {
        guard let port = AVAudioSession.sharedInstance().currentRoute.inputs.first else { return "builtin" }
        switch port.portType {
        case .builtInMic: return "builtin"
        case .usbAudio: return "usb:" + port.portName
        case .bluetoothHFP, .bluetoothLE: return "bluetooth:" + port.portName
        case .headsetMic: return "headset"
        default: return port.portName
        }
    }

    /// *(w10)* Every open and close in the process runs here, one at a time and in order, and nothing waits for it: a
    /// close can block while the audio system lets go (over 3 s on a loaded simulator, A3 at 2d14def), an open on the
    /// audio session's activation, and an open must never run before an earlier close has finished, whose deactivation
    /// would end the new input's audio. (Internal: a probe holds it to stand in for a slow audio system.)
    static let lifecycle = DispatchQueue(label: "com.gregorovich.familiar.audio")

    /// *(w12)* How many inputs this process has started (a probe reads it: a launch opens none by itself).
    static var opens: Int { openCount.withLock { $0 } }
    private static let openCount = OSAllocatedUnfairLock(initialState: 0)

    /// What an open gives back: when the input's first frame was due to play, and its name as `input.live` shows it
    /// (read here, off the session's queue, since the route is the audio system's to answer).
    struct Opened: Sendable {
        let began: Date
        let name: String
    }

    /// Opens the input after any earlier open or close, then calls `done` there: with `Opened`, or why it did not open
    /// (an input that failed to open is torn down again first; one closed before its turn never starts at all).
    func open(then done: @escaping @Sendable (Result<Opened, Error>) -> Void) {
        Self.lifecycle.async {
            guard !self.closing.withLock({ self.closed }) else { return done(.failure(CaptureError.closed)) }
            let began = Date()
            do {
                Self.openCount.withLock { $0 += 1 }
                try self.begin()
                self.running = true
                Self.keptBy = nil   // the running input holds it now
                done(.success(Opened(began: began, name: self.inputName)))
            } catch {
                // (Mic Open Crash) A refused tap is the audio system moving under the open (a route change): the
                // session stays active for the retry, as for a reopen, since one deactivated in the background may not
                // be activated again for recording there. Its recorder lets it go if no input follows (`close`,
                // `releaseSession`).
                self.teardown(deactivate: !Self.refused(error))
                done(.failure(error))
            }
        }
    }

    /// The input's name now (a route change), read after any earlier open or close.
    func name(then done: @escaping @Sendable (String) -> Void) {
        Self.lifecycle.async { done(self.inputName) }
    }

    /// Closes the input after any earlier open or close, without waiting: nothing kept or sent waits for the audio
    /// system, and an open still waiting never starts. A later open waits for it. *(w16)* `keepSession`: the audio
    /// session stays active for the input opened right after (a reopen), since one deactivated while the app is in the
    /// background may not be activated again for recording there.
    func close(keepSession: Bool = false) {
        closing.withLock { closed = true }
        Self.lifecycle.async {
            guard self.running else {
                // *(Mic Astra 2)* An input that never ran (a reopen's replacement End cancelled before its open) lets
                // go of what its recorder kept for it: the session the input it replaced left active.
                if !keepSession { Self.release(for: self.holder) }
                return
            }
            self.running = false
            self.teardown(deactivate: !keepSession)
        }
    }

    /// *(Mic Open Crash, Astra 1)* After any earlier open or close: the audio session `holder` kept active for an input
    /// of its own (a reopen's close, a refused open's retry) is let go, when no input followed (its End, or its
    /// finish, with nothing open). A session another recorder kept is left alone.
    static func releaseSession(for holder: Holder) {
        lifecycle.async { release(for: holder) }
    }

    /// The recorder whose input left the audio session active for another input of its own, none having opened since
    /// (on `lifecycle` only).
    nonisolated(unsafe) private static var keptBy: Holder?
    /// The audio session as the inputs left it: activated by an open, not yet deactivated (on `lifecycle` only).
    nonisolated(unsafe) private static var sessionActive = false

    private static func release(for holder: Holder) {
        guard keptBy == holder else { return }
        deactivate()
    }

    private static func deactivate() {
        try? AVAudioSession.sharedInstance().setActive(false, options: [.notifyOthersOnDeactivation])
        keptBy = nil
        sessionActive = false
    }

    /// Internal, for probes: whether the audio session is active as the inputs left it, after any earlier open or close.
    static var sessionActiveForProbe: Bool { lifecycle.sync { sessionActive } }

    /// Internal, for probes: after any earlier open or close, and before any asked later, `note` is told whether the
    /// audio session is active as the inputs left it.
    static func noteSessionForProbe(_ note: @escaping @Sendable (Bool) -> Void) {
        lifecycle.async { note(sessionActive) }
    }

    /// Internal, for probes: the refusals `refuseTapsForProbe` asked for that no open has met yet.
    static var tapRefusalsLeftForProbe: Int { tapRefusals.withLock { $0 } }

    /// *(w16)* Internal, for probes: the engine stops as the system stops it in an interruption, with no close and no
    /// word to anyone, so the input simply delivers nothing more.
    func haltForProbe() {
        Self.lifecycle.async {
            guard self.running else { return }
            self.player?.stop()
            self.engine.stop()
        }
    }

    /// *(Mic Open Crash)* Internal, for probes: the next `count` opens have their tap refused by AVFAudio itself (a tap
    /// already on the bus makes it raise from the same call), as the phone's input refused one on Dec 6 when its format
    /// moved under the open; no simulator can move its hardware's format.
    static func refuseTapsForProbe(_ count: Int) { tapRefusals.withLock { $0 = max(0, count) } }
    private static let tapRefusals = OSAllocatedUnfairLock(initialState: 0)

    private func begin() throws {
        let session = AVAudioSession.sharedInstance()
        switch source {
        case .microphone:
            try session.setCategory(.playAndRecord, mode: .default,
                                    options: [.allowBluetoothHFP, .defaultToSpeaker, .mixWithOthers])
        case .file:
            try session.setCategory(.playback, mode: .default, options: [.mixWithOthers])
        }
        // (T4, the code audit of Dec 3) A system alert such as a ringing call does not interrupt the input; only one he
        // accepts (a call he answers) does. Best effort: an input that cannot ask this still opens.
        try? session.setPrefersNoInterruptionsFromSystemAlerts(true)
        // (w18) A new card's buzz (`CardBuzz`), and an ask's haptic: iOS mutes haptics and system sounds, the vibrate
        // included, while an app records, unless the session allows them. Set once the category is set, and again once
        // the input runs (an allowance set before the session was configured has been seen ignored). Best effort: an
        // input that cannot ask this still opens.
        Self.allowBuzz(session)
        try session.setActive(true)
        Self.sessionActive = true

        switch source {
        case .microphone:
            let node = engine.inputNode
            let format = node.outputFormat(forBus: 0)
            guard format.channelCount > 0, format.sampleRate > 0 else { throw CaptureError.noInput }
            let state = try TapState(format: format, player: nil, total: nil, sink: sink)
            tap = state
            try Self.installTap(on: node, format: format) { buffer, when in
                state.take(buffer, at: when)
            }
            try engine.start()
            Self.allowBuzz(session)
        case .file(let url):
            let (path, offset) = Self.position(url)
            let file = try AVAudioFile(forReading: path)
            let format = file.processingFormat
            let player = AVAudioPlayerNode()
            engine.attach(player)
            engine.connect(player, to: engine.mainMixerNode, format: format)
            // The file stands in for the room: it is heard by the pipeline, never by the speaker.
            engine.mainMixerNode.outputVolume = 0
            let remaining = Self.scheduleFile(length: file.length, sampleRate: format.sampleRate, offset: offset,
                                              on: FilePlayer(node: player, file: file))
            let state = try TapState(format: format, player: player, total: remaining, sink: sink)
            tap = state
            self.player = player   // before the tap: a refused one is taken away again (`teardown`)
            try Self.installTap(on: player, format: format) { buffer, when in
                state.take(buffer, at: when)
            }
            try engine.start()
            player.play()
            Self.allowBuzz(session)
        }
    }

    /// *(Mic Open Crash)* Taps bus 0 of `node`. On Sun Dec 6 (0.9 (10), the phone locked, iOS 27.2.1) the
    /// input refused the tap of an open: AVFAudio raised an Objective-C exception ("Failed to create tap due to format
    /// mismatch": the input's format had moved between its read and the tap), which Swift cannot catch, and the app
    /// aborted. Through `FamiliarInstallTap` the refusal is `CaptureError.tapRefused`, a failed open the session tries
    /// again with a fresh engine (`SessionEngine.opened`), whose format is read anew.
    private static func installTap(on node: AVAudioNode, format: AVAudioFormat,
                                   block: @escaping AVAudioNodeTapBlock) throws {
        let refuse = tapRefusals.withLock { count -> Bool in
            guard count > 0 else { return false }
            count -= 1
            return true
        }
        if refuse { _ = FamiliarInstallTap(node, 0, 4096, format, { _, _ in }, nil) }
        var error: NSError?
        guard FamiliarInstallTap(node, 0, 4096, format, block, &error) else {
            throw CaptureError.tapRefused(error.map { "\($0.domain): \($0.localizedDescription)" } ?? "no reason given")
        }
    }

    static func refused(_ error: Error) -> Bool {
        if case CaptureError.tapRefused = error { return true }
        return false
    }

    /// *(w18)* Haptics and system sounds play while this session records (`CardBuzz`).
    private static func allowBuzz(_ session: AVAudioSession) {
        try? session.setAllowHapticsAndSystemSoundsDuringRecording(true)
    }

    /// Schedules the rest of a file of `length` frames, from `offset` seconds in, on `player`: back to back, in order,
    /// every remaining frame once. Returns how many frames that is (0 when the offset is past the end).
    @discardableResult
    static func scheduleFile(length: AVAudioFramePosition, sampleRate: Double, offset: TimeInterval,
                             on player: SegmentScheduling) -> AVAudioFramePosition {
        let first = min(length, AVAudioFramePosition((offset * sampleRate).rounded(.up)))
        let remaining = length - first
        for segment in segments(from: first, count: remaining) {
            player.schedule(startingFrame: segment.start, frameCount: segment.count)
        }
        return remaining
    }

    /// `count` frames from `start`, as contiguous segments of at most `limit` frames each: a file's remaining length
    /// is a 64-bit position, a scheduled segment's length a 32-bit count, so a long file is never narrowed to one.
    static func segments(from start: AVAudioFramePosition, count: AVAudioFramePosition,
                         limit: AVAudioFrameCount = .max) -> [(start: AVAudioFramePosition, count: AVAudioFrameCount)] {
        guard count > 0, limit > 0 else { return [] }
        var out: [(start: AVAudioFramePosition, count: AVAudioFrameCount)] = []
        var next = start
        let end = start + count
        while next < end {
            let n = min(end - next, AVAudioFramePosition(limit))
            out.append((start: next, count: AVAudioFrameCount(n)))
            next += n
        }
        return out
    }

    /// A file URL without its `#t=` fragment, and the fragment's seconds (0 when absent).
    static func position(_ url: URL) -> (URL, TimeInterval) {
        guard var parts = URLComponents(url: url, resolvingAgainstBaseURL: false), let fragment = parts.fragment,
              fragment.hasPrefix("t=") else { return (url, 0) }
        parts.fragment = nil
        let seconds = Double(fragment.dropFirst(2)) ?? 0
        return (parts.url ?? url, seconds.isFinite ? max(0, seconds) : 0)
    }

    private func teardown(deactivate: Bool = true) {
        player?.stop()
        switch source {
        case .microphone: engine.inputNode.removeTap(onBus: 0)
        case .file: player?.removeTap(onBus: 0)
        }
        engine.stop()
        if deactivate {
            Self.deactivate()
        } else if Self.sessionActive {
            Self.keptBy = holder   // active for another input of this recorder: it lets go if none follows
        }
    }

    enum CaptureError: Error, LocalizedError {
        case closed
        case noInput
        case noConverter
        /// *(Mic Open Crash)* AVFAudio refused the tap: its exception's name and reason.
        case tapRefused(String)

        var errorDescription: String? {
            guard case .tapRefused(let why) = self else { return nil }
            return "the audio system refused the input's tap (\(why))"
        }
    }
}

/// Where a file's segments are scheduled: the player node in the app.
protocol SegmentScheduling {
    func schedule(startingFrame: AVAudioFramePosition, frameCount: AVAudioFrameCount)
}

/// A file played through a player node.
private struct FilePlayer: SegmentScheduling {
    let node: AVAudioPlayerNode
    let file: AVAudioFile

    func schedule(startingFrame: AVAudioFramePosition, frameCount: AVAudioFrameCount) {
        node.scheduleSegment(file, startingFrame: startingFrame, frameCount: frameCount, at: nil)
    }
}

/// What the audio thread needs: the converter and, for a file, which frames of a buffer are the file's.
private final class TapState: @unchecked Sendable {
    private let input: AVAudioFormat
    private let output: AVAudioFormat
    private let converter: AVAudioConverter
    private let player: AVAudioPlayerNode?
    private let total: AVAudioFramePosition?
    private let sink: @Sendable (Data) -> Void

    init(format: AVAudioFormat, player: AVAudioPlayerNode?, total: AVAudioFramePosition?,
         sink: @escaping @Sendable (Data) -> Void) throws {
        input = format
        output = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: AudioCapture.sampleRate, channels: 1,
                               interleaved: true)!
        guard let converter = AVAudioConverter(from: format, to: output) else { throw AudioCapture.CaptureError.noConverter }
        self.converter = converter
        self.player = player
        self.total = total
        self.sink = sink
    }

    func take(_ buffer: AVAudioPCMBuffer, at when: AVAudioTime) {
        var chunk = buffer
        if let player, let total {
            // Only frames of the file itself: none before play starts, none after it ends (it plays once).
            guard let time = player.playerTime(forNodeTime: when) else { return }
            let start = time.sampleTime
            let lo = max(0, start)
            let hi = min(total, start + AVAudioFramePosition(buffer.frameLength))
            guard hi > lo else { return }
            if lo != start || hi != start + AVAudioFramePosition(buffer.frameLength) {
                guard let slice = Self.slice(buffer, from: Int(lo - start), count: Int(hi - lo)) else { return }
                chunk = slice
            }
        }
        let data = convert(chunk)
        if !data.isEmpty { sink(data) }
    }

    private func convert(_ buffer: AVAudioPCMBuffer) -> Data {
        let ratio = output.sampleRate / input.sampleRate
        let capacity = AVAudioFrameCount(Double(buffer.frameLength) * ratio) + 64
        guard let out = AVAudioPCMBuffer(pcmFormat: output, frameCapacity: capacity) else { return Data() }
        let once = Once()
        var error: NSError?
        converter.convert(to: out, error: &error) { _, status in
            guard once.first() else {
                status.pointee = .noDataNow
                return nil
            }
            status.pointee = .haveData
            return buffer
        }
        guard error == nil, out.frameLength > 0, let samples = out.int16ChannelData else { return Data() }
        return Data(bytes: samples[0], count: Int(out.frameLength) * 2)
    }

    private static func slice(_ buffer: AVAudioPCMBuffer, from: Int, count: Int) -> AVAudioPCMBuffer? {
        guard count > 0, let out = AVAudioPCMBuffer(pcmFormat: buffer.format, frameCapacity: AVAudioFrameCount(count)),
              let src = buffer.floatChannelData, let dst = out.floatChannelData else { return nil }
        let channels = Int(buffer.format.channelCount)
        let interleaved = buffer.format.isInterleaved
        if interleaved {
            dst[0].update(from: src[0].advanced(by: from * channels), count: count * channels)
        } else {
            for c in 0..<channels { dst[c].update(from: src[c].advanced(by: from), count: count) }
        }
        out.frameLength = AVAudioFrameCount(count)
        return out
    }
}

/// True the first time only; the converter's input block runs on the tap's thread, synchronously.
private final class Once: @unchecked Sendable {
    private var used = false

    func first() -> Bool {
        defer { used = true }
        return !used
    }
}
