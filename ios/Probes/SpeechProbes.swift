import AVFoundation
import XCTest

/// Probes for the speech hardening items: the silent speech log reports write failures (item 10), and the two
/// agents differ when one English voice is installed (item 28). Nothing here plays audio.
final class SpeechProbes: XCTestCase {
    private func scratch() throws -> URL {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("speech-probe-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        addTeardownBlock { try? FileManager.default.removeItem(at: dir) }
        return dir
    }

    func testLogAppendsOneLinePerUtterance() throws {
        let url = try scratch().appendingPathComponent("Familiar/speech.jsonl")
        try SpeechLog.append(["id": "a", "samples": 10], to: url)
        try SpeechLog.append(["id": "b", "samples": 20], to: url)
        let lines = try String(contentsOf: url, encoding: .utf8).split(separator: "\n")
        XCTAssertEqual(lines.count, 2)
        XCTAssertTrue(lines[1].contains("\"id\":\"b\""))
    }

    func testLogReportsAnUnwritablePath() throws {
        let blocker = try scratch().appendingPathComponent("file")
        try Data("x".utf8).write(to: blocker)                       // a file where the folder should be
        let url = blocker.appendingPathComponent("speech.jsonl")
        XCTAssertThrowsError(try SpeechLog.append(["id": "a"], to: url))
    }

    func testLogReportsARowThatIsNotJSON() throws {
        let url = try scratch().appendingPathComponent("speech.jsonl")
        XCTAssertThrowsError(try SpeechLog.append(["when": Date()], to: url))
        XCTAssertFalse(FileManager.default.fileExists(atPath: url.path))
    }

    func testLogReportsAReadOnlyFile() throws {
        let url = try scratch().appendingPathComponent("speech.jsonl")
        try SpeechLog.append(["id": "a"], to: url)
        try FileManager.default.setAttributes([.posixPermissions: 0o444], ofItemAtPath: url.path)
        addTeardownBlock { try? FileManager.default.setAttributes([.posixPermissions: 0o644], ofItemAtPath: url.path) }
        if getuid() != 0 { XCTAssertThrowsError(try SpeechLog.append(["id": "b"], to: url)) }
    }

    /// Item 10, through the voice itself: a silent utterance whose log line cannot be written is still reported as
    /// said, and the failed line is reported, never dropped.
    @MainActor func testVoiceReportsFailedSilentAppend() async throws {
        let blocker = try scratch().appendingPathComponent("file")
        try Data("x".utf8).write(to: blocker)                       // a file where the log's folder should be
        let url = blocker.appendingPathComponent("speech.jsonl")
        let voice = Voice(silent: true, logURL: url)
        let said = expectation(description: "the utterance is reported")
        var spoken: Voice.Spoken?
        voice.say("u1", "Hi.") { spoken = $0; said.fulfill() }
        await fulfillment(of: [said], timeout: 30)
        XCTAssertEqual(spoken?.id, "u1")
        XCTAssertEqual(voice.logFailures.count, 1, "the unwritten log line was dropped silently")
        XCTAssertTrue(voice.logFailures.first?.contains(url.path) == true)
        XCTAssertFalse(FileManager.default.fileExists(atPath: url.path))

        // The same voice with a writable log writes the line and reports nothing.
        let good = try scratch().appendingPathComponent("speech.jsonl")
        let ok = Voice(silent: true, logURL: good)
        let again = expectation(description: "the second utterance is reported")
        ok.say("u2", "Hi.") { _ in again.fulfill() }
        await fulfillment(of: [again], timeout: 30)
        XCTAssertTrue(ok.logFailures.isEmpty)
        XCTAssertTrue(try String(contentsOf: good, encoding: .utf8).contains("\"id\":\"u2\""))
    }

    /// Item 28, on the utterance the voice speaks: with one English voice installed, both agents use it and their
    /// utterances still differ in pitch or rate, each exactly as chosen.
    @MainActor func testVoiceConfiguresDistinctUtterancesWithOneVoice() {
        let english = Voice.installedVoices.filter { $0.language.hasPrefix("en") }.sorted { $0.identifier < $1.identifier }
        let one = Array(english.prefix(1))
        let g = Voice.utterance("Hello.", agent: .gregorovich, voices: one)
        let p = Voice.utterance("Hello.", agent: .phosphor, voices: one)
        XCTAssertEqual(g.voice?.identifier, p.voice?.identifier, "one voice installed: both agents use it")
        if let only = one.first { XCTAssertEqual(g.voice?.identifier, only.identifier) }
        XCTAssertTrue(g.pitchMultiplier != p.pitchMultiplier || g.rate != p.rate,
                      "the two agents' utterances are the same: pitch \(g.pitchMultiplier), rate \(g.rate)")
        for (agent, utterance) in [(Agent.gregorovich, g), (.phosphor, p)] {
            let choice = VoiceChooser.choose(agent, from: one)
            XCTAssertEqual(utterance.pitchMultiplier, choice.pitch, "\(agent) pitch")
            XCTAssertEqual(utterance.rate, choice.rate, "\(agent) rate")
        }
    }

    private func voices(_ ids: String...) -> [VoiceOption] {
        ids.map { VoiceOption(identifier: $0, language: $0.contains("en-GB") ? "en-GB" : "en-US") }
    }

    func testOneEnglishVoiceStillGivesTwoDifferentAgents() {
        let one = voices("com.apple.voice.compact.en-US.Samantha")
        let g = VoiceChooser.choose(.gregorovich, from: one)
        let p = VoiceChooser.choose(.phosphor, from: one)
        XCTAssertNotEqual(g, p)
        XCTAssertTrue(g.pitch != p.pitch || g.rate != p.rate)
        XCTAssertEqual(g.identifier, p.identifier)
    }

    func testNoEnglishVoiceStillGivesTwoDifferentAgents() {
        let none = [VoiceOption(identifier: "com.apple.voice.compact.fr-FR.Thomas", language: "fr-FR")]
        let g = VoiceChooser.choose(.gregorovich, from: none)
        let p = VoiceChooser.choose(.phosphor, from: none)
        XCTAssertNil(g.identifier)
        XCTAssertTrue(g.pitch != p.pitch || g.rate != p.rate)
    }

    func testTwoEnglishVoicesGiveTwoVoices() {
        let two = voices("com.apple.voice.compact.en-GB.Daniel", "com.apple.voice.compact.en-US.Samantha")
        XCTAssertEqual(VoiceChooser.choose(.gregorovich, from: two).identifier, "com.apple.voice.compact.en-US.Samantha")
        XCTAssertEqual(VoiceChooser.choose(.phosphor, from: two).identifier, "com.apple.voice.compact.en-GB.Daniel")
    }

    func testChoiceDoesNotDependOnListOrder() {
        let a = voices("x.en-US.B", "x.en-US.A", "x.en-US.C")
        XCTAssertEqual(VoiceChooser.choose(.phosphor, from: a), VoiceChooser.choose(.phosphor, from: a.reversed()))
        XCTAssertNotEqual(VoiceChooser.choose(.gregorovich, from: a).identifier, VoiceChooser.choose(.phosphor, from: a).identifier)
    }
}
