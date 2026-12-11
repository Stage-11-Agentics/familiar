import AVFoundation
import XCTest

/// Item 14: a file's remaining frames (a 64-bit position) are scheduled without narrowing them to a 32-bit count.
final class CaptureProbes: XCTestCase {
    /// What the file path hands the player, in order.
    private final class Recorder: SegmentScheduling {
        var segments: [(start: AVAudioFramePosition, count: AVAudioFrameCount)] = []
        func schedule(startingFrame: AVAudioFramePosition, frameCount: AVAudioFrameCount) {
            segments.append((startingFrame, frameCount))
        }
    }

    /// The file playback path, from a relaunch's `#t=` offset, with a file longer than a 32-bit frame count: every
    /// remaining frame reaches the player once, contiguous and in order, none narrowed away.
    func testFilePlaybackSchedulesEveryRemainingFrame() {
        let rate = 48_000.0
        let offset: TimeInterval = 3
        let first = AVAudioFramePosition(rate * offset)
        let remaining = AVAudioFramePosition(UInt32.max) * 2 + 12_345   // about 50 hours at 48 kHz
        let player = Recorder()
        let scheduled = AudioCapture.scheduleFile(length: first + remaining, sampleRate: rate, offset: offset, on: player)
        XCTAssertEqual(scheduled, remaining, "the tap's total is the whole remainder")
        XCTAssertGreaterThan(player.segments.count, 1, "one 32-bit segment cannot hold the remainder")
        XCTAssertEqual(player.segments.first?.start, first, "playback starts at the offset")
        var next = first
        for segment in player.segments {
            XCTAssertEqual(segment.start, next, "segments are contiguous and in order")
            XCTAssertGreaterThan(segment.count, 0)
            next += AVAudioFramePosition(segment.count)
        }
        XCTAssertEqual(next, first + remaining, "every remaining frame is handed to the player once")

        // A short file is one segment; an offset past the end schedules nothing.
        let short = Recorder()
        XCTAssertEqual(AudioCapture.scheduleFile(length: 160_000, sampleRate: 16_000, offset: 2.5, on: short), 120_000)
        XCTAssertEqual(short.segments.map(\.start), [40_000])
        XCTAssertEqual(short.segments.map(\.count), [120_000])
        let past = Recorder()
        XCTAssertEqual(AudioCapture.scheduleFile(length: 160_000, sampleRate: 16_000, offset: 99, on: past), 0)
        XCTAssertTrue(past.segments.isEmpty)
    }

    func testRemainingOverUInt32IsSplitWithoutLoss() {
        let first: AVAudioFramePosition = 48_000 * 3
        let remaining = AVAudioFramePosition(UInt32.max) * 2 + 12_345   // about 50 hours at 48 kHz
        let segments = AudioCapture.segments(from: first, count: remaining)
        XCTAssertEqual(segments.count, 3)
        var next = first
        for segment in segments {
            XCTAssertEqual(segment.start, next, "segments are contiguous")
            XCTAssertGreaterThan(segment.count, 0)
            next += AVAudioFramePosition(segment.count)
        }
        XCTAssertEqual(next, first + remaining, "every remaining frame is scheduled once")
        XCTAssertEqual(segments.last?.count, 12_345)
    }

    func testShortRemainderIsOneSegment() {
        let segments = AudioCapture.segments(from: 10, count: 16_000)
        XCTAssertEqual(segments.count, 1)
        XCTAssertEqual(segments.first?.start, 10)
        XCTAssertEqual(segments.first?.count, 16_000)
    }

    func testNothingLeftSchedulesNothing() {
        XCTAssertTrue(AudioCapture.segments(from: 1_000, count: 0).isEmpty)
        XCTAssertTrue(AudioCapture.segments(from: 1_000, count: -5).isEmpty)
    }

    func testSmallLimitSplitsEvenly() {
        let segments = AudioCapture.segments(from: 0, count: 10, limit: 4)
        XCTAssertEqual(segments.map(\.start), [0, 4, 8])
        XCTAssertEqual(segments.map(\.count), [4, 4, 2])
    }
}
