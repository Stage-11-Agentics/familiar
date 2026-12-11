import SwiftUI

/// (w13) The live screen of 0.8 (W12 Settings' spec, `docs/research/w12-settings.md`). From the top: the top line
/// (the Menu key, the thinking mark or STOP, the recording key in the middle, and the word and the day's time on the
/// right), what it hears, the stage where the day's cards are one feed, the newest on top, over the mark, and CHAT.
/// A card's page covers all of it, and so does the Menu's sheet (`MenuSheet`, since Dec 3, 8:35 AM). Every band has a
/// fixed height, so nothing moves when a line, a card or a request arrives.
struct LiveView: View {
    @Bindable var model: AppModel
    @Environment(\.colorSchemeContrast) private var contrast
    @Environment(\.still) private var still
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    /// Where each card was last drawn, for the page to grow out of and back into; not observed.
    @State private var frames = FeedFrames()
    /// The page's frame while it grows or shrinks; nil once it is the screen.
    @State private var zoom: CGRect?
    @State private var bounds: CGRect = .zero
    /// The page drawn: the open one, or the one running back into its card.
    @State private var shown: String?
    /// (w13) The Menu's sheet is at rest over the whole screen: what it covers is off the screen, as under a page.
    @State private var sheetRest = false
    /// *(d3, F5)* The listening page in view, as the feed's scroll moves.
    @State private var backdrop: Backdrop
    private let initialDrawer: AppModel.Drawer?

    /// The bands under the CHAT key.
    static let controlsHeight: CGFloat = 62
    /// *(w22)* MY CARD's width at the band's right end; CHAT and HIGHLIGHT share the rest (125 each on a 402-pt
    /// phone). The key's words: its VoiceOver name stays `LeaveSheet.key`.
    static let contactWidth: CGFloat = 112
    static let contactWords = "My card"

    init(model: AppModel, drawer: AppModel.Drawer? = nil) {
        self.model = model
        initialDrawer = drawer
        _backdrop = State(initialValue: Backdrop(shows: model.surfaced == nil))
    }

    var body: some View {
        // Under a page that is the whole screen the bands are only their places: hidden or clear, a view stays in
        // VoiceOver's tree, so `speech.stop`, `record.toggle` and `menu.open` exist once. The stage stays alive in the
        // same place, unseen, untouchable and out of the tree: a feed made anew loses its position, and CLOSE must
        // return to the same card in view, in its place (rule 12). (w13) So under the Menu's sheet at rest; while it
        // comes, goes or follows a finger, the live screen shows where it is not.
        #if DEBUG
        let _ = FeedCount.liveBodies += 1
        #endif
        let covered = (shown != nil && zoom == nil) || sheetRest
        // (w14) Leaving his card (MY CONTACT) is a sheet over the whole screen, a page and the top line
        // included, since he hands the phone over (spec ca404a8); the paused stripes still frame it. What it covers is
        // out of VoiceOver's tree: the bands only their places (hidden, even when false, their texts would join into
        // one frame).
        let leaving = model.leave.isOpen
        ZStack(alignment: .topLeading) {
            VStack(spacing: 0) {
                if covered || leaving {
                    Color.clear.frame(height: StateBand.height)
                        .background { if !model.onRecord { PausedBackdrop() } }
                    Color.clear.frame(height: HearingBand.height + 1)
                } else {
                    StateBand(model: model)
                    HearingBand(model: model)
                    Rectangle().fill(Theme.edge).frame(height: 1)
                }
                stage
                    .opacity(covered ? 0 : 1)
                    .allowsHitTesting(!covered)
                    .accessibilityHidden(covered || leaving)
                if covered {
                    Color.clear.frame(height: Self.controlsHeight)
                } else {
                    controls.accessibilityHidden(leaving)
                }
            }
            // (w13) The Menu, the Transcript and Tech: a sheet over the whole screen (Atin, Dec 3, 8:35 AM).
            // (w13 My Card) Hidden under MY CARD from inside (`hidden`): an `accessibilityHidden` here, even false, made
            // the closed Menu's empty full-screen frame an element over the feed, and no card's key could be tapped.
            MenuSheet(model: model, open: model.drawer, close: { model.closeMenu() }, rest: $sheetRest,
                      hidden: leaving)
            if let key = shown {
                page(key).accessibilityHidden(leaving)
            }
            if leaving {
                // Clipped to the screen under the status bar, as a page is: its surface would otherwise run up behind
                // the clock, over the paused stripes there.
                LeaveSheet(model: model).clipped()
            }
        }
        .coordinateSpace(.named(FeedFrames.space))
        // Its own size, at its own origin: read from outside the space it names, a frame "in" that space comes back
        // in the window's (the safe area's top as its origin), and the page's mask would cut off its bar.
        .onGeometryChange(for: CGSize.self) { $0.size } action: { bounds = CGRect(origin: .zero, size: $0) }
        .overlay {
            // (w15) The day's first Start: the badges' gate covers the live screen until one tap; then, while
            // notifications were never asked about, the one line of why before the system's question.
            if model.badgeGate {
                BadgeGate(model: model)
            } else if model.notifyGate {
                NotifyGate(model: model)
            }
        }
        .overlay {
            // Off the record, the whole screen is framed in black and white stripes (w7), over a page too, so the
            // state reads from anywhere on it.
            if !model.onRecord {
                Stripes()
                    .mask(Rectangle().strokeBorder(.black, lineWidth: Stripes.frame(high: contrast == .increased)))
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
        }
        .onAppear {
            if let initialDrawer { model.drawer = initialDrawer }
            if model.page != nil { shown = model.page }
        }
        .onChange(of: model.page) { _, page in
            if let page { grow(page) } else if zoom == nil { shown = nil }
        }
    }

    // MARK: the stage: the feed over the mark, with its keys

    private var stage: some View {
        ZStack {
            Theme.field
            // The mark and the lines only while the listening page is in view (W12 Settings, Dec 3): under a short
            // feed a card's edge would cut through them. A 0.15 s fade, none under Reduce Motion and FAMILIAR_STILL.
            // *(d3, F5)* In view as the scroll moves: they come as the cards leave them, not once it rests.
            center
                .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { backdrop.height = $0 }
                .opacity(backdrop.shows ? 1 : 0)
                .animation(instant ? nil : .easeInOut(duration: 0.15), value: backdrop.shows)
            // *(d3, F2)* Equal while its model and its references are (`FeedView.==`), and sized by the stage, never by
            // its rows (`FeedFill`): a page opening or closing laid out the day's every card again.
            FeedFill { FeedView(model: model, frames: frames, backdrop: backdrop).equatable() }
                // Out of the tree under the Menu's sheet or a page (its own modifier wins over the stage's).
                .accessibilityHidden(model.drawer != nil || shown != nil || model.leave.isOpen)
            latest
            VStack(spacing: 0) {
                VStack(alignment: .leading, spacing: 8) {
                    Spacer(minLength: 0)
                    if model.undo != nil { undoKey }
                    if !model.proposals.isEmpty || !model.sayingOffers.isEmpty { ProposalStack(model: model) }
                }
                .padding(.horizontal, 12)
                .padding(.bottom, 8)
                // (w12, w13) A recorder the screen does not show: the start screen's strip, white, pinned at the stage's
                // foot over the feed, above the CHAT band and under any ask or UNDO, so it shows whatever card is in
                // view (spec 94c09bd); its END ends the other session only.
                // (w17) Another phone records and this phone's start waits: the server's words, in the same place.
                if let words = model.phoneBusyWords { PhoneBusyStrip(words: words) }
                if model.unseenRecorders > 0 { UnseenStrip(model: model, live: true) }
            }
        }
        // minHeight 0: content taller than the stage is cut, and never makes the screen taller.
        .frame(minHeight: 0, maxHeight: .infinity)
        .clipped()
    }

    /// `↑ LATEST` at the stage's top right while a card other than the newest is in view; `↑ 2 NEW` in the accent
    /// when cards came meanwhile; *(w15, review of 49b7993, R9)* `↑ LEAVE?` in the accent while an ask he has not
    /// answered waits above the card in view, and one tap lands on it (the feed itself never moves for it). It rides
    /// in the empty right end of the resting card's head (lower under a session line). `feed.latest`: value the count
    /// that came.
    @ViewBuilder
    private var latest: some View {
        if let surfaced = model.surfaced, surfaced != model.newest {
            let asking = model.askAbove != nil
            let fresh = model.missed > 0 || asking
            let sideways = model.settings.cards == .sideways
            let marked = model.feed.first(where: { $0.key == surfaced })?.mark != nil
            Button { model.jumpToLatest() } label: {
                Text(model.latestLabel)
                    .font(Theme.mono(11, .bold))
                    .tracking(0.66)
                    .padding(.horizontal, 12)
                    .frame(height: 30)
                    .foregroundStyle(fresh ? Theme.onAccent : Theme.text)
                    .background(fresh ? Theme.accent : Theme.surface)
                    .overlay(Rectangle().stroke(fresh ? Theme.accent : Theme.ink, lineWidth: 1))
                    .contentShape(Rectangle())
            }
            .buttonStyle(PressDim())
            .accessibilityLabel(asking ? RulesText.askAbove : model.missed > 0 ? "\(model.missed) new" : "Latest")
            .accessibilityValue(String(model.missed))
            .accessibilityIdentifier("feed.latest")
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing)
            .padding(.trailing, 13)
            .padding(.top, sideways || !marked ? 10 : 36)
        }
    }

    private var undoKey: some View {
        Button { model.undoClose() } label: {
            Text("↩ Closed · undo".uppercased())
                .font(Theme.mono(11, .bold))
                .tracking(0.66)
                .padding(.horizontal, 14)
                .frame(height: 34)
                .background(Theme.surface)
                .overlay(Rectangle().stroke(Theme.ink, lineWidth: 1))
                .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .accessibilityLabel("Closed. Undo")
        .accessibilityIdentifier("feed.undo")
    }

    // MARK: center: the mark and the lines of state, behind the listening page

    private var center: some View {
        VStack(spacing: 20) {
            Mark(out: !model.onRecord)
            VStack(spacing: 0) {
                // (w13) It counts the quiet each second only while it can be seen: under a card it waits.
                if backdrop.shows {
                    Ticking { now in stateText(now) }
                } else {
                    stateText(Date())
                }
                HStack(spacing: 0) {
                    Square(fill: model.capturing ? .live : .empty).padding(.trailing, 6)
                    Text(model.inputName.uppercased())
                        .accessibilityIdentifier("input.live")
                        .accessibilityValue(model.inputName)
                    Text(model.capturing ? " LIVE · LINK " : " DOWN · LINK ")
                    LinkValue(state: model.link)
                }
                .frame(height: 20)
                Text(String(format: "$%.3f SO FAR · %d CARDS · %d LINES", model.spend, model.cardCount,
                            model.lines.count))
                    .frame(height: 20)
                // (w13) A recorder the screen does not show is named at the stage's foot instead (`UnseenStrip`): these
                // lines show only on the listening page, so a warning here would hide whenever a card is in view.
                Text(model.problem?.uppercased() ?? " ")
                    .lineLimit(2)
                    .frame(height: 32)
                    .foregroundStyle(Theme.accent)
            }
            .font(Theme.mono(11))
            .tracking(0.66)
            .foregroundStyle(Theme.text2)
            .multilineTextAlignment(.center)
        }
    }

    private func stateText(_ now: Date) -> some View {
        VStack(spacing: 0) {
            Text(stateLine(now))
                .frame(height: 20)
            // (w12) When this session began on the phone, so two sessions never pass as one; (w13) in 0.8 also in the
            // Menu's header, where End is (spec 94c09bd).
            Text(model.began.map { AppModel.since($0, now: now) } ?? " ")
                .frame(height: 20)
                .accessibilityValue(model.began.map { Clock.stamp($0) } ?? "")
                .accessibilityIdentifier("session.since")
        }
        .font(Theme.mono(13, .semibold))
        .tracking(0.78)
        .foregroundStyle(model.onRecord ? Theme.text : Theme.ink)
    }

    private func stateLine(_ now: Date) -> String {
        if model.ending { return "ENDING · SENDING THE REST" }
        if !model.onRecord {
            guard let since = model.offSince else { return "OFF THE RECORD" }
            return "OFF THE RECORD · \(Clock.duration(now.timeIntervalSince(since)))"
        }
        switch model.link {
        case .reconnecting: return "HOLDING ON THE PHONE · NOTHING LOST"
        case .offline: return "CONNECTING"
        case .live:
            if !model.capturing { return model.problem == nil ? "STARTING THE INPUT" : "INPUT UNAVAILABLE" }
            let since = model.lastCardAt ?? model.startedAt ?? now
            return "LISTENING · QUIET \(Clock.duration(now.timeIntervalSince(since)))"
        }
    }

    // MARK: under the feed: CHAT, HIGHLIGHT, MY CARD

    /// The band under the feed, one row 8 pt apart: CHAT, which opens the page of the card in view (on the listening
    /// page, a page of its own) and is off off the record; *(w22)* HIGHLIGHT (`HighlightKey`); and W14 Leave's key at
    /// the right end, which reads MY CARD, 112 x 42. Its height never changes.
    private var controls: some View {
        HStack(spacing: 8) {
            Button { model.openChat() } label: { Text("Chat") }   // (w22) opened to type: the keyboard comes up
                .buttonStyle(FlatButtonStyle(height: 42))
                .opacity(model.onRecord ? 1 : 0.45)
                .disabled(!model.onRecord)
                .onGeometryChange(for: CGRect.self) { $0.frame(in: .named(FeedFrames.space)) } action: {
                    frames.chat = $0
                }
                .accessibilityIdentifier("chat.open")
                .frame(maxWidth: .infinity)
            HighlightKey(model: model)                            // (w22)
                .frame(maxWidth: .infinity)
            // (w14) W14 Leave's key: his QR contact card at a goodbye, one-handed (spec ca404a8). It works off the
            // record, when the keys beside it are dim; (w13) the Menu's sheet covers it with the rest of the screen.
            Button { model.openLeave() } label: {
                HStack(spacing: 7) {
                    Image(systemName: "qrcode").font(.system(size: 15, weight: .semibold))
                    Text(Self.contactWords).font(Theme.mono(12, .bold)).minimumScaleFactor(0.85)
                }
            }
            .buttonStyle(FlatButtonStyle(height: 42))
            .frame(width: Self.contactWidth)
            .accessibilityElement(children: .ignore)
            .accessibilityAddTraits(.isButton)
            .accessibilityLabel(LeaveSheet.key)
            .accessibilityHint(LeaveSheet.hint)
            #if DEBUG
            .accessibilityValue("\(model.cardsLeftWaiting)")   // (w13 My Card) cards left not yet answered
            #endif
            .accessibilityIdentifier("leave.open")
        }
        .padding(.horizontal, 12)
        .padding(.top, 9)
        .padding(.bottom, 10)
        .frame(height: Self.controlsHeight)
        .overlay(alignment: .top) { Rectangle().fill(Theme.edge).frame(height: 1) }
    }

    // MARK: a card's page

    /// The page over the whole screen. It grows out of the card's frame in about 0.26 s, a white edge marking the
    /// frame as it grows, and runs back into it on CLOSE; under Reduce Motion and FAMILIAR_STILL it is there at once.
    /// It takes the space it is given, never `bounds`' size: `bounds` is measured from the same ZStack, so a fixed
    /// height would hold the ZStack at it when the keyboard comes up and the root would centre it, pushing the bar
    /// off the top. With the keyboard up the page is shorter: the bar stays, the box sits on the keyboard.
    private func page(_ key: String) -> some View {
        let frame = zoom ?? bounds
        #if DEBUG
        let _ = (FeedCount.closePage = { shrink() })
        #endif
        return CardPage(key: key == AppModel.newChat ? nil : key, model: model, close: shrink)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .mask(alignment: .topLeading) {
                Rectangle().frame(width: frame.width, height: frame.height).offset(x: frame.minX, y: frame.minY)
            }
            .overlay(alignment: .topLeading) {
                if let zoom {
                    Rectangle().stroke(Color.white, lineWidth: 1)
                        .frame(width: zoom.width, height: zoom.height)
                        .offset(x: zoom.minX, y: zoom.minY)
                        .allowsHitTesting(false)
                }
            }
            // Nothing under the page can be touched while it grows or shrinks.
            .background(Color.black.opacity(0.001))
    }

    private var instant: Bool { still || reduceMotion }

    private func grow(_ key: String) {
        let from = key == AppModel.newChat ? frames.chat : frames.cards[key]
        shown = key
        guard !instant, let from, bounds.width > 0 else {
            zoom = nil
            return
        }
        zoom = from
        Task { @MainActor in
            withAnimation(.easeOut(duration: 0.26)) { zoom = bounds } completion: {
                zoom = nil
                #if DEBUG
                FeedCount.settled = CACurrentMediaTime()
                #endif
                // (the Merge Captain's verification of ab32a745) A key that closed the page while it opened (the record
                // key asking in the band, a notification's tap) left it drawn with no page: it goes now.
                if model.page == nil { shown = nil }
            }
        }
    }

    /// CLOSE: the page runs back into the card in view (the card he opened: nothing in the feed moved meanwhile).
    private func shrink() {
        let key = model.page
        let to = key.flatMap { frames.cards[$0] }
        guard !instant, let to, bounds.width > 0 else {
            model.closePage()
            shown = nil
            zoom = nil
            return
        }
        zoom = bounds
        withAnimation(.easeIn(duration: 0.22)) { zoom = to } completion: {
            model.closePage()
            shown = nil
            zoom = nil
            #if DEBUG
            FeedCount.settled = CACurrentMediaTime()
            #endif
        }
    }
}

/// (w13) Where each card in the feed was last drawn, in the live screen's space: the page grows out of it. A plain
/// reference, so a scroll that moves every card redraws nothing.
@MainActor
final class FeedFrames {
    static let space = "live"
    /// *(d3, F1)* Vertical: each card's frame in the feed's column (`FeedView.column`), which changes only when the rows
    /// before it change, and where the column lies in the live screen's space now, which changes with every frame of
    /// the scroll: one report a frame in place of one a card (the column is a plain stack: every card is laid out).
    var column: [String: CGRect] = [:]
    var origin: CGPoint = .zero
    /// Sideways: each page's card reports its frame on the screen itself (the pages are lazy: only a few are drawn).
    var live: [String: CGRect] = [:]
    var sideways = false
    var chat: CGRect?

    /// Where each card was last drawn in the live screen's space, by key.
    var cards: Cards { Cards(frames: self) }

    @MainActor
    struct Cards {
        let frames: FeedFrames

        subscript(key: String) -> CGRect? {
            if frames.sideways { return frames.live[key] }
            return frames.column[key]?.offsetBy(dx: frames.origin.x, dy: frames.origin.y)
        }

        /// Every card drawn, with its frame.
        var all: [(key: String, frame: CGRect)] {
            (frames.sideways ? Array(frames.live.keys) : Array(frames.column.keys)).compactMap { key in
                self[key].map { (key, $0) }
            }
        }
    }
}

/// *(d3, F5)* The mark and the lines of state behind the feed (`LiveView.center`), and whatever else draws behind the
/// listening page: shown while the listening page is in view. Atin, day two: "whenever I scroll all the cards down,
/// it'd be nice if that kind of backdrop pattern that says listening appears a little bit quicker". It followed the
/// card in view, which changes only when the scroll comes to rest; it now follows the scroll itself, and changes only
/// as the cards cross the edge, so the scroll's frames redraw nothing.
@MainActor
@Observable
final class Backdrop {
    /// Vertical: the newest card's top is below the mark and its lines, so they show whole and no card's edge cuts
    /// through them (rule 1). Sideways: more than half the listening page is on the screen.
    var shows: Bool
    /// The height of the mark and its lines, centred on the stage (0 until laid out: then the stage's middle counts).
    @ObservationIgnored var height: CGFloat = 0

    init(shows: Bool = true) {
        self.shows = shows
    }

    /// From the feed's scroll geometry. The stage is the scroll view: its container and the 8 pt inset over the
    /// column. The listening page is the container less the gap, so the newest card's top lies the stage's height
    /// less the offset from the stage's top.
    func shows(_ geo: ScrollGeometry, sideways: Bool) -> Bool {
        if sideways {
            return geo.contentOffset.x + geo.contentInsets.leading < geo.containerSize.width / 2
        }
        let stage = geo.containerSize.height + geo.contentInsets.top
        let offset = geo.contentOffset.y + geo.contentInsets.top
        return stage - offset >= (stage + height) / 2
    }
}

/// *(d3, F1)* The cards whole on screen now, by key: a reference, so a card coming into view or leaving it redraws
/// nothing (as state, each one drew the whole feed again in the middle of a fling).
@MainActor
final class FeedWhole {
    var keys: Set<String> = []
}

/// *(d3, F1)* What a row of the vertical column reports to the feed that holds it: the card in view's place in the
/// column (Feed Anchor), the end of that watch, and the day's first card's height (the room under it). A reference the
/// feed binds to itself as it draws, so a row stays equal from one drawing to the next.
@MainActor
final class FeedLink {
    var hold: @MainActor (String, CGFloat) -> Void = { _, _ in }
    var forget: @MainActor (String) -> Void = { _ in }
    var oldest: @MainActor (CGFloat) -> Void = { _ in }
}

/// *(d3, F1)* A row of the vertical column: the card (`FeedView.cell`), the fill under it, and the watches on the card
/// in view and on the day's first card. Equal while its card and its part are, so SwiftUI leaves it as it is when the
/// feed is drawn again for another row's sake.
struct FeedRow: View, Equatable {
    let entry: FeedEntry
    /// The card in view: Feed Anchor watches its place in the column.
    let held: Bool
    /// The day's first card (the last row): its height makes the room under it, and no gap is filled under it.
    let oldest: Bool
    let model: AppModel
    let frames: FeedFrames
    let whole: FeedWhole
    let link: FeedLink

    nonisolated static func == (a: FeedRow, b: FeedRow) -> Bool {
        a.entry == b.entry && a.held == b.held && a.oldest == b.oldest && a.model === b.model
            && a.frames === b.frames && a.whole === b.whole && a.link === b.link
    }

    var body: some View {
        FeedView.cell(entry, sideways: false, model: model, frames: frames, whole: whole)
            // Rule 1: the mark and the listening lines behind the feed never show between two cards (the prototype's
            // `.stack` background): each row, and the gap under it, is filled.
            .background(alignment: .top) {
                Theme.surface.padding(.bottom, oldest ? 0 : -FeedView.gap)
            }
            // Only the day's first card's row is measured: the room under it needs its height.
            .background {
                if oldest {
                    Color.clear.onGeometryChange(for: CGFloat.self) { $0.size.height } action: { link.oldest($0) }
                }
            }
            // (w13) Feed Anchor: only the card in view's row is watched, in the column's coordinates. (FA1) When the
            // watch ends, its place goes with it: the next watch starts from its own first report.
            .background {
                if held {
                    let key = entry.key
                    Color.clear.onGeometryChange(for: CGFloat.self) {
                        $0.frame(in: .named(FeedView.column)).minY
                    } action: { top in
                        link.hold(key, top)
                    }
                    .onDisappear { link.forget(key) }
                }
            }
    }
}

#if DEBUG
/// (d3, Feed Speed) What `W13CostProbes` counts while it scrolls the feed and opens a page: the feed's and the cards'
/// body evaluations, the cards' frame reports, and when a page last finished growing or shrinking (Core Animation's
/// clock). Debug builds only; nothing in the app reads them.
@MainActor
enum FeedCount {
    static var feedBodies = 0
    static var cardBodies = 0
    static var cardFrames = 0
    static var settled: CFTimeInterval = 0
    /// The live screen's body evaluations, and the backdrop's changes with where it went last.
    static var liveBodies = 0
    static var backdropFlips = 0
    static var backdropShows = false
    /// The open page's CLOSE, as its key calls it: a probe closes the page with no accessibility tree built.
    static var closePage: (@MainActor () -> Void)?
}
#endif

/// (w13) The top line, 40 pt: the Menu key at the left, the thinking mark (STOP in its place while a line is said)
/// beside it, *(w16, F64)* the round trip (`TripReadout`), the recording key in the middle of the screen, and one word
/// and *(w16, F65)* this session's recording time at the right. Nothing in it moves. Off the record (w7) the band is
/// stripes, the keys sit on black with a white edge, the round trip is not drawn, and the right reads PAUSED on a
/// black plate. `record.state` carries `on` or `off`; `record.time` this session's recorded seconds.
struct StateBand: View {
    let model: AppModel
    @Environment(\.colorSchemeContrast) private var contrast

    static let height: CGFloat = 40

    /// (w13) Only what needs the clock follows it: the thinking mark while a request is in flight, and *(w16, F64)* the
    /// round trip once, when its reading goes old. The whole band was one 1 s timeline: on the phone's screen, while any timeline is up, each frame of
    /// any SwiftUI animation (the recording key's flash never stops) updates the whole screen, and with the day's cards
    /// on it that took the main thread whole at 300 cards (W13 Feed's review, F5; `W13CostProbes`).
    var body: some View {
        let on = model.onRecord
        HStack(spacing: 8) {
            MenuKey(model: model)
            HStack(spacing: Self.tripGap) {
                // The thinking mark's place: STOP takes it while a line is said. Off the record nothing is asked and
                // nothing is said: neither shows.
                ZStack(alignment: .leading) {
                    if on {
                        thinking.opacity(model.speechOn ? 0 : 1)
                        StopKey(model: model)
                    }
                }
                .frame(width: Self.stopWidth, height: 28, alignment: .leading)
                // (w16, F64) The round trip's place, 122 to 172: off the record it stays, empty.
                ZStack { if on { TripReadout(model: model) } }
                    .frame(width: TripReadout.width, height: 28)
            }
            Spacer(minLength: 0)
            word
            sessionTime(paused: !on)
        }
        // The Menu key's 44 pt of touch hold its 40 pt key 12 pt from the edge.
        .padding(.leading, 10)
        .padding(.trailing, 12)
        .frame(height: Self.height)
        .overlay { RecordToggle(model: model) }
        .foregroundStyle(Theme.text)
        .background { if on { Theme.surface } else { PausedBackdrop() } }
        .overlay(alignment: .bottom) { if on { Rectangle().fill(Theme.edge).frame(height: 1) } }
    }

    /// (w13) The thinking mark follows the clock only while a request is in flight, so one the server never finishes
    /// still stops after `ListenerRequest.abandonAfter`; any other time it changes with the model alone.
    @ViewBuilder
    private var thinking: some View {
        if model.thinking(at: Date()) {
            Ticking { now in ThinkingMark(thinking: model.thinking(at: now)) }
        } else {
            ThinkingMark(thinking: false)
        }
    }

    /// (w13) STOP's place (the thinking mark's when nothing is said): 62 to 118 pt. *(w16, F64)* It was 86, with the
    /// word THINKING; the round trip takes the room, `tripGap` after it.
    static let stopWidth: CGFloat = 56
    static let tripGap: CGFloat = 4

    /// *(w16, F65)* This session's time on the record, from the engine's count (once a second at most while
    /// recording). It does not turn at midnight. No timeline: see `body`.
    private func sessionTime(paused: Bool) -> some View {
        RecordedTime(seconds: model.recorded.session, paused: paused)
    }

    /// RECORDING; in the accent, the first that holds: NOT HEARING, HOLDING, CONNECTING; ENDING while it ends; PAUSED
    /// on a black plate off the record.
    @ViewBuilder
    private var word: some View {
        let on = model.onRecord
        let (text, hot) = Self.word(model)
        Text(text)
            .font(Theme.mono(12, .bold))
            .tracking(0.8)
            .lineLimit(1)
            .minimumScaleFactor(0.8)
            .foregroundStyle(!on ? Color.white : hot ? Theme.accent : Theme.text)
            .onBlack(high: contrast == .increased, shown: !on)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(Self.spoken(model))
            .accessibilityValue(on ? "on" : "off")
            .accessibilityIdentifier("record.state")
    }

    /// `record.state`'s label: *(w16)* `On the record, the server 12 seconds behind` while the word says so.
    static func spoken(_ model: AppModel) -> String {
        guard model.onRecord else { return "Off the record" }
        guard model.capturing else { return "On the record, not hearing" }
        if let behind = behindShown(model) {
            return "On the record, the server \(behind) second\(behind == 1 ? "" : "s") behind"
        }
        return "On the record"
    }

    /// *(w16)* The seconds the server is behind, while the state line says so: a live link, shown from 5 s and held
    /// until it is caught up (`AppModel.behindShown`); nil otherwise.
    static func behindShown(_ model: AppModel) -> Int? {
        model.link == .live && model.behindShown ? model.behind : nil
    }

    static func word(_ model: AppModel) -> (String, Bool) {
        if model.ending { return ("ENDING", true) }
        if !model.onRecord { return ("PAUSED", false) }
        if !model.capturing { return ("NOT HEARING", true) }
        switch model.link {
        case .reconnecting: return ("HOLDING", true)
        case .offline: return ("CONNECTING", true)
        case .live:
            // (w16) The server is behind what the phone recorded (a slow link catching up): how far, in the accent.
            if let behind = behindShown(model) { return (behindWord(behind), true) }
            return ("RECORDING", false)
        }
    }

    /// *(w16)* `12 S BEHIND` under a minute, `1:17 BEHIND` under ten, then whole minutes, `10 M BEHIND`: never wider
    /// than NOT HEARING (11 characters), so the word never shrinks.
    static func behindWord(_ seconds: Int) -> String {
        if seconds < 60 { return "\(seconds) S BEHIND" }
        if seconds < 600 { return String(format: "%d:%02d BEHIND", seconds / 60, seconds % 60) }
        return "\(seconds / 60) M BEHIND"
    }
}

/// (w13) The Menu key: the three-line mark in a key of 40 x 28. A tap opens the Menu's sheet over the whole screen,
/// which covers the key (✕ CLOSE takes its place); filled white while the sheet shows over any of it, and a tap then
/// closes it. `menu.open`: value `open` or `closed`.
struct MenuKey: View {
    let model: AppModel
    var open: Bool? = nil
    var action: (() -> Void)? = nil

    var body: some View {
        let isOpen = open ?? (model.drawer != nil)
        let paused = !model.onRecord && model.screen == .live
        Button {
            if isOpen {
                if let action { action() } else { model.closeMenu() }
            } else if Date().timeIntervalSince(model.menuClosedAt) < SheetMotion.closeGuard {
                // The second tap of a double tap on ✕ CLOSE, which this key replaces in the same place (the live
                // screen's and the start screen's).
                feedLog.notice("menu open ignored: inside the close's guard")
            } else if let action {
                action()
            } else {
                model.drawer = .menu
            }
        } label: {
            Image(systemName: "line.3.horizontal")
                .font(.system(size: 15, weight: .semibold))
                .frame(width: 40, height: 28)
                .foregroundStyle(isOpen ? Theme.invFg : paused ? Color.white : Theme.text)
                .background(isOpen ? Theme.invBg : paused ? Color.black : Theme.chip)
                .overlay(Rectangle().stroke(isOpen ? Theme.invBg : paused ? Color.white : Theme.edge, lineWidth: 1))
                .frame(width: 44, height: 40)
                .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .accessibilityLabel("Menu")
        .accessibilityValue(isOpen ? "open" : "closed")
        .accessibilityIdentifier("menu.open")
    }
}

/// (w13) The recording key, centred on the screen: a red circle of 12 pt flashing on a 1.2 s cycle (steady under
/// Reduce Motion and FAMILIAR_STILL); off the record, the still pause mark on black with a white edge. The whole
/// band's height can be tapped. `record.toggle`: label `Recording` or `Paused`, value `on` or `off`.
struct RecordToggle: View {
    let model: AppModel
    /// The height of what can be tapped: the top line's 40, or a card page's bar, 56.
    var height: CGFloat = StateBand.height
    @Environment(\.still) private var still
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        let on = model.onRecord
        Button { model.toggleRecord() } label: {
            ZStack {
                if on {
                    dot
                } else {
                    PauseMark()
                }
            }
            .frame(width: 44, height: 28)
            .background(on ? Color.clear : Color.black)
            .overlay(Rectangle().stroke(on ? Theme.edge : Color.white, lineWidth: 1))
            // The touch area is the band's whole height and 14 pt past the key on each side (W12 Settings, Dec 3: "one
            // tap stops it" is a public promise); the STOP place ends 33 pt to its left.
            .frame(width: 72, height: height)
            .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(on ? "Recording" : "Paused")
        .accessibilityValue(on ? "on" : "off")
        .accessibilityAddTraits(.isButton)
        .accessibilityIdentifier("record.toggle")
    }

    @ViewBuilder
    private var dot: some View {
        if still || reduceMotion {
            Circle().fill(Theme.recording).frame(width: 12, height: 12)
                .shadow(color: Theme.recording.opacity(0.7), radius: 3)
        } else {
            // (w13) In Core Animation (`FlashingDot`), no longer a SwiftUI phase animation.
            FlashingDot(color: UIColor(Theme.recording)).frame(width: 12, height: 12)
        }
    }
}

/// (w13) The recording key's red dot, flashing on a 1.2 s cycle in Core Animation: on for 0.5 s, a 0.1 s fade, off for
/// 0.5 s, a 0.1 s return. Drawn by the render server, so its frames cost the app nothing: as a SwiftUI animation each
/// frame of each fade was an update of the whole screen, and with the day's cards on it that was most of the main
/// thread (about 0.35 s a second at 300 cards; W13 Feed's review, F5, `W13CostProbes`).
struct FlashingDot: UIViewRepresentable {
    let color: UIColor

    func makeUIView(context: Context) -> Dot { Dot(color: color) }

    func updateUIView(_ view: Dot, context: Context) {}

    final class Dot: UIView {
        init(color: UIColor) {
            super.init(frame: .zero)
            isUserInteractionEnabled = false
            backgroundColor = color
            layer.shadowColor = color.cgColor
            layer.shadowOpacity = 0.7
            layer.shadowRadius = 3
            layer.shadowOffset = .zero
        }

        required init?(coder: NSCoder) { nil }

        override func layoutSubviews() {
            super.layoutSubviews()
            layer.cornerRadius = bounds.width / 2
        }

        /// The flash starts once the dot is in a window, and again after anything took it off (kept through the app's
        /// time in the background).
        override func didMoveToWindow() {
            super.didMoveToWindow()
            guard window != nil, layer.animation(forKey: "flash") == nil else { return }
            let flash = CAKeyframeAnimation(keyPath: "opacity")
            flash.values = [1.0, 1.0, 0.1, 0.1, 1.0]
            flash.keyTimes = [0, 0.5 / 1.2, 0.6 / 1.2, 1.1 / 1.2, 1].map { NSNumber(value: $0) }
            flash.duration = 1.2
            flash.repeatCount = .infinity
            flash.isRemovedOnCompletion = false
            layer.add(flash, forKey: "flash")
        }
    }
}

/// *(d3, F2)* The feed in the stage: it takes the size the stage proposes, and a sizing pass of the live screen gets
/// that size back without asking the feed. A scroll view sizes itself from its content, and the vertical column is a
/// plain stack (every row laid out, `FeedView.stack`), so each layout of the live screen measured the day's every card
/// again: a page opening, its CLOSE, the bands changing, about 100 to 300 ms of the main thread at day two's 400 cards
/// before the page could move (`W13CostProbes`). A proposal with a side unspecified (never the stage's) is measured.
struct FeedFill: Layout {
    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        if let width = proposal.width, let height = proposal.height { return CGSize(width: width, height: height) }
        return subviews.first?.sizeThatFits(proposal) ?? .zero
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        subviews.first?.place(at: bounds.origin, proposal: ProposedViewSize(bounds.size))
    }
}

/// (w13) The feed: the listening page, one stage high, then every card of the day he has not closed, the newest
/// first, each at full size 12 pt from each side and 8 pt apart. Vertical, it rests only with a card's top 8 pt under
/// the stage's top (or on the listening page); sideways, one card to a page, the listening page first. The card in
/// view is `model.surfaced`: the feed moves to it when the model moves it (a card arriving, a close, LATEST) and tells
/// the model when it comes to rest by his hand. `feed`: value the id of the card in view, `listening` on the
/// listening page.
struct FeedView: View, Equatable {
    let model: AppModel
    let frames: FeedFrames
    /// *(d3, F5)* Whether the listening page is in view, for the mark and the lines behind the feed.
    let backdrop: Backdrop
    @State private var position: ScrollPosition
    /// The cards whole on screen now. *(d3, F1)* A reference: a card coming into view or leaving it redraws nothing.
    @State private var whole = FeedWhole()
    @State private var phase: ScrollPhase = .idle
    /// He touched the feed since it last rested: only then does its rest name the card in view. A rest it comes to by
    /// itself (the model's scroll, or a card leaving under its anchor) leaves the model's choice standing.
    @State private var byHand = false
    /// The height of the day's first card's row (the oldest, last in the column): the room under it is what lets it
    /// rest at the top.
    @State private var oldestHeight: CGFloat = 0
    /// Where the scroll went since it last rested, for the feed log, and *(d3, F1)* how far the feed is from its start
    /// (the listening page) along its direction: a reference, so a frame of the scroll redraws nothing (it was state,
    /// and every frame of a fling drew the whole feed again).
    @State private var travel = FeedTravel()
    /// (w13) Feed Anchor: where the card in view's top was last laid out in the column (a reference, as `travel`).
    @State private var anchor = FeedAnchor()
    /// *(d3, F1)* What the vertical column's rows report back (`FeedRow`).
    @State private var link = FeedLink()
    @Environment(\.still) private var still
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    static let listening = "listening"
    static let gap: CGFloat = 8
    /// (w13) The vertical column's own coordinates: a row's place there changes only when the rows above it change,
    /// never with the scroll.
    static let column = "feed.column"

    init(model: AppModel, frames: FeedFrames, backdrop: Backdrop = Backdrop()) {
        self.model = model
        self.frames = frames
        self.backdrop = backdrop
        // Drawn again (after a page), it opens where it was: on the card in view.
        _position = State(initialValue: ScrollPosition(id: model.surfaced ?? Self.listening, anchor: .top))
    }

    /// *(d3, F2)* What it draws comes from the model it observes, its own state and the environment, never from the
    /// live screen: while its references are the same, a body of the live screen (a page's every step: open, grow,
    /// settle, CLOSE, gone) leaves the feed's alone. Before, each ran the feed's too, four to an open and three to a
    /// close, with its 400 rows.
    nonisolated static func == (a: FeedView, b: FeedView) -> Bool {
        a.model === b.model && a.frames === b.frames && a.backdrop === b.backdrop
    }

    var body: some View {
        #if DEBUG
        let _ = FeedCount.feedBodies += 1
        #endif
        let sideways = model.settings.cards == .sideways
        // (d3, F1) The day's cards once per drawing (`feed` builds the list anew on every read).
        let entries = model.feed
        let _ = (frames.sideways = sideways)
        Group {
            if sideways { pages(entries) } else { stack(entries) }
        }
        .scrollIndicators(.hidden)
        .scrollPosition($position, anchor: .top)
        .onScrollPhaseChange { old, new, context in
            // The velocity as the scroll view gives it, along the feed's direction (0 when it has none).
            let v = sideways ? context.velocity?.dx ?? 0 : context.velocity?.dy ?? 0
            feedLog.notice("phase \(String(describing: old), privacy: .public) to \(String(describing: new), privacy: .public), by hand \(byHand), at \(position.viewID(type: String.self) ?? "-", privacy: .public); \(travel.line, privacy: .public), moving \(String(format: "%.2f", v), privacy: .public)")
            if new == .idle { travel.rest() }
            phase = new
            if new == .interacting { byHand = true }
            if new == .idle {
                if byHand { rested() }
                byHand = false
            }
        }
        .onScrollGeometryChange(for: FeedTravel.Place.self) { geo in
            FeedTravel.Place(geo, sideways: sideways)
        } action: { _, new in
            travel.note(new)
        }
        // (d3, F5) The mark and the lines behind the feed show as soon as the cards have moved off them, not only
        // once the scroll has come to rest on the listening page: a value that changes only at that edge, so the
        // scroll's frames redraw nothing.
        .onScrollGeometryChange(for: Bool.self) { geo in
            backdrop.shows(geo, sideways: sideways)
        } action: { _, shows in
            backdrop.shows = shows
            #if DEBUG
            FeedCount.backdropFlips += 1
            FeedCount.backdropShows = shows
            #endif
        }
        .task {
            // The feed is not drawn under a page: back from one it is made anew, and the starting position by id is not
            // honoured before the column has its size. Rule 12: CLOSE returns to the same card in view, in its place.
            await Task.yield()
            let id = model.surfaced ?? Self.listening
            if position.viewID(type: String.self) != id {
                feedLog.notice("appeared at \(position.viewID(type: String.self) ?? "-", privacy: .public); to \(id, privacy: .public)")
                position.scrollTo(id: id, anchor: .top)
            }
        }
        .onChange(of: model.surfaced) { _, target in follow(target) }
        .onChange(of: entries.map(\.key)) { old, new in
            // A card left (✕): the scroll was anchored to it, and with its anchor gone the scroll view falls back to
            // the top, the listening page. The feed is put on the card the model chose (rule 11) at once, and the
            // touch that did it (a tap on ✕, which the scroll view counts as interacting) names nothing at its rest.
            guard new.count < old.count else { return }
            // (F60, J2) A card that left by itself (a pending card whose gate came to nothing) takes no drag or fling
            // from him: the scroll stays his, and its rest names the card on screen.
            if Self.keepsHisScroll(gone: Set(old).subtracting(new), phase: phase, byItself: model.leftByItself) {
                feedLog.notice("left by itself in \(String(describing: phase), privacy: .public); the scroll stays his")
                return
            }
            feedLog.notice("left; to \(model.surfaced ?? "listening", privacy: .public) from \(position.viewID(type: String.self) ?? "-", privacy: .public) in \(String(describing: phase), privacy: .public)")
            byHand = false
            position.scrollTo(id: model.surfaced ?? Self.listening, anchor: .top)
        }
        .onChange(of: sideways) { _, now in
            // (FA1) The other direction is drawn anew: no place kept from before counts, and back in the column the
            // card in view is put at its rest by its first report (the scroll position still names it, so a scroll
            // to it by id does nothing).
            anchor.forget()
            anchor.reaim = !now && model.surfaced != nil
            follow(model.surfaced, animated: false)
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Feed")
        .accessibilityValue(model.surfaced ?? Self.listening)
        // *(d3, F2)* A modifier of its own, so only it follows a page, the Menu or MY CARD: read in this body, a page
        // opening or closing drew the feed's every row again, about a third of a second at day two's 400 cards before
        // the page could start to grow (`W13CostProbes`).
        .modifier(Covered(model: model, whole: whole))
    }

    /// *(d3, F2)* What the feed does for what covers it: back from a page or the Menu's sheet, the cards whole on screen
    /// are seen; and under a page or MY CARD the scroll view stays (it keeps its place) but is no element of the screen:
    /// a hidden container backed by a scroll view still answers to its identifier.
    private struct Covered: ViewModifier {
        let model: AppModel
        let whole: FeedWhole

        func body(content: Content) -> some View {
            content
                .onChange(of: model.drawer == nil && model.page == nil) { _, clear in
                    if clear { for key in whole.keys { model.seen(key) } }
                }
                .accessibilityIdentifier(model.page == nil && !model.leave.isOpen ? "feed" : "")
        }
    }

    /// Vertical: one column; each card is a place to rest, its top 8 pt under the stage's top. Room under the day's
    /// first card lets it rest at the top like any other, and no more: the content ends with that card at its rest, so
    /// a pull past it runs into the end and springs back (Atin, Dec 3: "they should be on the page and they should
    /// bounce"; a stage of room let the last card leave the screen).
    /// *(d3, F1)* A plain stack still (every row laid out, so every rest and anchor rule holds at any height; a lazy
    /// one put a card arriving above at an estimated place and broke Feed Anchor), but nothing in a row follows the
    /// scroll: each card reports its frame in the column, which changes only when the rows above it change, and the
    /// column reports its own place on the screen once a frame. At day two's 400 cards each frame of a fling had
    /// 400 frame reports in it (`W13CostProbes`). *(d3, F1)* Each row is its own view, equal while its card and its
    /// part (the card in view, the day's first card) are: a rest, a card read or one arriving draws again only the rows
    /// that changed, where every one of the day's rows was made again (a third of a second at 400 cards).
    private func stack(_ entries: [FeedEntry]) -> some View {
        let oldest = entries.last?.key
        let oldestHeight = oldestHeight
        let held = model.surfaced
        let link = bind()
        return ScrollView(.vertical) {
            VStack(spacing: 0) {
                VStack(spacing: Self.gap) {
                    Color.clear
                        .containerRelativeFrame(.vertical) { height, _ in max(0, height - Self.gap) }
                        .id(Self.listening)
                    ForEach(entries) { entry in
                        FeedRow(entry: entry, held: entry.key == held, oldest: entry.key == oldest, model: model,
                                frames: frames, whole: whole, link: link).equatable().id(entry.key)
                    }
                }
                .scrollTargetLayout()
                // The container's height here is the stage's less the 8 pt over the column (the listening page above
                // is that less the gap under it): room and the last row fill it, so the feed ends with that row at
                // its rest.
                Color.clear.containerRelativeFrame(.vertical) { height, _ in
                    oldest == nil ? 0 : max(0, height - oldestHeight)
                }
            }
            .coordinateSpace(.named(Self.column))
            // (d3, F1) The column's place on the screen: the one frame report a frame of the scroll makes.
            .onGeometryChange(for: CGPoint.self) { $0.frame(in: .named(FeedFrames.space)).origin } action: {
                frames.origin = $0
            }
            .padding(.horizontal, 12)
        }
        .safeAreaPadding(.top, Self.gap)
        // View-aligned: a flick comes to rest on the row top nearest where it would; at an end the scroll view runs
        // into it and springs back. A behaviour of our own (rounding to the measured row tops, leaving a flick past
        // an end alone) bounced at both ends too, but kept the main thread at about 20 ms a second at rest with 300
        // cards (W13CostProbes, Dec 3), so the built-in one stays.
        .scrollTargetBehavior(.viewAligned(limitBehavior: .never))
    }

    /// Sideways: one card to a page, at its top; the listening page first.
    private func pages(_ entries: [FeedEntry]) -> some View {
        ScrollView(.horizontal) {
            LazyHStack(spacing: 0) {
                Color.clear.containerRelativeFrame([.horizontal, .vertical]).id(Self.listening)
                ForEach(entries) { entry in
                    row(entry)
                        .padding(.horizontal, 12)
                        .padding(.top, Self.gap)
                        .frame(maxHeight: .infinity, alignment: .top)
                        .containerRelativeFrame([.horizontal, .vertical])
                        .background(Theme.field)
                        .id(entry.key)
                }
            }
            .scrollTargetLayout()
        }
        .scrollTargetBehavior(.paging)
    }

    /// A card, with the line between two sessions over the newest card of the one that ended (a page, sideways).
    private func row(_ entry: FeedEntry) -> some View {
        Self.cell(entry, sideways: true, model: model, frames: frames, whole: whole)
    }

    /// A card with what it reports: its frame, and whether it is whole on screen. *(d3, F1)* In the vertical column its
    /// frame in the column's space, which changes when the rows above change, not with the scroll; sideways (lazy
    /// pages, a few drawn) its frame on the screen.
    static func cell(_ entry: FeedEntry, sideways: Bool, model: AppModel, frames: FeedFrames,
                     whole: FeedWhole) -> some View {
        VStack(spacing: gap) {
            if let mark = entry.mark {
                SessionMark(text: mark)
            }
            FeedCard(entry: entry, model: model)
                .onGeometryChange(for: CGRect.self) {
                    $0.frame(in: .named(sideways ? FeedFrames.space : column))
                } action: {
                    if sideways { frames.live[entry.key] = $0 } else { frames.column[entry.key] = $0 }
                    #if DEBUG
                    FeedCount.cardFrames += 1
                    #endif
                }
                .onScrollVisibilityChange(threshold: 0.98) { visible in
                    if visible {
                        whole.keys.insert(entry.key)
                        if model.drawer == nil, model.page == nil { model.seen(entry.key) }
                    } else {
                        whole.keys.remove(entry.key)
                    }
                }
        }
    }

    /// *(d3, F1)* The rows' reports, bound to this drawing of the feed (its state and its scroll). The closures hold
    /// the feed's reference objects and bindings to its state, never the feed itself: `link` is the feed's own state, so
    /// a closure holding the feed would hold `link`, and every feed let go (at End, at a new session) would stay alive
    /// with its frames (Astra, train 89; `D3FeedProbes.testAFeedLetGoIsReleased`).
    private func bind() -> FeedLink {
        let anchor = anchor, travel = travel, model = model
        let phase = $phase, byHand = $byHand, position = $position, oldestHeight = $oldestHeight
        link.hold = { key, top in
            Self.hold(key, at: top, anchor: anchor, travel: travel, model: model, phase: phase.wrappedValue,
                      byHand: byHand.wrappedValue, position: position)
        }
        link.forget = { key in anchor.forget(key) }
        link.oldest = { height in
            if oldestHeight.wrappedValue != height { oldestHeight.wrappedValue = height }
        }
        return link
    }

    /// The feed came to rest: by his hand, it names the card in view.
    private func rested() {
        guard let id = position.viewID(type: String.self) else { return }
        // At a card's rest the listening page's bottom edge lies on the stage's top, where the anchor is, and a touch
        // that never moved the feed (a tap on ✕) can name it: the listening page is in view only at the feed's start.
        if id == Self.listening, travel.offset > Self.gap * 2 {
            feedLog.notice("rest at \(Int(travel.offset)) pt names the listening page; kept \(model.surfaced ?? "listening", privacy: .public)")
            return
        }
        model.feedRested(id == Self.listening ? nil : id)
    }

    /// The model moved the card in view: the feed goes there, in 0.2 s (at once from the listening page, under Reduce
    /// Motion and FAMILIAR_STILL). A drag in progress is not taken from him.
    private func follow(_ target: String?, animated: Bool = true) {
        let id = target ?? Self.listening
        guard position.viewID(type: String.self) != id else { return }
        guard phase == .idle || phase == .animating else { return }
        if animated, !still, !reduceMotion, position.viewID(type: String.self) != Self.listening {
            withAnimation(.easeOut(duration: 0.2)) { position.scrollTo(id: id, anchor: .top) }
        } else {
            position.scrollTo(id: id, anchor: .top)
        }
    }

    /// (F60, J2) Whether the feed leaves his scroll alone when `gone` left the feed: every card gone left by itself
    /// (a pending card), and he is dragging or the feed is still moving from his fling. Not with a finger resting
    /// (`tracking`): nothing would put the card in view back when he lifts it, so the feed re-aims at once (Merge,
    /// the verify of 8107405e, reverting J7).
    static func keepsHisScroll(gone: Set<String>, phase: ScrollPhase, byItself: (String) -> Bool) -> Bool {
        !gone.isEmpty && gone.allSatisfy(byItself) && (phase == .interacting || phase == .decelerating)
    }

    /// (w13) Feed Anchor, vertical: the card in view's row was laid out at `top` in the column. When it moved there and
    /// the card in view is the same (a card added, replaced or grown above it: moved back, a side waiting for its
    /// reason, a closed card back on its reply), the feed moves by as much in the same update, so the card stays where
    /// he sees it, at any height. The column is a plain stack, and its scroll view keeps its offset when the content
    /// above changes, so the card would move by the difference (a whole card for one added). Never in a drag or a fling,
    /// which stay his. The feed's own move (`animating`) changes the card in view, so the new card's place is only
    /// noted (a scroll set from outside a touch, as a probe's, also leaves the phase there). Sideways the pages hold
    /// their place by themselves.
    /// (FA1) Only a place noted by this watch counts: a watch that ended forgot its place, so the first report of each
    /// watch is where it starts. Back in the column from sideways, that first report puts the card at its rest (its
    /// column top is the offset that rests it: the column starts at the content's top, under the 8 pt inset).
    private static func hold(_ key: String, at top: CGFloat, anchor: FeedAnchor, travel: FeedTravel, model: AppModel,
                             phase: ScrollPhase, byHand: Bool, position: Binding<ScrollPosition>) {
        defer { anchor.place(key, top) }
        if anchor.reaim {
            anchor.reaim = false
            // only the card in view, at rest and untouched: never a scroll of his (the verifier of b211c88b)
            guard key == model.surfaced, phase == .idle, !byHand else { return }
            feedLog.notice("column drawn anew; \(key, privacy: .public) put at its rest, \(Int(top.rounded()))")
            position.wrappedValue.scrollTo(y: top)
            return
        }
        guard anchor.key == key, phase == .idle || phase == .animating, !byHand else { return }
        let shift = top - anchor.top
        guard abs(shift) >= 0.5 else { return }
        feedLog.notice("above \(key, privacy: .public) moved \(Int(shift.rounded())) pt; held in place at \(Int(travel.offset.rounded()) + Int(shift.rounded()))")
        position.wrappedValue.scrollTo(y: travel.offset + shift)
    }
}

/// (w13) Feed Anchor: where the card in view's top was last laid out in the vertical column, by key. A reference, so
/// noting it redraws nothing.
final class FeedAnchor {
    private(set) var key: String?
    private(set) var top: CGFloat = 0
    /// (FA1) The column was drawn anew (back from sideways): the next report puts the card in view at its rest.
    var reaim = false

    func place(_ key: String, _ top: CGFloat) {
        self.key = key
        self.top = top
    }

    /// (FA1) The watch on `key`'s row ended (no longer the card in view, or the column no longer drawn): its place goes,
    /// never a newer watch's. With no key, any place goes.
    func forget(_ key: String? = nil) {
        if key == nil || self.key == key { self.key = nil }
    }
}

/// (w13) Where the feed's scroll went since it last rested, for the feed log: `at` its offset from the start, `end`
/// the furthest offset its content allows, `low` and `high` the least and the most it reached. Below 0 or past `end`
/// is the scroll pulled or thrown past an end (its bounce).
final class FeedTravel {
    struct Place: Equatable {
        var offset: CGFloat
        var end: CGFloat

        static let zero = Place(offset: 0, end: 0)

        init(offset: CGFloat, end: CGFloat) {
            self.offset = offset
            self.end = end
        }

        /// The container's size is the scroll view's less its insets (the 8 pt over the column), so the content's
        /// size less it is the furthest the offset goes.
        init(_ geo: ScrollGeometry, sideways: Bool) {
            if sideways {
                offset = geo.contentOffset.x + geo.contentInsets.leading
                end = geo.contentSize.width - geo.containerSize.width
            } else {
                offset = geo.contentOffset.y + geo.contentInsets.top
                end = geo.contentSize.height - geo.containerSize.height
            }
        }
    }

    private var place = Place.zero
    private var low: CGFloat = 0
    private var high: CGFloat = 0

    /// *(d3, F1)* How far the feed is from its start now.
    var offset: CGFloat { place.offset }

    func note(_ new: Place) {
        place = new
        low = min(low, new.offset)
        high = max(high, new.offset)
    }

    /// The scroll came to rest: its reach starts again from here.
    func rest() {
        low = place.offset
        high = place.offset
    }

    var line: String {
        "at \(Int(place.offset.rounded())) of \(Int(place.end.rounded())), reached \(Int(low.rounded()))...\(Int(high.rounded()))"
    }
}

/// (w13) The line between two sessions, 18 pt: `SESSION ENDED 14:31 · NEW SESSION 14:35`. `session.mark`.
struct SessionMark: View {
    let text: String

    var body: some View {
        HStack(spacing: 8) {
            Rectangle().fill(Theme.edge).frame(height: 1)
            Text(text)
                .font(Theme.mono(10))
                .tracking(0.6)
                .foregroundStyle(Theme.text2)
                .lineLimit(1)
                .fixedSize()
            Rectangle().fill(Theme.edge).frame(height: 1)
        }
        .frame(height: 18)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(text)
        .accessibilityIdentifier("session.mark")
    }
}

/// (w13) A card in the feed. Its head (32 pt): ✕ at the left corner, then what it is and when; filled with the accent
/// while its line is said. Then the card: a person's photo, name, talk line, who they are and what to ask; any other
/// card's words, as many lines as fit. Then its feedback keys, and its conversation's line when it has one. A tap
/// anywhere but ✕ and the keys opens its page; a tap on a line being said stops it.
///
/// Identifiers: this session's cards as in 0.6 (`person.<slug>`, `said.<id>`, `card.<id>`), an earlier session's
/// `earlier.<session>.<id>`; inside it `<card>.close`, `<card>.thread` and `<card>.head`.
struct FeedCard: View {
    let entry: FeedEntry
    let model: AppModel

    private var card: Card { entry.card }
    private var key: String { entry.key }
    private var speaking: Bool { entry.session == nil && (card.speech == .speaking || card.speech == .waiting) }

    var identifier: String {
        if let session = entry.session { return "earlier.\(session).\(card.id)" }
        if card.ask != nil { return "rules.card.\(card.id)" }   // (w15) an ask for no AIs
        if let person = card.person { return "person.\(person.slug)" }
        return card.kind == "said" ? "said.\(card.id)" : "card.\(card.id)"
    }

    var body: some View {
        #if DEBUG
        let _ = FeedCount.cardBodies += 1
        #endif
        // (w13, F60) The card that waits while a gate request is written: its own face, in a one-line card's height.
        if card.isPending, let jev = card.jev {
            PendingCard(card: card, jev: jev)
        } else {
            full
        }
    }

    private var full: some View {
        VStack(alignment: .leading, spacing: 0) {
            head
            VStack(alignment: .leading, spacing: 0) {
                if let ask = card.ask {
                    // (w15) A plain card asking him to LEAVE or STAY; its two keys in the rating keys' place.
                    AskCardBody(key: key, ask: ask, model: model, identifier: identifier)
                } else if let person = card.person {
                    personBody(person)
                } else {
                    if card.kind == "feedback" {
                        Caption("Noted for the Captain", size: 10.5).padding(.bottom, 6)
                    }
                    // (D2) Eight lines at most (his own words six): a card that runs past is as high as one that
                    // fills them, with READ ALL · <n> WORDS over the end of its last line, which opens its page.
                    CardText(text: RichText.plain(card.text),
                             font: Theme.sans(card.isOwn ? 19 : card.kind == "said" ? 22 : 24, .medium),
                             lines: card.isOwn ? 6 : CardText.feedLines,
                             identifier: card.kind == "said" ? "\(identifier).stop" : "\(identifier).text",
                             readAllID: "\(identifier).read_all") { model.tapCard(key) }
                    // (w16, talk signal) START / END / OVER for the talk this card names, 12 under the text.
                    if let signal = card.signal, let state = model.signalState(signal, key: key) {
                        TalkSignalKey(model: model, signal: signal, key: key, onPage: false, state: state)
                            .padding(.top, 12)
                    }
                    // (d3) STRIKE on a notice that offers a strike, 12 under the text.
                    if let offer = card.strike, let state = model.strikeState(offer, key: key, emitted: card.emittedAt) {
                        StrikeKey(model: model, offer: offer, key: key, emitted: card.emittedAt, onPage: false,
                                  state: state)
                            .padding(.top, 12)
                    }
                }
                // (F61, the second step) SAY OUT LOUD in a row of its own: 12 under the text, 8 above LIKE.
                let aloud = entry.session == nil && model.aloud(card)
                if aloud {
                    CardSayKey(id: card.id, model: model, feed: true).padding(.top, 12)
                }
                if !card.isOwn && card.ask == nil {
                    FeedbackKeys(id: key, model: model, tag: entry.session == nil ? card.id : identifier,
                                 fill: Theme.surface)
                        .padding(.top, aloud ? 8 : 12)
                }
            }
            .padding(.horizontal, 16)
            .padding(.top, 10)
            .padding(.bottom, thread == nil ? 14 : 8)
            if let thread { threadLine(thread) }
        }
        .background(Theme.chip)
        .overlay(Rectangle().stroke(speaking || !card.read ? Theme.accent : Theme.edge, lineWidth: 1))
        .contentShape(Rectangle())
        .onTapGesture { model.tapCard(key) }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(card.subject)
        // (w15) An ask: `open` until answered, then `left` or `stayed`.
        .accessibilityValue(card.ask.map { $0.answer?.rawValue ?? "open" } ?? card.speech?.rawValue ?? "")
        .accessibilityIdentifier(identifier)
    }

    // MARK: the head

    private var head: some View {
        HStack(spacing: 10) {
            Button { model.close(key) } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 11, weight: .bold))
                    .foregroundStyle(speaking ? Theme.onAccent : Theme.text)
                    .frame(width: 40, height: 32)
                    .overlay(alignment: .trailing) {
                        Rectangle().fill(speaking ? Color.black.opacity(0.25) : Theme.ruleSoft).frame(width: 1)
                    }
                    // 44 x 44 to the touch.
                    .contentShape(Rectangle().inset(by: -6))
            }
            .buttonStyle(PressDim())
            // (w15) On an ask not yet answered, ✕ is STAY.
            .accessibilityLabel(card.ask != nil && card.ask?.answer == nil ? "Stay" : "Close this card")
            .accessibilityIdentifier("\(identifier).close")
            headLine
                .lineLimit(1)
                .truncationMode(.tail)
            Spacer(minLength: 0)
        }
        .frame(height: 32)
        .background(speaking ? Theme.accent : Color.clear)
        .overlay(alignment: .bottom) { Rectangle().fill(speaking ? Theme.accent : Theme.ruleSoft).frame(height: 1) }
    }

    /// `FACT · 14:28`, `PERSON · 14:02 · NOT COMING` (the status in the accent), `GREGOROVICH · SAID ALOUD · 14:31`,
    /// `CHAT · 14:33 · YOURS`.
    private var headLine: some View {
        let base = speaking ? Theme.onAccent : Theme.text2
        let lead = Self.head(card, speaking: speaking)
        return HStack(spacing: 0) {
            Text(lead.uppercased())
                .foregroundStyle(base)
                .layoutPriority(1)
                .accessibilityLabel(lead)
                .accessibilityIdentifier("\(identifier).head")
            if let status = card.person?.status {
                Text(" · " + status.uppercased())
                    .foregroundStyle(Theme.accent)
                    .accessibilityLabel(status)
                    .accessibilityIdentifier("\(identifier).status")
            }
            if let heardAs = card.heardAs, card.person != nil {
                Text(" · HEARD AS " + heardAs.uppercased())
                    .foregroundStyle(Theme.accent)
                    .accessibilityLabel("Heard as \(heardAs)")
                    .accessibilityIdentifier("\(identifier).heard_as")
            }
            if card.isOwn {
                Text(" · YOURS").foregroundStyle(base).accessibilityHidden(true)
            }
            // (D2) A line the agent would have said aloud, for him to say himself (the phone never speaks, Dec 5).
            if card.wouldSay {
                Text(" · TO SAY")
                    .foregroundStyle(speaking ? Theme.onAccent : Theme.accent)
                    .accessibilityLabel("To say")
                    .accessibilityIdentifier("\(identifier).to_say")
            }
        }
        .font(Theme.mono(10.5))
        .tracking(0.63)
    }

    static func head(_ card: Card, speaking: Bool) -> String {
        let time = Clock.hm(card.emittedAt)
        // (w15) An ask: `NO AIS · LEAVE? · 14:33` until answered, then `NO AIS · 14:33`.
        if let ask = card.ask {
            return ask.answer == nil ? "\(card.heading) · leave? · \(time)" : "\(card.heading) · \(time)"
        }
        if card.kind == "said" {
            let who = card.agent?.displayName ?? "Agent"
            switch card.speech {
            case .speaking?: return speaking ? "\(who) · speaking · tap to stop" : "\(who) · said aloud · \(time)"
            case .waiting?: return speaking ? "\(who) · waiting to speak" : "\(who) · said aloud · \(time)"
            case .stopped?: return "\(who) · stopped · \(time)"
            default: return "\(who) · said aloud · \(time)"
            }
        }
        return card.person != nil ? "Person · \(time)" : "\(card.heading) · \(time)"
    }

    // MARK: its conversation's line

    private var thread: ChatThread? {
        guard let thread = model.threads[key], !thread.messages.isEmpty else { return nil }
        return thread
    }

    /// `GREGOROVICH · 1 REPLY`, the reply's first words, and →; `GREGOROVICH · THINKING` while an answer is on its
    /// way (`WAITING FOR THE LINK` while there is none). In the accent while a reply he has not seen waits.
    private func threadLine(_ thread: ChatThread) -> some View {
        let words = Self.threadWords(thread, agent: model.agent, link: model.link == .live)
        return HStack(spacing: 10) {
            Text(words.lead.uppercased())
                .font(Theme.mono(10.5, thread.fresh ? .semibold : .medium))
                .tracking(0.63)
                .foregroundStyle(thread.fresh ? Theme.accent : Theme.text)
                .lineLimit(1)
                .fixedSize()
            Text(words.text)
                .font(Theme.sans(13))
                .foregroundStyle(Theme.text2)
                .lineLimit(1)
                .frame(maxWidth: .infinity, alignment: .leading)
            Text("→").font(Theme.mono(12, .semibold))
        }
        .padding(.horizontal, 16)
        .frame(height: 32)
        .overlay(alignment: .top) { Rectangle().fill(Theme.ruleSoft).frame(height: 1) }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(words.lead + (words.text.isEmpty ? "" : " · " + words.text))
        .accessibilityValue(thread.fresh ? "fresh" : "seen")
        .accessibilityIdentifier("\(identifier).thread")
    }

    /// (w13) Named for the agent kept with the conversation's messages (`agent`, the screen's, for one kept before
    /// authors were). A question with nothing after it and nothing waiting got no answer: it never reads as sent.
    static func threadWords(_ thread: ChatThread, agent: Agent, link: Bool = true) -> (lead: String, text: String) {
        let who = (thread.messages.last { $0.author != nil }?.author ?? agent).displayName
        if thread.waiting != nil { return ("\(who) · \(link ? "thinking" : "waiting for the link")", "") }
        guard let last = thread.messages.last else { return ("", "") }
        switch last.role {
        case .you: return ("\(who) · no answer", "")
        case .notice: return ("\(who) · no answer", last.text)
        case .agent:
            let n = thread.replies
            return ("\(who) · \(n) \(n == 1 ? "reply" : "replies")", RichText.plain(last.text))
        }
    }

    // MARK: a person

    /// The photo beside the name and the talk line (when and the countdown, then the stage and the title); then who
    /// they are and what they are known for, and the two questions worth asking. Every part keeps its place, filled
    /// or not, so every person card is the same height.
    @ViewBuilder
    private func personBody(_ person: Person) -> some View {
        HStack(alignment: .top, spacing: 14) {
            switch model.photos[key] {
            case .drawn(let image)?:
                Image(uiImage: image)
                    .resizable()
                    .scaledToFill()
                    .frame(width: 72, height: 72)
                    .clipped()
                    .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
                    .accessibilityLabel(person.name)
                    .accessibilityIdentifier("\(identifier).photo")
            default:
                if card.photoURL != nil {
                    Color.clear.frame(width: 72, height: 72).accessibilityHidden(true)
                }
            }
            VStack(alignment: .leading, spacing: 0) {
                // (w21) NOTE at the name's right end on every person card, in the name's height: the card never grows
                // for it, and `↑ LATEST` (which rides in the head's right end) never covers it.
                HStack(alignment: .center, spacing: 10) {
                    Text(person.name)
                        .font(Theme.sans(26, .medium))
                        .lineLimit(1)
                        .minimumScaleFactor(0.7)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    NoteKey(person: person, model: model, identifier: identifier, prefill: card.notePick)
                }
                FeedTalkLine(person: person, identifier: identifier)
            }
        }
        .frame(maxWidth: .infinity, minHeight: 72, alignment: .topLeading)
        about(person)
    }

    private func lines(_ count: Int, _ size: CGFloat) -> CGFloat {
        (UIFont.systemFont(ofSize: size).lineHeight * CGFloat(count)).rounded(.up) + 1
    }

    private func about(_ person: Person) -> some View {
        // (w21) His newest note takes the place of the first opener slot left empty (else the second's): the slot's
        // height is kept whatever fills it, so a note coming changes no card's size.
        let notes = model.notesShown(person)
        let noteSlot = notes.isEmpty ? -1 : min(person.openers.count, 1)
        return VStack(alignment: .leading, spacing: 0) {
            Text(RichText.plain(person.oneLine))
                .font(Theme.sans(16))
                .foregroundStyle(Theme.text)
                .lineLimit(3)
                .frame(maxWidth: .infinity, minHeight: lines(3, 16), maxHeight: lines(3, 16), alignment: .topLeading)
                .accessibilityHidden(person.oneLine.isEmpty)
                .accessibilityIdentifier(person.oneLine.isEmpty ? "" : "\(identifier).one_line")
            ForEach(0..<2, id: \.self) { i in
                if i == noteSlot, let newest = notes.first {
                    FeedNoteLine(note: newest, count: model.notesCount(person), identifier: identifier)
                        .lineLimit(4)
                        .frame(maxWidth: .infinity, minHeight: lines(4, 14), maxHeight: lines(4, 14),
                               alignment: .topLeading)
                        .padding(.top, i == 0 ? 8 : 6)
                } else {
                    opener(person, i)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.top, 10)
    }

    private func opener(_ person: Person, _ i: Int) -> some View {
        let opener = i < person.openers.count ? RichText.plain(person.openers[i]) : ""
        return (opener.isEmpty ? Text("") : Text(i == 0 ? "ASK  " : "OR  ").font(Theme.mono(10.5, .semibold))
            .foregroundStyle(Theme.accent) + Text(opener))
            .font(Theme.sans(14))
            .foregroundStyle(Theme.text2)
            .lineLimit(4)
            .frame(maxWidth: .infinity, minHeight: lines(4, 14), maxHeight: lines(4, 14),
                   alignment: .topLeading)
            .padding(.top, i == 0 ? 8 : 6)
            .accessibilityHidden(opener.isEmpty)
            .accessibilityLabel(opener)
            .accessibilityIdentifier(opener.isEmpty ? "" : "\(identifier).opener.\(i)")
    }
}

/// (w13) A person card's talk line in the feed: when they speak and the countdown in its fixed place, then where and
/// what, cut with `…`; a person with no talk has only how they are listed, the second line's height kept. A view of its
/// own with its own clock, so a countdown's change redraws this line alone and never its card: talks start on the
/// minute, so at a minute's turn every person card of the day changed at once (W13 Feed's review, F5).
struct FeedTalkLine: View {
    let person: Person
    /// The card's identifier (`person.<slug>`, `earlier.<session>.<id>`).
    let identifier: String

    @State private var talkNow = TalkClock.now()

    var body: some View {
        let line = TalkLine.of(person, at: max(talkNow, TalkClock.now()))
        VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Text(line?.when ?? " ")
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)                 // the time is never cut by the countdown's space
                    .frame(maxWidth: .infinity, alignment: .leading)
                if let line, !line.countdown.isEmpty {
                    Countdown(text: line.countdown, size: 12,
                              color: line.state == .past ? Theme.dim : line.state == .now ? Theme.accent : Theme.text)
                        .accessibilityValue(line.state.rawValue)
                        .accessibilityIdentifier("\(identifier).countdown")
                }
            }
            .frame(height: 19)
            Text(line?.place.isEmpty == false ? line!.place : " ")
                .lineLimit(1)
                .truncationMode(.tail)
                .frame(maxWidth: .infinity, minHeight: 19, maxHeight: 19, alignment: .leading)
        }
        .font(Theme.sans(14, .medium))
        .foregroundStyle(line?.state == .past ? Theme.dim : Theme.text2)
        .padding(.top, 3)
        .accessibilityElement(children: .contain)
        .overlay {
            // One label, the whole text, as in 0.6.
            Color.clear
                .accessibilityElement()
                .accessibilityHidden(line == nil)
                .accessibilityLabel(line?.text ?? "")
                .accessibilityValue(line?.state.rawValue ?? "")
                .accessibilityIdentifier(line == nil ? "" : "\(identifier).speaking")
        }
        .task(id: identifier) { await followTalks() }
    }

    /// Wakes at each moment the line can change (`TalkTime.nextChange`: a countdown's minute, a start, an end,
    /// midnight), at most 30 s at a time with a tight tolerance, and redraws only then.
    private func followTalks() async {
        while let next = TalkTime.nextChange(person.talks, after: TalkClock.now()) {
            let wait = min(30, max(0, next.timeIntervalSince(TalkClock.now())) + 0.05)
            try? await Task.sleep(for: .seconds(wait), tolerance: .milliseconds(50))
            if Task.isCancelled { return }
            if TalkClock.now() >= next { talkNow = TalkClock.now() }
        }
    }
}

/// Behind the state band off the record (w7): stripes up to the top of the screen, where the accent reached, with a
/// black plate behind the status bar so its clock and battery read. The plate stops a frame's width short of the
/// screen's edges and its top corners follow the screen's, so the striped frame runs on around them.
struct PausedBackdrop: View {
    @Environment(\.colorSchemeContrast) private var contrast

    /// The screen's corner radius on the phone Familiar is worn with (iPhone 17 Pro); on another, only the frame's
    /// width at its two top corners differs.
    private static let corner: CGFloat = 62

    var body: some View {
        let edge = Stripes.frame(high: contrast == .increased)
        GeometryReader { geometry in
            let inset = geometry.safeAreaInsets.top
            Stripes().ignoresSafeArea(edges: .top)
            UnevenRoundedRectangle(topLeadingRadius: Self.corner - edge, topTrailingRadius: Self.corner - edge)
                .fill(Color.black)
                .frame(width: max(0, geometry.size.width - 2 * edge), height: max(0, inset - edge))
                .offset(x: edge, y: edge - inset)
        }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

/// *(w16, F65)* How long this session has recorded (Atin, Dec 3, 1:53 PM, of the day's total that stood here: "I don't
/// know what that time indicates"): its time on the record, `00:00` at Start, MM:SS under an hour, then H:MM:SS, in
/// one fixed place whatever it reads, so nothing moves. It counts while recording, stands still while paused, goes on
/// from where it stood in a session resumed, and does not turn at midnight. The day's total is named in the Menu
/// (`RecordedTodayLine`). `record.time`: label `Recorded this session <as shown>`, value the whole seconds.
struct RecordedTime: View {
    let seconds: TimeInterval
    let paused: Bool
    @Environment(\.colorSchemeContrast) private var contrast

    /// Wide enough for 10:00:00 in 12 pt mono.
    static let width: CGFloat = 60

    var body: some View {
        let shown = Clock.duration(seconds)
        Text(shown)
            .font(Theme.mono(12, .semibold))
            .lineLimit(1)
            .minimumScaleFactor(0.8)
            .foregroundStyle(paused ? Color.white : Theme.text)
            .frame(width: Self.width, alignment: .trailing)
            .onBlack(high: contrast == .increased, shown: paused)
            .accessibilityElement(children: .ignore)
            // The element is its fixed place, not what is drawn in it (the digits alone, or the plate).
            .contentShape(.accessibility, Rectangle())
            .accessibilityLabel("Recorded this session \(shown)")
            .accessibilityValue(String(Int(max(0, seconds))))
            .accessibilityAddTraits(.updatesFrequently)
            .accessibilityIdentifier("record.time")
    }
}

/// *(w16, F64)* The round trip (Atin, Dec 3, 1:55 PM, on cellular: "can we show in the UI a live update of what the
/// total round trip time is?"): from when a line was said to when Atlas's line for it reached the phone, the latest,
/// new at each arrival (`AppModel.trip`). One place of 50 x 28 at 122 to 172 pt, taking no tap: the two-way arrow, then
/// the reading set right in 36 pt, `1.2 S`, `12 S`, `1:17`, `10 M`. `—` before the session's first line and whenever
/// the link is not live (HOLDING, CONNECTING, ENDING); faded once the reading is `AppModel.tripStaleAfter` old; in the
/// accent from 5 s and whenever the word reads `12 S BEHIND`, so the two never disagree. Not drawn off the record.
/// `link.trip`: label `Round trip, 1.2 seconds` (or `Round trip, none yet`), value the milliseconds (empty for none).
struct TripReadout: View {
    let model: AppModel
    /// The arrival whose reading has gone old (`tripStaleAfter`): set once, by a task, never by a timeline.
    @State private var staleFor: Date?

    static let width: CGFloat = 50
    static let readingWidth: CGFloat = 36
    static let none = "\u{2014}"

    var body: some View {
        let shown = Self.shown(model)
        let old = shown != nil && model.tripAt != nil && staleFor == model.tripAt
        HStack(spacing: 3) {
            Image(systemName: "arrow.left.arrow.right")
                .font(.system(size: 9, weight: .semibold))
                .frame(width: 11, height: 9)
            Text(shown.map(Self.word) ?? Self.none)
                .font(Theme.mono(10.5, .semibold))
                .tracking(0.63)
                .monospacedDigit()
                .lineLimit(1)
                .frame(width: Self.readingWidth, alignment: .trailing)
        }
        .foregroundStyle(Self.hot(model) ? Theme.accent : Theme.text2)
        .opacity(old ? 0.45 : 1)
        .frame(width: Self.width, height: 28)
        .allowsHitTesting(false)
        .accessibilityElement(children: .ignore)
        // The element is its fixed place, not what is drawn in it (as `record.time`).
        .contentShape(.accessibility, Rectangle())
        .accessibilityLabel(Self.spoken(model))
        .accessibilityValue(shown.map { String(Int(($0 * 1000).rounded())) } ?? "")
        .accessibilityAddTraits(.updatesFrequently)
        .accessibilityIdentifier("link.trip")
        .task(id: model.tripAt) {
            guard let at = model.tripAt else { return }
            let wait = at.addingTimeInterval(AppModel.tripStaleAfter).timeIntervalSinceNow
            if wait > 0 { try? await Task.sleep(for: .seconds(wait)) }
            if !Task.isCancelled { staleFor = at }
        }
    }

    /// The seconds to show: nil (the dash) before a reading, and whenever the link is not live.
    static func shown(_ model: AppModel) -> TimeInterval? {
        guard model.link == .live, !model.ending else { return nil }
        return model.trip
    }

    /// In the accent: a round trip of 5 s or more (held a second, `AppModel.tripHot`), or the word reads BEHIND.
    static func hot(_ model: AppModel) -> Bool {
        (shown(model) != nil && model.tripHot) || StateBand.behindShown(model) != nil
    }

    /// `1.2 S` under ten seconds, `12 S` under a minute, `1:17` under ten, then `10 M`: five characters at most.
    static func word(_ seconds: TimeInterval) -> String {
        let s = max(0, seconds)
        if (s * 10).rounded() < 100 { return String(format: "%.1f S", (s * 10).rounded() / 10) }
        let whole = Int(s.rounded())
        if whole < 60 { return "\(whole) S" }
        if whole < 600 { return String(format: "%d:%02d", whole / 60, whole % 60) }
        return "\(whole / 60) M"
    }

    static func spoken(_ model: AppModel) -> String {
        guard let s = shown(model) else { return "Round trip, none yet" }
        if (s * 10).rounded() < 100 { return String(format: "Round trip, %.1f seconds", (s * 10).rounded() / 10) }
        let whole = Int(s.rounded())
        if whole < 120 { return "Round trip, \(whole) seconds" }
        return "Round trip, \(whole / 60) minutes \(whole % 60) seconds"
    }
}

private extension View {
    /// Off the record, words over the stripes sit on a black plate a little larger than they are; under Increase
    /// Contrast it is outlined in white, and smaller, so the wider frame covers none of the outline. The words
    /// themselves never move.
    func onBlack(high: Bool, shown: Bool = true) -> some View {
        background {
            if shown {
                Rectangle().fill(Color.black)
                    .overlay { if high { Rectangle().strokeBorder(Color.white, lineWidth: 1) } }
                    .padding(.horizontal, high ? -5 : -8)
                    .padding(.vertical, high ? -4 : -6)
            }
        }
    }
}

/// STOP: always in the same place, empty and inert while nothing is said, so a second quick tap lands on nothing. A tap
/// stops whatever is being said or waits to be. (w13) Beside the Menu key, 56 x 28, and in a page's bar, 64 x 32: one
/// of the two exists at a time. `speech.stop` carries `speaking` or `idle`.
struct StopKey: View {
    let model: AppModel
    var width: CGFloat = 56
    var height: CGFloat = 28

    var body: some View {
        let on = model.speechOn
        Button { model.stopSpeech() } label: {
            Text(on ? "STOP" : "")
                .font(Theme.mono(11, .bold))
                .tracking(0.66)
                .foregroundStyle(Theme.onAccent)
                .frame(width: width, height: height)
                .background(on ? Theme.accent : Color.clear)
                .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
        .disabled(!on)
        .accessibilityLabel("Stop speaking")
        .accessibilityValue(on ? "speaking" : "idle")
        .accessibilityIdentifier("speech.stop")
    }
}

/// The quiet thinking mark: three small squares with one stepped across them while a listener request is in flight;
/// the same space, empty, when none is. *(w16, F64)* The word THINKING went to make room for the round trip (W12
/// Settings, Dec 3, row 104): the squares alone, in STOP's 56 pt. `listener.thinking` carries `thinking` or `idle`.
struct ThinkingMark: View {
    let thinking: Bool
    @Environment(\.still) private var still

    var body: some View {
        HStack(spacing: 6) {
            if still || !thinking {
                cells(step: 0)
            } else {
                TimelineView(.periodic(from: .now, by: 0.35)) { context in
                    cells(step: Int(context.date.timeIntervalSinceReferenceDate / 0.35) % 3)
                }
            }
        }
        .frame(width: StateBand.stopWidth, alignment: .leading)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Listener")
        .accessibilityValue(thinking ? "thinking" : "idle")
        .accessibilityIdentifier("listener.thinking")
    }

    private func cells(step: Int) -> some View {
        let ink = Theme.ink
        return HStack(spacing: 3) {
            ForEach(0..<3, id: \.self) { (i: Int) in
                Rectangle()
                    .fill(thinking && i == step ? ink : Color.clear)
                    .overlay(Rectangle().stroke(thinking ? ink : Color.clear, lineWidth: 1))
                    .frame(width: 6, height: 6)
            }
        }
    }
}

/// What it hears: *(w15)* first who is listening (`rules.agent`, in large type, where the oldest line was), then the
/// last two transcript lines, the older dimmer, the newest largest, each in a slot of fixed height. Before the first
/// line, what to say. Off the record, the lines dim under the state; *(w15)* off for a speaker's request for no AIs,
/// the band's whole face says so (`NoAIsFace`).
///
/// While the phone's own words (w6) hold anything Atlas's lines have not covered yet, they take the newest slot, as
/// they are spoken (`hearing.live`), and the last line sits above them; Atlas's line for the same speech takes
/// their place when it comes. Same slots, same sizes: nothing moves but the words.
///
/// (w16) A tap on it opens the Transcript in the Menu's sheet (`hearing.open`, label `Transcript`).
struct HearingBand: View {
    let model: AppModel

    static let height: CGFloat = 116
    /// The slots, oldest first: font size, lines, height.
    private static let slots: [(size: CGFloat, lines: Int, height: CGFloat)] = [(16, 1, 20), (21, 2, 52)]

    var body: some View {
        // (w15, w16) The Transcript's tap layer (below, on `hearing`) is the words' only: the no-AIs face has none over
        // it, so its keys (YES, STAY OFF, BACK ON THE RECORD) take their own taps and a tap elsewhere on it opens
        // nothing (`checks/w15_phone_rules.py`, 1 and 4).
        if !model.onRecord, let leave = model.noAIs {
            NoAIsFace(model: model, leave: leave)
                .padding(.horizontal, 16)
                .padding(.vertical, 6)
                .frame(maxWidth: .infinity, minHeight: Self.height, maxHeight: Self.height, alignment: .topLeading)
                .background(Color.black)
        } else {
            hearing
        }
    }

    private var hearing: some View {
        let talkKey = model.talkKeyShown
        return ZStack(alignment: .topLeading) {
            VStack(alignment: .leading, spacing: 4) {
                // (w18) Room at its right end for the talk key, drawn over the words' tap layer (below).
                AgentLine(agent: model.agent, listening: model.onRecord)
                    .padding(.trailing, talkKey ? TalkKey.width + 8 : 0)
                if model.lines.isEmpty && model.heard == nil {
                    hint
                } else {
                    lines
                }
            }
            if !model.onRecord {
                Text("OFF THE RECORD · NOTHING IS HEARD")
                    .font(Theme.mono(12, .bold))
                    .tracking(0.7)
                    .foregroundStyle(Color.white)
                    .padding(.horizontal, 16)
                    .frame(height: 36)
                    .background(Color.black)
                    .stripedEdge(4)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .accessibilityHidden(true)
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 6)
        .frame(maxWidth: .infinity, minHeight: Self.height, maxHeight: Self.height, alignment: .topLeading)
        // (w16) The words are the key to the Transcript: a tap on the band at its full width, from `deaf` under its
        // top to its foot, in every state; nothing drawn changes. The layer that takes it covers the whole band and
        // reads where the tap fell: iOS gives a touch near a view's edge to that view, so a layer that began `deaf`
        // down would still take a tap above it (W16's check, Dec 3: a tap 8 pt under the band's top opened it). A key
        // that stands in the band goes over this layer and keeps its own tap.
        .overlay {
            Color.clear
                .contentShape(Rectangle())
                .onTapGesture(coordinateSpace: .local) { at in
                    guard at.y >= Self.deaf else {
                        feedLog.notice("words tapped \(Int(at.y)) pt under the band's top: nothing")
                        return
                    }
                    model.openTranscriptFromWords()
                }
                .accessibilityHidden(true)
        }
        .overlay(alignment: .bottom) {
            // The touch as one element for VoiceOver and the checks; the lines under it stay elements of their own.
            Color.clear
                .frame(height: Self.height - Self.deaf)
                .allowsHitTesting(false)
                .accessibilityElement()
                .accessibilityLabel("Transcript")
                .accessibilityAddTraits(.isButton)
                .accessibilityAction { model.openTranscriptFromWords() }
                .accessibilityIdentifier("hearing.open")
        }
        // (w18) The talk key goes over the words' layer and keeps its own tap.
        .overlay(alignment: .topTrailing) {
            if talkKey { TalkKey(model: model).padding(.trailing, 16) }
        }
    }

    /// (w16) The band's top that takes no tap (W12 Settings, "The words open the Transcript"): the sheet's bar ends
    /// there, so the second tap of a double tap never lands on its ✕ CLOSE or its recording key.
    static let deaf: CGFloat = 16

    /// (w15) The agent line stands where the caption "What to say" was.
    private var hint: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("Talk normally. Mention a speaker by name (“I hope to meet Marlow Prentice”) and their card appears.")
                .font(Theme.sans(16))
                .foregroundStyle(Theme.text)
                .fixedSize(horizontal: false, vertical: true)
        }
        .opacity(model.onRecord ? 1 : 0.3)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("hearing.hint")
    }

    private var lines: some View {
        let heard = model.heard
        // The phone's words, while there are any, take the newest slot; Atlas's lines fill the slots above.
        let lineSlots = Self.slots.count - (heard == nil ? 0 : 1)
        let recent = Array(model.lines.suffix(lineSlots))
        let offset = lineSlots - recent.count
        return VStack(alignment: .leading, spacing: 4) {
            ForEach(0..<Self.slots.count, id: \.self) { (slot: Int) in
                let spec = Self.slots[slot]
                let newest = slot == Self.slots.count - 1
                if newest, let heard {
                    HeardWords(settled: heard.settled, volatile: heard.volatile, size: spec.size, lines: spec.lines,
                               height: spec.height)
                } else if slot >= offset, slot - offset < recent.count {
                    let line = recent[slot - offset]
                    Text(line.text)
                        .font(Theme.sans(spec.size, newest ? .medium : .regular))
                        .foregroundStyle(newest ? Theme.text : slot == Self.slots.count - 2 ? Theme.text2 : Theme.dim)
                        .lineLimit(spec.lines)
                        .truncationMode(.head)
                        .frame(maxWidth: .infinity, minHeight: spec.height, maxHeight: spec.height, alignment: .topLeading)
                        .accessibilityLabel(line.text)
                        .accessibilityValue(line.id)
                        .accessibilityIdentifier("hearing.line")
                } else {
                    Color.clear.frame(height: spec.height)
                }
            }
        }
        .opacity(model.onRecord ? 1 : 0.3)
    }
}

/// The phone's own words in the newest slot of what it hears: final words in the text color, the volatile ones after
/// them dimmer, the newest always shown (the start gives way), and a thin accent rule in the margin, so they read as
/// live and unconfirmed. `hearing.live`: label the words, value `volatile` while any are, else `final`.
struct HeardWords: View {
    let settled: String
    let volatile: String
    let size: CGFloat
    let lines: Int
    let height: CGFloat

    /// About two lines of the newest slot on a phone 402 points wide.
    static let limit = 64

    var body: some View {
        let shown = Self.tail(settled, volatile)
        Text("\(Text(shown.settled).foregroundStyle(Theme.text))\(Text(shown.volatile).foregroundStyle(Theme.text2))")
            .font(Theme.sans(size, .medium))
            .lineLimit(lines)
            .truncationMode(.head)
            .frame(maxWidth: .infinity, minHeight: height, maxHeight: height, alignment: .topLeading)
            .overlay(alignment: .leading) {
                Rectangle().fill(Theme.accent).frame(width: 3).padding(.vertical, 4).offset(x: -9)
                    .accessibilityHidden(true)
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel((settled + volatile).trimmingCharacters(in: .whitespaces))
            .accessibilityValue(volatile.trimmingCharacters(in: .whitespaces).isEmpty ? "final" : "volatile")
            .accessibilityIdentifier("hearing.live")
    }

    /// The last `limit` characters or so, from a word's start (an ellipsis before when cut), split back into the final
    /// and volatile parts.
    static func tail(_ settled: String, _ volatile: String, limit: Int = limit) -> (settled: String, volatile: String) {
        let full = settled + volatile
        var start = full.startIndex
        var cut = false
        if full.count > limit {
            start = full.index(full.endIndex, offsetBy: -limit)
            if let space = full[start...].firstIndex(of: " ") { start = space }
            cut = true
        }
        let shown = String(full[start...]).trimmingCharacters(in: .whitespaces)
        let tail = min(volatile.trimmingCharacters(in: .whitespaces).count, shown.count)
        let head = String(shown.dropLast(tail))
        return ((cut ? "…" : "") + head, String(shown.suffix(tail)))
    }
}

/// A still pause mark: two white bars.
struct PauseMark: View {
    var body: some View {
        HStack(spacing: 3) {
            Rectangle().fill(Theme.ink).frame(width: 3.5, height: 12)
            Rectangle().fill(Theme.ink).frame(width: 3.5, height: 12)
        }
        .accessibilityHidden(true)
    }
}

/// The Ambient mark: a 9 x 9 diamond of squares with the accent at its center; hollow while off the record.
struct Mark: View {
    let out: Bool

    var body: some View {
        Grid(horizontalSpacing: 4, verticalSpacing: 4) {
            ForEach(-4...4, id: \.self) { y in
                GridRow {
                    ForEach(-4...4, id: \.self) { x in
                        cell(abs(x) + abs(y))
                    }
                }
            }
        }
        .accessibilityHidden(true)
    }

    @ViewBuilder
    private func cell(_ d: Int) -> some View {
        if d > 4 {
            Color.clear.frame(width: 12, height: 12)
        } else {
            Rectangle()
                .fill(out ? Color.clear : d == 0 ? Theme.accent : d <= 1 ? Theme.ink : Color.clear)
                .overlay(Rectangle().stroke(out ? Theme.edge : d == 0 ? Theme.accent : d <= 1 ? Theme.ink
                                            : d == 4 ? Theme.ruleSoft : Theme.edge, lineWidth: 1))
                .frame(width: 12, height: 12)
        }
    }
}

/// The feedback under a card, proposal or spoken line (w6): LIKE and DON'T LIKE across the top, then the chosen
/// side's five reasons in a row kept for them, so choosing a side or a reason changes no size. On a person among
/// several, one row: the two sides as thumbs, then the reasons. The chosen side and reason are latched (inverted).
/// `feedback.<id>.<verdict>` carries `on` or `off` (a side is `on` while its reason is chosen); its label is Atin's
/// words. A side's reasons are present only while that side is chosen.
///
/// (w7) Sent once: a reason sends it, a side alone sends after a short pause (or at a second tap on it). From then the
/// keys are locked, the ones not chosen dimmed, and the line under them says what was sent once the server has it
/// ("Sent: Like · Excellent"), or why it has not gone. `feedback.<id>.state`: value `open`, `choosing`, `sending`,
/// `sent` or `failed`, label the line. On a person among several it takes the reasons' place, from the send on.
struct FeedbackKeys: View {
    let id: String
    let model: AppModel
    /// (w13) The identifiers' stem when it is not the card's id (an earlier session's card: `earlier.<session>.<id>`).
    var tag: String? = nil
    /// (w13) The keys' fill: `Theme.chip` on a page and a proposal; `Theme.surface` on a feed card, which is chip.
    var fill: Color = Theme.chip
    var compact = false

    private var stem: String { tag ?? id }

    static let sideHeight: CGFloat = 28
    static let reasonHeight: CGFloat = 28
    static let lineHeight: CGFloat = 18

    var body: some View {
        let chosen = model.feedback[id]
        let locked = model.feedbackLocked(id)
        VStack(spacing: 4) {
            if compact {
                HStack(spacing: 3) {
                    ForEach(Feedback.sides, id: \.self) { (side: Feedback) in
                        sideKey(side, chosen, locked).frame(width: 38)
                    }
                    // Among several people there is no room for a line of its own: once the feedback is on its way,
                    // the line takes the reasons' place.
                    if locked {
                        statusLine.frame(height: Self.reasonHeight)
                    } else {
                        reasons(chosen, locked, hint: "Then why")
                    }
                }
            } else {
                HStack(spacing: 4) {
                    ForEach(Feedback.sides, id: \.self) { (side: Feedback) in sideKey(side, chosen, locked) }
                }
                reasons(chosen, locked, hint: "Like it or not, then why")
                statusLine
            }
        }
        // A tap that misses a key by a few points does nothing: it never reaches the card (open it, or stop a line).
        .contentShape(Rectangle())
        .onTapGesture {}
    }

    /// What was sent, what waits, or why it has not gone, in one line of fixed height (empty before any choice). (w13)
    /// Only a side waiting for its reason (`sends in 4 s, or tap why`) follows the clock; every other line changes with
    /// the model alone. Each card of the day ran a 1 s timeline here, the feed's cost at rest (W13 Feed's review, F5).
    @ViewBuilder
    private var statusLine: some View {
        if model.sends[id]?.state == .choosing {
            Ticking { now in status(at: now) }
        } else {
            status(at: Date())
        }
    }

    private func status(at now: Date) -> some View {
        let line = model.feedbackLine(id, at: now)
        return HStack(spacing: 5) {
            if line.state == "sent" {
                Text(Image(systemName: "checkmark")).font(.system(size: 11, weight: .bold))
            }
            Text(line.text)
                .font(Theme.sans(12.5, line.state == "sent" ? .semibold : .medium))
                .lineLimit(1)
                .minimumScaleFactor(0.8)
            Spacer(minLength: 0)
        }
        .foregroundStyle(line.state == "failed" || (line.state == "sending" && model.link != .live) ? Theme.accent
                         : line.state == "sent" ? Theme.text : Theme.text2)
        .frame(maxWidth: .infinity, minHeight: Self.lineHeight, maxHeight: Self.lineHeight, alignment: .leading)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(line.text)
        .accessibilityValue(line.state)
        .accessibilityIdentifier("feedback.\(stem).state")
    }

    /// The chosen side's reasons, five across; before a side is chosen, a quiet line in the same space.
    @ViewBuilder
    private func reasons(_ chosen: Feedback?, _ locked: Bool, hint: String) -> some View {
        if let side = chosen?.side {
            HStack(spacing: compact ? 3 : 4) {
                ForEach(Feedback.reasons(side), id: \.self) { (item: Feedback) in reasonKey(item, chosen, locked) }
            }
        } else {
            Text(hint.uppercased())
                .font(Theme.mono(9.5, .medium))
                .tracking(0.4)
                .lineLimit(1)
                .minimumScaleFactor(0.75)
                .foregroundStyle(Theme.dim)
                .frame(maxWidth: .infinity, minHeight: Self.reasonHeight, maxHeight: Self.reasonHeight)
                .overlay(Rectangle().stroke(Theme.ruleSoft, lineWidth: 1))
                .accessibilityHidden(true)
        }
    }

    /// LIKE or DON'T LIKE with its thumb; on a person among several, the thumb alone.
    private func sideKey(_ side: Feedback, _ chosen: Feedback?, _ locked: Bool) -> some View {
        let on = chosen?.side == side
        let symbol = side == .like ? "hand.thumbsup" : "hand.thumbsdown"
        let height = compact ? Self.reasonHeight : Self.sideHeight
        return Button { model.give(side, on: id) } label: {
            HStack(spacing: 7) {
                // A glyph in a text, not an image: a person card's only pictures are its photo (T4P).
                Text(Image(systemName: on ? symbol + ".fill" : symbol))
                    .font(.system(size: compact ? 12 : 13, weight: .semibold))
                if !compact {
                    Text(side.key.uppercased())
                        .font(Theme.mono(11, .bold))
                        .tracking(0.66)
                        .lineLimit(1)
                }
            }
            .frame(maxWidth: .infinity, minHeight: height, maxHeight: height)
            .foregroundStyle(on ? Theme.invFg : Theme.text)
            .background(on ? Theme.invBg : fill)
            .overlay(Rectangle().stroke(on ? Theme.invBg : Theme.edge, lineWidth: 1))
            .opacity(locked && !on ? 0.35 : 1)
        }
        .buttonStyle(PressDim())
        .disabled(locked)
        .accessibilityLabel(side.words)
        .accessibilityValue(on ? "on" : "off")
        .accessibilityIdentifier("feedback.\(stem).\(side.rawValue)")
    }

    private func reasonKey(_ item: Feedback, _ chosen: Feedback?, _ locked: Bool) -> some View {
        let on = item == chosen
        return Button { model.give(item, on: id) } label: {
            Text(item.key.uppercased())
                .font(Theme.mono(compact ? 9 : 9.5, .semibold))
                .tracking(compact ? 0 : 0.2)
                .lineLimit(1)
                .minimumScaleFactor(0.7)
                .padding(.horizontal, 2)
                .frame(maxWidth: .infinity, minHeight: Self.reasonHeight, maxHeight: Self.reasonHeight)
                .foregroundStyle(on ? Theme.invFg : Theme.text2)
                .background(on ? Theme.invBg : fill)
                .overlay(Rectangle().stroke(on ? Theme.invBg : Theme.edge, lineWidth: 1))
                .opacity(locked && !on ? 0.35 : 1)
        }
        .buttonStyle(PressDim())
        .disabled(locked)
        .accessibilityLabel(item.words)
        .accessibilityValue(on ? "on" : "off")
        .accessibilityIdentifier("feedback.\(stem).\(item.rawValue)")
    }
}

/// The transcript (0.6's LOG): every line the server has sent, newest last, (w13) in the Menu's sheet under its bar
/// (`MenuSheet`: `← MENU`, `TRANSCRIPT · 212`; the sheet is `transcript.view`; *(w16)* `✕ CLOSE` when a tap on what it
/// hears brought it down, `hearing.open`); with what he typed on
/// a card's page and what was answered, each in its place by time with its tag (`YOU → GREGOROVICH`, `GREGOROVICH`);
/// and, over a line where the speaker changes, who spoke, once the server names them (`speaker_name`): his own
/// voice `YOU`, quieter; `UNSURE` over a line no voice was told for that follows one with a voice (W13 Diarization).
/// A line's accessibility value is the name its voice shows under.
struct TranscriptDrawer: View {
    let model: AppModel
    /// (w16) He has moved the list back from its end: a line that arrives is added at the end and nothing on screen
    /// moves. Back at the end, it follows the newest line again (W12 Settings, "The words open the Transcript").
    @State private var held = false
    /// The content's height when his touch began: where its end was. Where the touch comes to rest is judged against
    /// it, so lines that arrive under a finger that never moved are not a move back (Merge Captain's review, Dec 3).
    @State private var endAtTouch: CGFloat?
    /// How far short of its end the list may rest and still follow the newest line.
    static let endSlack: CGFloat = 24
    /// (w16) The list's end: 12 pt of room under the newest line, clear of the paused stripes (W12 Settings, Dec 3).
    /// The list follows to it.
    private static let end = "transcript.end"

    var body: some View {
        let rows = model.transcriptRows
        VStack(spacing: 0) {
            ScrollViewReader { reader in
                ScrollView {
                    VStack(alignment: .leading, spacing: 0) {
                        if rows.isEmpty {
                            Caption("Nothing heard yet", size: 11, color: Theme.dim).padding(.vertical, 12)
                        }
                        ForEach(rows) { row in
                            HStack(alignment: .firstTextBaseline, spacing: 10) {
                                Text(Clock.hms(row.at))
                                    .font(Theme.mono(11))
                                    .foregroundStyle(Theme.text2)
                                    .frame(width: 62, alignment: .leading)
                                VStack(alignment: .leading, spacing: 0) {
                                    if let speaker = row.speaker {
                                        Text(speaker.uppercased())
                                            .font(Theme.mono(10, .semibold))
                                            .tracking(0.6)
                                            .foregroundStyle(row.unsure ? Theme.dim : (row.isAtin ? Theme.text2 : Theme.text))
                                    }
                                    (row.tag.map { Text($0.uppercased() + "  ").font(Theme.mono(10, .semibold))
                                        .foregroundStyle(Theme.accent) } ?? Text(""))
                                        + Text(row.text).font(Theme.sans(16))
                                }
                            }
                            .padding(.vertical, 5)
                            .accessibilityElement(children: .ignore)
                            .accessibilityLabel(row.text)
                            .accessibilityValue(row.tag ?? row.name ?? "")
                            .accessibilityIdentifier(row.tag == nil ? "transcript.line" : "transcript.chat")
                            .id(row.id)
                        }
                        Color.clear.frame(height: 12).id(Self.end)
                    }
                    .padding(.horizontal, 12)
                }
                .onScrollPhaseChange { old, new, context in
                    let geometry = context.geometry
                    // His touch begins: nothing pulls the list to the end from under his finger until it rests.
                    if old == .idle, new == .tracking || new == .interacting {
                        endAtTouch = geometry.contentSize.height
                        held = true
                        return
                    }
                    guard new == .idle, old != .idle else { return }
                    // Where it rests, against the end as it was when the touch began (or as it is, if nearer).
                    let end = min(endAtTouch ?? geometry.contentSize.height, geometry.contentSize.height)
                    endAtTouch = nil
                    held = geometry.visibleRect.maxY < end - Self.endSlack
                    let rest = "transcript at rest from \(old): \(held ? "held" : "follows"), seen to "
                        + "\(Int(geometry.visibleRect.maxY)) of \(Int(end)) at the touch, "
                        + "\(Int(geometry.contentSize.height)) now"
                    feedLog.notice("\(rest, privacy: .public)")
                    if !held { reader.scrollTo(Self.end, anchor: .bottom) }
                }
                // Any growth, a new line or a name over one (`speakers`), is followed unless he is held back.
                .onScrollGeometryChange(for: CGFloat.self) { $0.contentSize.height } action: { old, new in
                    guard new > old else { return }
                    guard !held else {
                        feedLog.notice("transcript grew to \(Int(new)) pt, held where he left it")
                        return
                    }
                    reader.scrollTo(Self.end, anchor: .bottom)
                }
                .onAppear { reader.scrollTo(Self.end, anchor: .bottom) }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Theme.surface)
    }
}
