@preconcurrency import AVFoundation
import AudioToolbox

/// *(w16)* The audio frames' Opus (Atin's cellular session of Dec 3: the link carried a fifth to a half of PCM's
/// 256 kbit/s for a minute at a time, and the transcript fell up to 77 s behind the room). A link whose server answered
/// `codec` `opus` sends each frame's samples as Opus at about 24 kbit/s, mono 16 kHz, in 20 ms packets, from a fresh
/// encoder each frame, so any frame decodes alone (a resend from `need` or `resumed` starts anywhere). The phone's own
/// recording stays PCM: only what goes on the link is encoded, as it goes.
///
/// A frame's body after its 8-byte sample index (PROTOCOL.md, "Audio frame"): big-endian `UInt32` samples, `UInt16`
/// the encoder's lead-in (`skip`), then each packet as a big-endian `UInt16` length and its bytes. The server decodes
/// the packets, drops the first `skip` samples and keeps `samples`.
final class OpusFrames {
    static let codec = "opus"
    static let bitRate = 24_000
    /// At most 10 s in a frame (the server's limit).
    static let maxSamples = 160_000

    private let converter: AVAudioConverter
    private let pcmFormat: AVAudioFormat
    private let opusFormat: AVAudioFormat
    /// The encoder's lead-in: the decoded audio starts this many samples late.
    let skip: UInt16

    /// Nil where this device has no Opus encoder: its links ask for PCM.
    init?() {
        guard let pcm = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: AudioCapture.sampleRate, channels: 1,
                                      interleaved: true) else { return nil }
        var description = AudioStreamBasicDescription(mSampleRate: AudioCapture.sampleRate, mFormatID: kAudioFormatOpus,
                                                      mFormatFlags: 0, mBytesPerPacket: 0, mFramesPerPacket: 320,
                                                      mBytesPerFrame: 0, mChannelsPerFrame: 1, mBitsPerChannel: 0,
                                                      mReserved: 0)
        guard let opus = AVAudioFormat(streamDescription: &description),
              let converter = AVAudioConverter(from: pcm, to: opus) else { return nil }
        converter.bitRate = Self.bitRate
        let lead = converter.primeInfo.leadingFrames
        guard lead <= 1_600 else { return nil }
        self.converter = converter
        self.pcmFormat = pcm
        self.opusFormat = opus
        self.skip = UInt16(lead)
    }

    /// The frame's body for `pcm` (s16le mono 16 kHz, whole samples), or nil if it could not be encoded.
    func body(_ pcm: Data) -> Data? {
        let samples = pcm.count / 2
        guard samples > 0, samples <= Self.maxSamples,
              let buffer = AVAudioPCMBuffer(pcmFormat: pcmFormat, frameCapacity: AVAudioFrameCount(samples)),
              let channel = buffer.int16ChannelData else { return nil }
        buffer.frameLength = AVAudioFrameCount(samples)
        pcm.withUnsafeBytes { raw in
            guard let base = raw.baseAddress else { return }
            memcpy(channel[0], base, samples * 2)
        }
        converter.reset()                 // a fresh encoder: this frame decodes alone
        var out = Data(capacity: samples / 8 + 64)
        Self.append(UInt32(samples), to: &out)
        Self.append(skip, to: &out)
        let fed = FedOnce()
        while true {
            let packets = AVAudioCompressedBuffer(format: opusFormat, packetCapacity: 32,
                                                  maximumPacketSize: max(converter.maximumOutputPacketSize, 1_500))
            var error: NSError?
            let status = converter.convert(to: packets, error: &error) { _, inputStatus in
                guard fed.first() else {
                    inputStatus.pointee = .endOfStream
                    return nil
                }
                inputStatus.pointee = .haveData
                return buffer
            }
            if status == .error || error != nil { return nil }
            guard let descriptions = packets.packetDescriptions else { return nil }
            for i in 0..<Int(packets.packetCount) {
                let d = descriptions[i]
                let size = Int(d.mDataByteSize)
                guard size > 0, size <= Int(UInt16.max) else { return nil }
                Self.append(UInt16(size), to: &out)
                out.append(packets.data.advanced(by: Int(d.mStartOffset)).assumingMemoryBound(to: UInt8.self),
                           count: size)
            }
            if status == .endOfStream || packets.packetCount == 0 { break }
        }
        return out
    }

    private static func append<T: FixedWidthInteger>(_ value: T, to data: inout Data) {
        var big = value.bigEndian
        withUnsafeBytes(of: &big) { data.append(contentsOf: $0) }
    }
}

/// True the first time only; the converter's input block runs synchronously, on the caller's thread.
private final class FedOnce: @unchecked Sendable {
    private var used = false

    func first() -> Bool {
        defer { used = true }
        return !used
    }
}
