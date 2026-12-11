import SwiftUI

@main
struct FamiliarApp: App {
    @State private var model: AppModel

    init() {
        let model = AppModel(config: .current(), background: AppBackgroundTime())
        // (w15, the Familiar Captain, Dec 3, 9:52 AM) The ask cards' notifications, their delegate set before the app
        // finishes launching so a LEAVE that wakes it is heard.
        if model.config.notify { model.alerts = AskNotifications(model: model) }
        _model = State(initialValue: model)
        HighlightIntent.model = model   // (w22 H3) the Action button's and Siri's HIGHLIGHT presses this one
    }

    var body: some Scene {
        WindowGroup {
            RootView(model: model)
                .preferredColorScheme(.dark)
                .task { model.launched() }
        }
    }
}

struct RootView: View {
    @Bindable var model: AppModel
    @Environment(\.scenePhase) private var phase

    var body: some View {
        ZStack {
            Theme.surface.ignoresSafeArea()
            switch model.screen {
            case .start: StartView(model: model)
            case .consent: ConsentView(model: model)
            case .live: LiveView(model: model)
            case .leftOpen: LeftOpenView(model: model)
            }
        }
        // (w21) The NOTE field, over whatever screen is up.
        .modifier(NoteOverlay(model: model))
        // (w22 C2) The guest screen, over everything while a conversation is on.
        .modifier(ConverseOverlay(model: model))
        .foregroundStyle(Theme.text)
        .monospacedDigit()
        .environment(\.still, model.config.still)
        // (w12) Back in front: any recorder still taking audio that the screen does not show is found and shown.
        .onChange(of: phase) { _, now in
            if now == .background { model.backgrounded() }
            if now == .active { model.foregrounded() }
        }
    }
}
