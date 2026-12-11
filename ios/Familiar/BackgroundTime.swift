import UIKit

/// *(w10)* Time from iOS to finish an end once the app leaves the screen (he taps End and locks the phone at once):
/// `begin` asks for it, and the closure it returns gives it back (at most once). The app's is UIKit's background task;
/// the probes pass their own, since a hostless test has no application.
@MainActor
protocol BackgroundTime: AnyObject {
    func begin(_ name: String) -> @MainActor @Sendable () -> Void
}

/// UIKit's background task: iOS lets a suspended app run on for a while (about 30 s), and the expiry gives it back.
@MainActor
final class AppBackgroundTime: BackgroundTime {
    func begin(_ name: String) -> @MainActor @Sendable () -> Void {
        let task = Held()
        task.id = UIApplication.shared.beginBackgroundTask(withName: name) { task.end() }
        return { task.end() }
    }

    @MainActor
    private final class Held {
        var id = UIBackgroundTaskIdentifier.invalid

        func end() {
            guard id != .invalid else { return }
            UIApplication.shared.endBackgroundTask(id)
            id = .invalid
        }
    }
}
