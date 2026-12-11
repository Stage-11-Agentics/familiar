import UserNotifications

/// *(w15, the Familiar Captain, Dec 3, 9:52 AM)* "the leave card also posts a local notification (time-sensitive where
/// allowed, sound and haptic) whose action is LEAVE, so he can leave from the lock screen or his watch without opening
/// the app; tapping the notification itself opens the card. STAY needs no action there (ignoring it is staying)." Still
/// his tap, so within Atin's 9:16 AM rule. The model speaks to the system through this seam, so the probes stand in.
@MainActor protocol AskAlerts: AnyObject {
    /// One notification for the ask card `key` of the session `scope`, its one action LEAVE.
    func post(_ ask: NoAIsAsk, key: String, scope: String)
    /// The cards' notifications go (answered, closed, the session off or ended), delivered and pending alike.
    func remove(keys: [String], scope: String)
    /// Every notification Familiar left (a new session starts with none of an earlier one's).
    func clear()
    /// Calls `undetermined` when he has never been asked about notifications.
    func whenUndetermined(_ undetermined: @escaping @MainActor @Sendable () -> Void)
    /// The system's question, once.
    func askPermission()
    /// *(T4, the dead man)* The input of the session on screen just delivered audio: its notifications that he is no
    /// longer heard are set `DeadMan.rungs` from now, in place of those pending (and of any already shown).
    func armDeadMan()
    /// The dead man's notifications go, pending and shown: the session ended or stopped.
    func disarmDeadMan()
    /// *(battery warning)* The battery is at `percent` and not charging while a session records (`BatteryWarning`):
    /// one notice now, in place of an earlier one, shown as a banner in front too.
    func postBattery(percent: Int)
}

/// *(T4, the code audit of Dec 3)* The phone can go deaf locked in his pocket (a call, Siri, an alarm, AirPods): iOS
/// suspends an app whose audio stopped, and the input's watch runs only while the app runs, so nothing tells him. Each
/// chunk the screen's session captures (on or off the record) sets one local notification `after` seconds ahead, at
/// most once every `every` seconds; while audio arrives it never comes, and iOS shows it even with the app suspended.
///
/// *(Saturday lost audio)* One notice is not enough. Sat Dec 5 the phone's battery ran out, 7 min 35 s
/// into a session; the phone was back on, charging, 79 s later, but nothing starts an app after a restart, and the one
/// notice came due 45 s after the last audio, while the phone was off. Nothing told him, and 1 h 51 min went unheard
/// with the phone on beside him. So the notice comes again at each of `rungs` after the last audio, for an hour: one
/// due while the phone is off, or one he misses, is followed by the next. Each rung is a request of its own (one
/// identifier would let a later rung replace an earlier one before it came), all in one thread.
enum DeadMan {
    static let identifier = "familiar.dead_man"
    static let after: TimeInterval = 45
    static let every: TimeInterval = 10
    /// Seconds after the last audio at which he is told, each once; the first is `after`.
    static let rungs: [TimeInterval] = [after, 2 * 60, 5 * 60, 15 * 60, 30 * 60, 60 * 60]
    static let title = "Familiar stopped hearing"
    static let body = "Open it to resume."

    /// The first rung keeps the original identifier; each later one adds its place.
    static func identifier(rung: Int) -> String { rung == 0 ? identifier : "\(identifier).\(rung)" }

    /// Every rung's identifier: what an arm replaces and a disarm takes away.
    static var identifiers: [String] { rungs.indices.map(identifier(rung:)) }

    /// The notice `seconds` after the last audio: the first as it always read, a later one saying how long it has been.
    static func content(after seconds: TimeInterval = after) -> UNMutableNotificationContent {
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = seconds > after ? "Nothing heard for \(span(seconds)). \(body)" : body
        content.sound = .default
        content.interruptionLevel = .timeSensitive
        content.threadIdentifier = identifier
        return content
    }

    /// What one arm sets: a request per rung, due that long from now.
    static func requests() -> [UNNotificationRequest] {
        rungs.enumerated().map { rung, seconds in
            UNNotificationRequest(identifier: identifier(rung: rung), content: content(after: seconds),
                                  trigger: UNTimeIntervalNotificationTrigger(timeInterval: seconds, repeats: false))
        }
    }

    /// "2 minutes", "1 hour": a rung's distance from the last audio, as the notice says it.
    static func span(_ seconds: TimeInterval) -> String {
        let minutes = Int((seconds / 60).rounded())
        if minutes >= 60, minutes % 60 == 0 {
            let hours = minutes / 60
            return hours == 1 ? "1 hour" : "\(hours) hours"
        }
        return minutes == 1 ? "1 minute" : "\(minutes) minutes"
    }
}

/// What he did with an ask's notification: its LEAVE action, or a tap on the notification itself.
enum AskAlertResponse: Sendable {
    case leave
    case open
}

/// The ask cards' notifications (and the dead man's) through `UNUserNotificationCenter`, and its delegate. Made once at
/// launch, before the app finishes launching, so an action that wakes the app finds it. No entitlement and no
/// capability is added: without the time-sensitive entitlement iOS delivers `.timeSensitive` as active ("where
/// allowed"), and the device build's automatic signing stays as it is. A tap on the dead man's carries no card: it only
/// opens the app, and the app's return to the front opens a silent input again.
@MainActor final class AskNotifications: NSObject, AskAlerts, UNUserNotificationCenterDelegate {
    nonisolated static let category = "familiar.no_ais_ask"
    nonisolated static let leaveAction = "familiar.no_ais_ask.leave"

    private weak var model: AppModel?
    private let center = UNUserNotificationCenter.current()

    init(model: AppModel) {
        self.model = model
        super.init()
        center.delegate = self
        center.setNotificationCategories([Self.leaveCategory])
    }

    /// One action, LEAVE, run without opening the app (no `.foreground`) and from the lock screen (no
    /// `.authenticationRequired`); no dismiss action: ignoring it is staying.
    nonisolated static var leaveCategory: UNNotificationCategory {
        UNNotificationCategory(identifier: category,
                               actions: [UNNotificationAction(identifier: leaveAction, title: "Leave", options: [])],
                               intentIdentifiers: [], options: [])
    }

    nonisolated static func identifier(key: String, scope: String) -> String { "\(category).\(scope).\(key)" }

    /// The card's words: its head as the title, what was heard (or the talk's title) as the body, the sound, and
    /// time-sensitive.
    nonisolated static func content(_ ask: NoAIsAsk, key: String, scope: String) -> UNMutableNotificationContent {
        let content = UNMutableNotificationContent()
        content.title = RulesText.alertTitle
        content.body = ask.text
        content.sound = .default
        content.interruptionLevel = .timeSensitive
        content.categoryIdentifier = category
        content.threadIdentifier = category
        content.userInfo = ["key": key, "scope": scope]
        return content
    }

    func post(_ ask: NoAIsAsk, key: String, scope: String) {
        let request = UNNotificationRequest(identifier: Self.identifier(key: key, scope: scope),
                                            content: Self.content(ask, key: key, scope: scope), trigger: nil)
        center.add(request, withCompletionHandler: nil)
    }

    func remove(keys: [String], scope: String) {
        let ids = keys.map { Self.identifier(key: $0, scope: scope) }
        center.removePendingNotificationRequests(withIdentifiers: ids)
        center.removeDeliveredNotifications(withIdentifiers: ids)
    }

    func clear() {
        center.removeAllPendingNotificationRequests()
        center.removeAllDeliveredNotifications()
    }

    func whenUndetermined(_ undetermined: @escaping @MainActor @Sendable () -> Void) {
        center.getNotificationSettings { settings in
            guard settings.authorizationStatus == .notDetermined else { return }
            Task { @MainActor in undetermined() }
        }
    }

    func askPermission() {
        center.requestAuthorization(options: [.alert, .sound]) { _, _ in }
    }

    /// The same identifiers each time, so the new requests replace the pending ones; any already shown (he was deaf and
    /// now is heard again) leave the lock screen.
    func armDeadMan() {
        center.removeDeliveredNotifications(withIdentifiers: DeadMan.identifiers)
        for request in DeadMan.requests() { center.add(request, withCompletionHandler: nil) }
    }

    func disarmDeadMan() {
        center.removePendingNotificationRequests(withIdentifiers: DeadMan.identifiers)
        center.removeDeliveredNotifications(withIdentifiers: DeadMan.identifiers)
    }

    func postBattery(percent: Int) {
        let content = BatteryWarning.content(percent)
        center.add(UNNotificationRequest(identifier: BatteryWarning.identifier, content: content, trigger: nil),
                   withCompletionHandler: nil)
    }

    /// In front, the card and its haptic are the alert: the notification only waits in the list. (So does the dead
    /// man's: in front the state line already reads NOT HEARING.) *(battery warning)* The battery's notice is the one
    /// exception: no line on the screen says it, so in front it shows as a banner with its sound.
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                            withCompletionHandler completionHandler:
                                                @escaping (UNNotificationPresentationOptions) -> Void) {
        if notification.request.identifier == BatteryWarning.identifier {
            completionHandler([.banner, .sound, .list])
        } else {
            completionHandler([.list])
        }
    }

    /// LEAVE runs the card's LEAVE; a tap on the notification opens the app to the card.
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                            withCompletionHandler completionHandler: @escaping () -> Void) {
        let info = response.notification.request.content.userInfo
        let key = info["key"] as? String
        let scope = info["scope"] as? String
        let what: AskAlertResponse?
        switch response.actionIdentifier {
        case Self.leaveAction: what = .leave
        case UNNotificationDefaultActionIdentifier: what = .open
        default: what = nil
        }
        let done = Done(completionHandler)
        Task { @MainActor in
            if let key, let scope, let what { self.model?.askAlertAnswered(what, key: key, scope: scope) }
            done.run()
        }
    }

    private struct Done: @unchecked Sendable {
        let run: () -> Void
        init(_ run: @escaping () -> Void) { self.run = run }
    }
}
