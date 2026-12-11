import UIKit
import UserNotifications

/// *(battery warning, the Familiar Captain, Fri Dec 11)* Sat Dec 5 the phone's battery ran out 7 min 35 s into a
/// session: the phone went off and the recording with it
/// (Saturday lost audio). A charger was within reach (the phone was on again 79 s later), and nothing had said the
/// battery was nearly empty. Now a session that starts with the battery at 10% or lower and not charging says so at
/// once, and one that records says so when the battery reaches 10% and again at 5%: one notice with its sound,
/// time-sensitive where allowed, that reaches him with the phone locked and shows as a banner in front too
/// (`AskAlerts.postBattery`). A charge resets it: unplugged again and low, he is told again, a charge no reading saw
/// included (a level `rearmAbove` points or more above a mark re-arms it). Each Start begins anew.
struct BatteryWarning {
    static let identifier = "familiar.battery"
    /// The levels, in percent, at which he is told, each once until the phone charges.
    static let marks = [10, 5]
    static let body = "Plug in, or recording stops with the phone."
    /// How far above a mark a reading must be to re-arm it with no charge seen: a one-point wobble unplugged (10, 11,
    /// 10) or a 5% step (10, 15, 10) is not a charge, and tells nothing again (train 113's verifier, run 3).
    static let rearmAbove = 6

    /// The marks he has been told of since the last charge (or the Start).
    private(set) var told: Set<Int> = []

    /// One reading: `level` from 0 to 1 (below 0 when unknown, as on the simulator), `charging` when plugged in
    /// (charging or full). The percent to tell him of now, or nil. A reading below more than one untold mark (a Start
    /// at 4%) tells him once, of the level as it is.
    mutating func reading(level: Float, charging: Bool) -> Int? {
        guard level >= 0 else { return nil }
        if charging {
            told.removeAll()
            return nil
        }
        let percent = Int((level * 100).rounded())
        // (Astra on 84214304, item 1) A charge can fall wholly between two readings (no audio, so no beat): a level
        // `rearmAbove` points or more above a mark re-arms it, whatever was seen.
        told = told.filter { percent < $0 + Self.rearmAbove }
        let reached = Self.marks.filter { percent <= $0 }
        guard reached.contains(where: { !told.contains($0) }) else { return nil }
        told.formUnion(reached)
        return percent
    }

    static func content(_ percent: Int) -> UNMutableNotificationContent {
        let content = UNMutableNotificationContent()
        content.title = "Battery \(percent)%"
        content.body = body
        content.sound = .default
        content.interruptionLevel = .timeSensitive
        content.threadIdentifier = identifier
        return content
    }

    /// The phone's battery now (monitoring is turned on by the first read).
    @MainActor static func now() -> (level: Float, charging: Bool) {
        let device = UIDevice.current
        if !device.isBatteryMonitoringEnabled { device.isBatteryMonitoringEnabled = true }
        let state = device.batteryState
        return (device.batteryLevel, state == .charging || state == .full)
    }
}
