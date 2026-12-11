import SwiftUI

/// The lines the agent asks to say aloud (casual mode), newest last. Each waits for Atin's accept until it expires.
struct ProposalStack: View {
    let model: AppModel

    /// The tallest the stack grows before it scrolls, so the cards never cover the whole screen and every accept and
    /// dismiss stays one scroll away.
    static let maxHeight: CGFloat = 360

    var body: some View {
        VStack(spacing: 8) {
            if model.proposals.count > 1 {
                HStack {
                    Caption("\(model.proposals.count) asks waiting")
                        .accessibilityIdentifier("proposal.count")
                    Spacer()
                }
            }
            // Natural height up to the cap, then it scrolls. Overflow scrolls the older asks out of view, never the
            // newest: the stack opens at its end and follows each new ask there.
            ScrollViewReader { reader in
                ScrollView { cards }
                    .scrollBounceBehavior(.basedOnSize)
                    .defaultScrollAnchor(.bottom)
                    .frame(maxHeight: Self.maxHeight)
                    .fixedSize(horizontal: false, vertical: true)
                    .onChange(of: model.proposals.last?.id) { _, newest in
                        guard let newest else { return }
                        // Once the new card is laid out, so the scroll can find it.
                        Task { @MainActor in
                            withAnimation(.easeOut(duration: 0.2)) { reader.scrollTo(newest, anchor: .bottom) }
                        }
                    }
            }
        }
    }

    private var cards: some View {
        VStack(spacing: 8) {
            // (F61) An offer whose line is being said stays, its key reading STOP, until the line ends.
            ForEach(model.stageOffers) { proposal in
                ProposalCard(proposal: proposal, model: model)
            }
        }
    }
}

/// A line the agent asks to say aloud: SAY OUT LOUD (F61), then the six feedback items. It leaves at its `expires_at` or
/// its `proposal_closed` unsaid; once pressed, its key reads STOP, and it stays while its line waits for the voice or
/// is said, and leaves when the line ends or is stopped.
struct ProposalCard: View {
    let proposal: Proposal
    let model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Caption("\(proposal.agentName) · asks to say aloud", color: Theme.text)
                Spacer()
                // (F61) Not drawn once pressed: the line is being said.
                if proposal.answer == nil {
                    Ticking { now in
                        Caption("Expires \(Clock.mmss(proposal.expiresAt.timeIntervalSince(now) + 0.999))")
                    }
                }
            }
            Text("“\(proposal.text)”")
                .font(Theme.sans(19, .medium))
                .padding(.top, 8)
                .fixedSize(horizontal: false, vertical: true)
            SayOutLoudKey(id: proposal.id, model: model, pressed: proposal.answer == true)
                .padding(.top, 10)
            FeedbackKeys(id: proposal.id, model: model).padding(.top, 8)
        }
        .padding(14)
        .background(Theme.surface)
        .overlay(Rectangle().stroke(Theme.accent, lineWidth: 1))
        .accessibilityElement(children: .contain)
        .accessibilityLabel(proposal.text)
        .accessibilityIdentifier("proposal.\(proposal.id)")
        .onAppear { model.rendered(proposal.id) }
    }
}

/// (F61) The one key that starts speech (Atin, Dec 3, 10:16 AM: "a very clear button that has a speaker icon that says
/// say out loud ... Only whenever that's pressed does that happen"), on the stage's offer card and on a page's offer
/// (the design keeper's spec, Dec 3, 11:22 AM): the speaker mark and SAY OUT LOUD, dark on white, the card's full inner
/// width and 64 pt high (`proposal.<id>.accept`). From the press until the line ends, STOP in its place at its size:
/// accent ground, the accent keys' ink, END SESSION's square (`proposal.<id>.stop`); a tap before the sound keeps the
/// line from starting. Once over, the caller draws what became of it; an offer pressed and no longer saying (stopped
/// before its `speak` came) reads STOPPED here.
struct SayOutLoudKey: View {
    let id: String
    let model: AppModel
    /// Pressed (its proposal's `answer`): once not saying, it was stopped before the sound.
    var pressed = false
    /// Its height and SAY OUT LOUD's colours: the design keeper's second step (any card) draws it 44 high in the rating
    /// keys' look in the feed. STOP keeps the accent.
    var height: CGFloat = Self.height
    var ink: Color = Theme.invFg
    var ground: Color = Theme.invBg
    static let height: CGFloat = 64

    var body: some View {
        if model.offerSaying(id) {
            Button { model.stopOffer(id) } label: {
                label(words: "STOP", ink: Theme.onAccent, ground: Theme.accent) {
                    Rectangle().fill(Theme.onAccent).frame(width: 14, height: 14)
                }
            }
            .buttonStyle(PressDim())
            .accessibilityLabel("Stop")
            .accessibilityIdentifier("proposal.\(id).stop")
        } else if pressed {
            Text("STOPPED")
                .font(Theme.mono(15, .semibold))
                .tracking(15 * 0.06)
                .foregroundStyle(Theme.text2)
                .frame(maxWidth: .infinity, minHeight: height, maxHeight: height)
                .overlay(Rectangle().stroke(Theme.edge, style: StrokeStyle(lineWidth: 1, dash: [4, 3])))
        } else {
            Button { model.answer(id, accept: true) } label: {
                label(words: "SAY OUT LOUD", ink: ink, ground: ground) {
                    Image(systemName: "speaker.wave.2.fill").font(.system(size: 20, weight: .semibold))
                }
            }
            .buttonStyle(PressDim())
            .accessibilityLabel("Say out loud")
            .accessibilityIdentifier("proposal.\(id).accept")
        }
    }

    private func label(words: String, ink: Color, ground: Color, @ViewBuilder mark: () -> some View) -> some View {
        HStack(spacing: 10) {
            mark()
            Text(words).font(Theme.mono(20, .bold)).tracking(20 * 0.06).lineLimit(1).minimumScaleFactor(0.8)
        }
        .foregroundStyle(ink)
        .frame(maxWidth: .infinity, minHeight: height, maxHeight: height)
        .background(ground)
        .contentShape(Rectangle())
    }
}

/// (F61, the second step) SAY OUT LOUD on a card with text, its own text said aloud on his press (`say_aloud`; the
/// design keeper's spec, *Say out loud: one key*, "The second step"): on its page the offer's key, 64 high, dark on
/// white (`full.say`); in the feed the same mark and words in a row of their own, 44 high, in the rating keys' look
/// (their ground and edge, the text's ink, mono 12 bold), so three cards in view are not three white bars
/// (`card.<id>.say`). From the press until the line ends or is stopped, STOP in place at its size, in the accent
/// (`full.stop`, `card.<id>.stop`); then SAY OUT LOUD again. Off the record it is dimmed and takes no press.
struct CardSayKey: View {
    let id: String
    let model: AppModel
    /// In the feed (44, the rating keys' look), or on the card's page (64, white).
    var feed = false
    /// (SA4) Its identifiers' stem when not the feed's (`card.<id>`) or the page's (`full`): `reply.<id>` under an
    /// answer in a page's conversation, which draws it in the feed's look.
    var named: String? = nil
    static let feedHeight: CGFloat = 44

    private var height: CGFloat { feed ? Self.feedHeight : SayOutLoudKey.height }
    private var stem: String { named ?? (feed ? "card.\(id)" : "full") }

    var body: some View {
        if model.cardSaying(id) {
            Button { model.stopCard(id) } label: {
                face("STOP", ink: Theme.onAccent, ground: Theme.accent, edge: Theme.accent) {
                    Rectangle().fill(Theme.onAccent).frame(width: feed ? 11 : 14, height: feed ? 11 : 14)
                }
            }
            .buttonStyle(PressDim())
            .accessibilityLabel("Stop")
            .accessibilityIdentifier("\(stem).stop")
        } else {
            Button { model.sayCard(id) } label: {
                face("SAY OUT LOUD", ink: feed ? Theme.text : Theme.invFg, ground: feed ? Theme.surface : Theme.invBg,
                     edge: feed ? Theme.edge : Theme.invBg) {
                    Image(systemName: "speaker.wave.2.fill").font(.system(size: feed ? 14 : 20, weight: .semibold))
                }
            }
            .buttonStyle(PressDim())
            .disabled(!model.onRecord)
            .opacity(model.onRecord ? 1 : 0.35)
            // (SA7) Dimmed off the record, it takes the tap and does nothing: a tap there never falls through to the
            // card under it, which would open its page.
            .overlay {
                if !model.onRecord {
                    Color.clear.contentShape(Rectangle()).onTapGesture {}.accessibilityHidden(true)
                }
            }
            .accessibilityLabel("Say out loud")
            .accessibilityIdentifier("\(stem).say")
        }
    }

    private func face(_ words: String, ink: Color, ground: Color, edge: Color,
                      @ViewBuilder mark: () -> some View) -> some View {
        HStack(spacing: feed ? 8 : 10) {
            mark()
            Text(words)
                .font(Theme.mono(feed ? 12 : 20, .bold))
                .tracking((feed ? 12 : 20) * 0.06)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
        }
        .foregroundStyle(ink)
        .frame(maxWidth: .infinity, minHeight: height, maxHeight: height)
        .background(ground)
        .overlay(Rectangle().stroke(edge, lineWidth: 1))
        .contentShape(Rectangle())
    }
}
