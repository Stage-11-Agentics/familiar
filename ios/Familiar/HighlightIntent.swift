import AppIntents

/// *(w22)* HIGHLIGHT from the locked phone (day 2, ticket H3): the Action button, or Siri ("Highlight in Familiar"),
/// presses the key without opening the app. The press is `AppModel.highlight`, the key's own, with `via` `shortcut`.
/// The intent lives in the app target, so it runs in the app's process: the one that is recording.
struct HighlightIntent: AppIntent {
    static let title: LocalizedStringResource = "Highlight"
    static let description = IntentDescription("Keeps the last minute of what was said, while Familiar records.")
    /// Never brings the app to the front.
    static let supportedModes: IntentModes = .background
    /// It runs with the phone locked.
    static let authenticationPolicy: IntentAuthenticationPolicy = .alwaysAllowed

    static let notRecording = "Familiar isn't recording"

    /// The app's model, set as the app is made (iOS makes the app, in the background if need be, before it performs).
    @MainActor static weak var model: AppModel?

    @MainActor
    func perform() async throws -> some IntentResult & ProvidesDialog {
        .result(dialog: IntentDialog(stringLiteral: Self.press(Self.model)))
    }

    /// Presses HIGHLIGHT on `model` and says what came of it: `Kept 2:14` (for a second press while the key still reads
    /// KEPT, the first one's time), or that nothing records: no session, one ending, or off the record.
    @MainActor
    static func press(_ model: AppModel?, now: Date = Date()) -> String {
        guard let model else { return notRecording }
        model.highlight(via: .shortcut, now: now)
        guard model.onRecord, !model.ending, let kept = model.keptHighlight(at: now) else { return notRecording }
        return Highlight.kept(at: kept.at)
    }
}

/// *(w22)* Offers HIGHLIGHT to Siri, Shortcuts and the Action button from the install, with nothing for him to build.
struct FamiliarShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: HighlightIntent(),
                    phrases: ["Highlight in \(.applicationName)", "\(.applicationName) highlight"],
                    shortTitle: "Highlight",
                    systemImageName: "highlighter")
    }
}
