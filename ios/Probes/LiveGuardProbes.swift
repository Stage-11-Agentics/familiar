import Foundation
import XCTest

/// No probe reaches the standing server on Atlas: under XCTest a configuration that names no server points where
/// nothing listens, and the runner names that server in the environment (ios/probe.py). On Dec 3, 8:49 AM a probe's
/// model reached the standing server and composed a leave card on Atin's ended session.
final class LiveGuardProbes: XCTestCase {
    func testAConfigThatNamesNoServerNeverPointsAtTheStandingServer() {
        XCTAssertTrue(LaunchConfig.underTest, "the probes run under XCTest")
        XCTAssertEqual(LaunchConfig().server, LaunchConfig.unroutableServer)
        XCTAssertEqual(LaunchConfig.current([:]).server, LaunchConfig.unroutableServer)
        XCTAssertNotEqual(LaunchConfig.current().server, LaunchConfig.standingServer, "the runner's environment")
        XCTAssertEqual(LaunchConfig.current(["FAMILIAR_SERVER": "ws://127.0.0.1:1/ws"]).server.port, 1, "a named one wins")
    }

    func testTheRunnerNamesTheUnroutableServer() {
        XCTAssertEqual(ProcessInfo.processInfo.environment["FAMILIAR_SERVER"], LaunchConfig.unroutableServer.absoluteString)
    }
}
