import XCTest

/// The harness itself: the bundle compiles the app's sources and runs on the probe simulator.
final class ProbeHarness: XCTestCase {
    func testAppSourcesCompileIntoTheBundle() {
        XCTAssertEqual(Mode(rawValue: "casual"), .casual)
        XCTAssertTrue(LocalSession.root.path.hasSuffix("Application Support/Familiar"))
    }
}
