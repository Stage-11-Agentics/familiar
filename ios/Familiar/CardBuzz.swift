import AudioToolbox
import Foundation

/// *(w18)* A buzz when a new card comes (Atin, Dec 3: "Whenever there's a card, I want to get a vibration on the phone,
/// optionally. I want a button to turn that on and off"). The Menu's NEW CARDS holds the switch (`Settings.Buzz`, on
/// by default).
///
/// How it reaches him with the phone locked in his pocket: the buzz is the system's vibrate,
/// `AudioServicesPlaySystemSound(kSystemSoundID_Vibrate)`, played by the system's sound server for an app that is
/// running. Familiar runs in the background while it records (background mode `audio`, the input open), so a card that
/// reaches it there buzzes there, the screen locked included. A feedback generator (UIFeedbackGenerator) or Core
/// Haptics would not: they play only while the app is in front. iOS mutes haptics and system sounds, this vibrate
/// included, while an app records, unless its audio session allows them during recording: the input asks that
/// (`AudioCapture.allowBuzz`). The phone's own Vibration setting (Settings, Accessibility, Touch) still rules it. No
/// notification is posted: nothing lands on the lock screen, and nothing waits on his Focus.
///
/// Which cards: one the phone has not had (a card the server sends again, by its id, is dropped before it gets here),
/// that comes into the feed (not an answer filed in a page's conversation, not a spoken line, not Jev's waiting card;
/// the card that takes a waiting card's place is the moment's first and buzzes; one that takes a shown card's place
/// does not), live on the record (never off the record, never while it ends), and not in a reattach's catch-up (the
/// cards a server sends again between `started` or `resumed` and its `status`). An ask for no AIs has its own haptic
/// and notification. At most one buzz every `every` seconds: a card inside that is shown and not buzzed.
struct CardBuzz {
    static let every: TimeInterval = 10

    /// When the last buzz went, on the phone's uptime clock (no wall clock step moves it).
    private(set) var last: TimeInterval?

    /// True when a buzz may go at `now` (uptime seconds), and then it counts as the last.
    mutating func take(at now: TimeInterval = ProcessInfo.processInfo.systemUptime) -> Bool {
        if let last, now - last < Self.every { return false }
        last = now
        return true
    }

    /// The vibrate itself. Safe from any thread; on the simulator it does nothing.
    static func vibrate() {
        AudioServicesPlaySystemSound(kSystemSoundID_Vibrate)
    }
}
