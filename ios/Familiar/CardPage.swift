import SwiftUI

/// (w13) A card's page, the whole screen (Atin, Dec 2: "the card view can be full screen and it can hide the menu and
/// recording ... a real zoom in"): a bar (✕ CLOSE, STOP while a line is said, what the card is), the card in full
/// (`CardBody`) and its conversation, which scroll; *(D2)* its feedback keys pinned under them, and a box to type in at
/// the foot. The keyboard comes up by itself only on a page the band's CHAT key opened (and CHAT's empty page): a card
/// tapped open is read first. Nothing on it says it is recording; paused, the striped frame runs round it and the box
/// says nothing is sent. With no card (CHAT on the listening page) it is an empty page: what he sends becomes a card of
/// its own in the feed.
///
/// Identifiers: `full.card`, `full.close`, `full.asks`, `full.kind`; `chat.field`, `chat.send`, `chat.message.<n>`
/// (label its text, value `you`, `listener` or `notice`), `chat.status`, `chat.again`.
struct CardPage: View {
    /// The card's key, or nil for a conversation of its own not yet begun.
    let key: String?
    let model: AppModel
    let close: () -> Void
    /// *(w16)* A person given from the programme (a name on the Schedule), not a card of the feed: a person's page and
    /// no card. Label `PERSON` with no time, no rating keys, the keyboard down; in a live session the box, whose line
    /// belongs to no card (CHAT's path); on the start screen no box, no recording key and no MY CARD (no session).
    var given: Card? = nil

    @FocusState private var typing: Bool
    /// The page has appeared once: coming back to it (from the Safari view of a link) leaves the keyboard down.
    @State private var opened = false
    @State private var draft = ""
    /// *(w22 D3)* The last item this page sent for the Captain, whose state the box's line says.
    @State private var sentRef: String?
    /// The keyboard on its way up after a page opened to type; SEND and leaving the page call it off.
    @State private var focusing: Task<Void, Never>?
    /// *(w22 D3)* The box's FEEDBACK key is on. Kept in the model with the page's draft, so a line written for the
    /// Captain is still his when the page is closed and opened again.
    private var toCaptain: Bool { model.draftsForCaptain.contains(draftKey) }

    private var card: Card? { given ?? key.flatMap(model.card(for:)) }
    private var thread: ChatThread? { given != nil ? nil : key.flatMap { model.threads[$0] } }
    private var draftKey: String { key ?? AppModel.newChat }

    var body: some View {
        VStack(spacing: 0) {
            bar
            ScrollViewReader { reader in
                ScrollView {
                    VStack(alignment: .leading, spacing: 0) {
                        if let card, let key {
                            // (w16) MY CARD needs a session to aim it from: a page from the start screen's Schedule
                            // has none.
                            CardBody(card: card, model: model, key: key, myCard: given == nil || model.screen == .live)
                            // (F61, the second step) SAY OUT LOUD under the card's text, the offer's key. *(train 41)* Not on
                            // a person given from the Schedule: that page is no card of the feed.
                            if given == nil && !model.isEarlier(key) && model.aloud(card) {
                                CardSayKey(id: card.id, model: model).padding(.top, 20)
                            }
                            // (D2) The rating keys are pinned at the page's foot, over the box (`rating`).
                        } else {
                            Caption("A conversation of its own", size: 11, color: Theme.accent)
                            Text("Ask \(model.agent.displayName) anything. What you send becomes a card in the feed, the newest.")
                                .font(Theme.sans(17))
                                .foregroundStyle(Theme.text2)
                                .fixedSize(horizontal: false, vertical: true)
                                .padding(.top, 8)
                        }
                        conversation
                        Color.clear.frame(height: 1).id("end")
                    }
                    .padding(.horizontal, 16)
                    .padding(.top, 14)
                    .padding(.bottom, 16)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                // (D2) A long card's words run under the foot: the bar flashes as the page opens, so he sees there is
                // more to scroll.
                .scrollIndicatorsFlash(onAppear: true)
                .scrollDismissesKeyboard(.immediately)
                .simultaneousGesture(TapGesture().onEnded { typing = false })
                .onChange(of: thread?.messages.count) {
                    withAnimation(.easeOut(duration: 0.2)) { reader.scrollTo("end", anchor: .bottom) }
                }
                .onChange(of: typing) { _, up in
                    // With the keyboard up the body has 280 pt: with a conversation, it holds the last message.
                    if up, thread?.messages.isEmpty == false { reader.scrollTo("end", anchor: .bottom) }
                }
                // *(d3, F2)* The keyboard can shorten the page after the box takes the focus as well as before: which
                // comes first is the layout's timing, and a scroll made at the old height leaves the last message
                // under the keyboard (Merge's train 101c, `w16_chat_offer`). So once the page is shorter while he
                // types, it goes to the end again. Scrolling puts the keyboard down, so this never fights his scroll.
                .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { old, new in
                    if typing, new < old, thread?.messages.isEmpty == false { reader.scrollTo("end", anchor: .bottom) }
                }
            }
            // (D2) The rating keys, pinned under the scrolling words: never scrolled away under a long card.
            rating
            // (w16) From the Schedule, the box only in a live session: what is sent there belongs to no card and
            // starts a conversation of its own, as CHAT's does.
            if given == nil || model.screen == .live { composer }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Theme.surface)
        .accessibilityElement(children: .contain)
        .accessibilityLabel(card?.subject ?? "A conversation of its own")
        .accessibilityValue(card?.id ?? "new")
        .accessibilityIdentifier("full.card")
        .onAppear {
            feedLog.notice("page \(key ?? "new", privacy: .public) appeared, on the record \(model.onRecord)")
            draft = model.drafts[draftKey] ?? ""
            // (w22 D3) A key left on with nothing written is off at the next opening: only words keep it.
            if !opened, draft.isEmpty { model.draftsForCaptain.remove(draftKey) }
            guard !opened, given == nil else { return }
            opened = true
            // (w16) The conversation SEND on a person's page from the Schedule opened: SEND put the keyboard down so the
            // answer has room, and it stays down, as after CHAT's own SEND (Fable's review of f1b11ca, 4).
            if let key, model.quietPage == key {
                model.quietPage = nil
                return
            }
            // (D2) A card's page opens to be read: the keyboard comes up only at his tap in the box. *(w22)* A page
            // opened to type, by the band's CHAT key (a card's, or CHAT's empty one), has the cursor in the box and the
            // keyboard up at once (never off the record).
            let toType = key == nil || model.typingPage == key
            model.typingPage = nil
            guard toType else { return }
            if model.onRecord {
                focusing = Task { @MainActor in
                    try? await Task.sleep(for: .milliseconds(model.config.still ? 0 : 280))
                    if !Task.isCancelled, model.onRecord { typing = true }
                }
            }
        }
        .onDisappear { focusing?.cancel() }
        .onChange(of: draft) { _, text in model.drafts[draftKey] = text.isEmpty ? nil : text }
        // Off the record from the page: the keyboard goes down and the box is off, a typed line kept in it. Back on,
        // the box works and the keyboard stays down until he taps it.
        .onChange(of: model.onRecord) { _, on in
            feedLog.notice("page \(key ?? "new", privacy: .public): on the record \(on), typing \(typing)")
            // Both ways: a focus cleared on a field that is being turned off can come back when it is turned on.
            typing = false
            Task { @MainActor in typing = false }
        }
    }

    // MARK: the bar

    private var bar: some View {
        HStack(spacing: 12) {
            Button(action: closePage) {
                HStack(spacing: 10) {
                    Image(systemName: "xmark").font(.system(size: 12, weight: .bold))
                    Text("CLOSE").font(Theme.mono(13, .bold)).tracking(0.78)
                }
                .foregroundStyle(Theme.invFg)
                .frame(width: 118, height: 40)
                .background(Theme.invBg)
                .contentShape(Rectangle())
            }
            .buttonStyle(PressDim())
            .accessibilityLabel("Close")
            .accessibilityIdentifier("full.close")
            Spacer(minLength: 0)
            // STOP takes the label's place while a line is said, as it takes the thinking mark's in the top line.
            if model.speechOn {
                StopKey(model: model, width: 64, height: 32)
            } else {
                label
                    .frame(maxWidth: BarTag.maxWidth, alignment: .trailing)
            }
        }
        .padding(.horizontal, 12)
        .frame(height: 56)
        // The recording key, centred on the screen in the same column as the top line's: one tap goes off the
        // record from a card's page too (the Captain, Dec 3, 12:19 AM), and the page stays open. The top line is out
        // of the tree under a page, so `record.toggle` is this one. (w16) Not on a page from the start screen's
        // Schedule: there is no session to record.
        .overlay { if given == nil || model.screen == .live { RecordToggle(model: model, height: 56) } }
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.edge).frame(height: 1) }
    }

    /// ✕ CLOSE, and a tap on a bar tag: the keyboard goes down first, so the feed comes back at its whole height.
    private func closePage() {
        typing = false
        close()
    }

    /// What the card is and when; PAUSED off the record; that something waits on the stage, as a tag that closes the
    /// page.
    @ViewBuilder
    private var label: some View {
        if given != nil, model.screen != .live {
            // (w16) A person's page from the start screen's Schedule: no session, so nothing one left behind (off the
            // record at its End, an ask still waiting) is said here (Fable's review of f1b11ca, 3).
            Caption("Person", size: 11)
                .lineLimit(1)
                .accessibilityIdentifier("full.kind")
        } else if model.askWaiting {
            // (w15) An ask for no AIs waits for his answer in the feed, and Familiar keeps hearing until then: said
            // before every other reading.
            Caption(RulesText.waiting, size: 11, color: Theme.accent)
                .lineLimit(1)
                .accessibilityIdentifier("full.leave_ask")
        } else if model.unseenRecorders > 0 {
            // (w12, w13) Another session records unseen: said before every other reading (spec 94c09bd).
            BarTag(words: "\(model.unseenRecorders + 1) sessions · close", action: closePage)
                .accessibilityValue("\(model.unseenRecorders + 1)")
                .accessibilityIdentifier("full.sessions")
        } else if !model.onRecord, model.noAIs != nil {
            // (w15) Off for a speaker's request: the page covers the band, so its label says why.
            Caption(RulesText.page, size: 11, color: Theme.accent)
                .lineLimit(1)
                .accessibilityIdentifier("full.noais")
        } else if !model.onRecord {
            Caption("Paused", size: 11, color: Theme.accent)
                .lineLimit(1)
                .accessibilityIdentifier("full.kind")
        } else if model.asksElsewhere(thread?.messages ?? []) {
            // (w16) Only for a line the room's agent offers on the stage: one offered in answer to his line on this
            // page waits in its conversation, with its own SAY IT. A tap lands him on the stage, where Say it is.
            BarTag(words: "Ask waiting · close", action: closePage)
                .accessibilityIdentifier("full.asks")
        } else if given != nil {
            // (w16) A person's page and no card: no time (the keeper's second mail, Dec 3, 10:46 AM).
            Caption("Person", size: 11)
                .lineLimit(1)
                .accessibilityIdentifier("full.kind")
        } else {
            let words = card.map { "\($0.person != nil ? "Person" : $0.heading) · \(Clock.hm($0.emittedAt))" } ?? "New chat"
            Caption(words, size: 11)
                .lineLimit(1)
                .accessibilityIdentifier("full.kind")
        }
    }

    // MARK: the conversation

    @ViewBuilder
    private var conversation: some View {
        if let thread, !thread.messages.isEmpty {
            VStack(alignment: .leading, spacing: 8) {
                Caption("Conversation", size: 11, color: Theme.accent)
                    .padding(.top, 22)
                ForEach(Array(thread.messages.enumerated()), id: \.element.id) { index, message in
                    row(message, index)
                }
                if thread.waiting != nil {
                    status(thread)
                }
            }
        }
    }

    /// (w13) A message's head: `You → GREGOROVICH · 14:28` over his question, `GREGOROVICH · 14:28` over a reply; the
    /// agent kept with the message, or `fallback` (the screen's) for one kept before authors were.
    static func head(_ message: ChatMessage, fallback: Agent) -> String {
        let who = (message.author ?? fallback).displayName
        let time = Clock.hm(message.at)
        return message.role == .you ? "You → \(who) · \(time)" : "\(who) · \(time)"
    }

    @ViewBuilder
    private func row(_ message: ChatMessage, _ index: Int) -> some View {
        if let person = message.person, message.role == .agent {
            // (w21) A note typed in CHAT, answered with the person's card: them, their notes, and NOTE.
            ThreadPersonRow(message: message, person: person, index: index, model: model)
        } else if let offer = message.strike {
            // (d3) An ask to strike he typed, answered with an offer: its words, then STRIKE (`strike.offer`).
            ThreadStrikeRow(message: message, offer: offer, index: index, model: model)
        } else if let state = model.offerState(message) {
            offerRow(message, index, state)
        } else if let id = model.aloudReply(message) {
            // (SA4) An answer to his CHAT that is a sentence for the room: SAY OUT LOUD under it, as under a card in
            // the feed (`reply.<id>.say`, STOP `reply.<id>.stop`).
            VStack(alignment: .leading, spacing: 8) {
                plainRow(message, index)
                CardSayKey(id: id, model: model, feed: true, named: "reply.\(id)")
            }
        } else {
            plainRow(message, index)
        }
    }

    private func plainRow(_ message: ChatMessage, _ index: Int) -> some View {
        let you = message.role == .you
        let head = Self.head(message, fallback: model.agent)
        return VStack(alignment: .leading, spacing: 3) {
            Caption(head, size: 10.5, color: Theme.text2)
                .frame(height: 18)
            if message.role == .notice {
                Text("No answer: \(message.text)")
                    .font(Theme.sans(16))
                    .foregroundStyle(Theme.accent)
                    .fixedSize(horizontal: false, vertical: true)
                if index == (thread?.messages.count ?? 0) - 1, let key {
                    Button("Ask again") { model.askAgain(key) }
                        .buttonStyle(FlatButtonStyle(height: 34))
                        .frame(width: 140)
                        .disabled(!model.onRecord)
                        .accessibilityIdentifier("chat.again")
                        .padding(.top, 4)
                }
            } else {
                Text(RichText.plain(message.text))
                    .font(Theme.sans(16))
                    .foregroundStyle(Theme.text)
                    .fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
            }
        }
        .padding(.horizontal, 12)
        .padding(.top, 7)
        .padding(.bottom, 10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(you ? Theme.surface : Theme.chip)
        .overlay(Rectangle().stroke(Theme.edge, lineWidth: 1))
        .padding(.leading, you ? 44 : 0)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(message.text)
        .accessibilityValue(you ? "you" : message.role == .notice ? "notice" : "listener")
        .accessibilityIdentifier("chat.message.\(index)")
    }

    /// (w16) A line the agent asks to say aloud in answer to his, in the conversation where his line was (Atin, Dec 3:
    /// "when you say say it, I don't see tap say it"): its words large, then (F61) SAY OUT LOUD, the stage's key, while
    /// it waits (2 minutes, the server's `--typed-proposal-ttl`), with its time left under it; STOP in its place from
    /// the press until the line ends. Afterwards the key's place says what became of it, at the same height, so
    /// nothing under it moves.
    private func offerRow(_ message: ChatMessage, _ index: Int, _ state: AppModel.OfferState) -> some View {
        let waiting: Proposal? = if case .waiting(let proposal) = state { proposal } else { nil }
        let open = waiting != nil || state == .saying
        return VStack(alignment: .leading, spacing: 0) {
            Caption("\(Self.head(message, fallback: model.agent)) · \(open ? "asks" : "asked") to say aloud",
                    size: 10.5, color: open ? Theme.accent : Theme.text2)
                .lineLimit(1)
                .frame(height: 18)
            Text("“\(message.text)”")
                .font(Theme.sans(22, .medium))
                .foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
                .padding(.top, 6)
            offerKey(state, offer: message.offer ?? "", index)
                .padding(.top, 12)
            // The time left, under the key at the right; its line stays when the offer is over, so nothing moves.
            HStack(spacing: 0) {
                Spacer(minLength: 0)
                if let waiting {
                    Ticking { now in
                        Caption("Expires \(Clock.mmss(waiting.expiresAt.timeIntervalSince(now) + 0.999))", size: 10.5)
                    }
                }
            }
            .frame(height: 18)
            .padding(.top, 6)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.chip)
        .overlay(Rectangle().stroke(open ? Theme.accent : Theme.edge, lineWidth: open ? 2 : 1))
        .accessibilityElement(children: .contain)
        .accessibilityLabel(message.text)
        .accessibilityValue("listener")
        .accessibilityIdentifier("chat.message.\(index)")
    }

    /// (w16, F61) SAY OUT LOUD (`proposal.<id>.accept`, the stage's key and accept: `react` keep, and the stage's
    /// speech path) while the line waits; STOP (`proposal.<id>.stop`) from the press until the line ends; then SAID
    /// ALOUD, STOPPED or NOT SAID. `chat.offer.<n>` holds it, its value `waiting`, `saying`, `said`, `stopped` or `over`.
    private func offerKey(_ state: AppModel.OfferState, offer: String, _ index: Int) -> some View {
        let height = SayOutLoudKey.height
        // One container (a Group would hand its identifier to the key inside it).
        return ZStack {
            switch state {
            case .waiting(let proposal):
                SayOutLoudKey(id: proposal.id, model: model)
            case .saying:
                SayOutLoudKey(id: offer, model: model, pressed: true)
            default:
                Text(Self.offerWords(state))
                    .font(Theme.mono(15, .semibold))
                    .tracking(15 * 0.06)
                    .foregroundStyle(Theme.text2)
                    .frame(maxWidth: .infinity, minHeight: height, maxHeight: height)
                    .overlay(Rectangle().stroke(Theme.edge, style: StrokeStyle(lineWidth: 1, dash: [4, 3])))
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Self.offerWords(state))
        .accessibilityValue(Self.offerValue(state))
        .accessibilityIdentifier("chat.offer.\(index)")
    }

    static func offerWords(_ state: AppModel.OfferState) -> String {
        switch state {
        case .waiting: "SAY OUT LOUD"
        case .saying: "STOP"
        case .said: "SAID ALOUD"
        case .stopped: "STOPPED"
        case .over: "NOT SAID"
        }
    }

    static func offerValue(_ state: AppModel.OfferState) -> String {
        switch state {
        case .waiting: "waiting"
        case .saying: "saying"
        case .said: "said"
        case .stopped: "stopped"
        case .over: "over"
        }
    }

    /// While an answer is on its way: `GREGOROVICH · THINKING · 0:02`, in a dashed row. (w13) The time shows only while
    /// it runs (out on a live link, on the record); before, the row says what it waits for: `WAITING FOR THE LINK`,
    /// `SENDING` or `PAUSED`.
    private func status(_ thread: ChatThread) -> some View {
        Ticking { now in
            let who = (thread.messages.last { $0.role == .you }?.author ?? model.agent).displayName
            let word = model.waitWord(for: thread.waiting)
            let words = thread.since.map { "\(who) · \(word) · \(Clock.mmss(now.timeIntervalSince($0)))" }
                ?? "\(who) · \(word)"
            HStack(spacing: 8) {
                Rectangle().fill(Theme.accent).frame(width: 8, height: 8)
                Caption(words, size: 11, color: Theme.text)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 12)
            .frame(height: 38)
            .overlay(Rectangle().stroke(Theme.edge, style: StrokeStyle(lineWidth: 1, dash: [4, 3])))
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(words)
            .accessibilityIdentifier("chat.status")
        }
    }

    // MARK: the rating keys

    /// (D2) The card's rating keys at the page's foot, over the box, on the page's ground under a rule: a long card's
    /// words scroll above them and they stay in view, one height whatever is chosen. Not on his own words or a person
    /// given from the Schedule, as before; and not while he types, when the keyboard's room goes to the conversation.
    /// Identifiers as before (`feedback.<id>.like` ...); the row `full.rating`.
    @ViewBuilder
    private var rating: some View {
        if let card, let key, !card.isOwn, given == nil, !typing {
            FeedbackKeys(id: key, model: model,
                         tag: model.isEarlier(key) ? "earlier.\(key.replacingOccurrences(of: "/", with: "."))" : nil)
                .padding(.horizontal, 16)
                .padding(.top, 10)
                .padding(.bottom, 8)
                .background(Theme.surface)
                .overlay(alignment: .top) { Rectangle().fill(Theme.edge).frame(height: 1) }
                .accessibilityElement(children: .contain)
                .accessibilityIdentifier("full.rating")
        }
    }

    // MARK: the box

    /// Three lines of 17 pt, then who answers, FEEDBACK and SEND. Off the record it says nothing is sent, and nothing
    /// is, but for *(w22 D3)* FEEDBACK: with it on, what he sends is a line for the Captain, with this page's card (CHAT's
    /// pages have none), and it goes off the record too. Identifier `chat.feedback`, value `on` or `off`.
    private var composer: some View {
        let on = model.onRecord || toCaptain
        let subject = card.map { $0.person?.name ?? "this card" }
        let prompt = toCaptain ? Self.feedbackWords(subject: attached == nil ? nil : subject)
            : Self.boxWords(onRecord: on, own: card?.isOwn == true, subject: subject, given: given != nil)
        let sent = sentRef.flatMap { model.captainBox.item($0) }
        let line = model.captainBox.writeFailed && toCaptain ? "Not saved: SEND again"
            : toCaptain ? "To the Captain" : draft.isEmpty ? sent?.shortLine : nil
        return VStack(spacing: 6) {
            TextField("", text: $draft, prompt: Text(prompt).foregroundStyle(Theme.dim), axis: .vertical)
                .font(Theme.sans(17))
                .lineLimit(3, reservesSpace: true)
                .focused($typing)
                .disabled(!on)
                .padding(.horizontal, 10)
                .padding(.vertical, 7)
                .background(Theme.field)
                .overlay(Rectangle().stroke(typing ? Theme.ink : Theme.edge, lineWidth: 1))
                .accessibilityIdentifier("chat.field")
            HStack(spacing: 10) {
                Caption(line ?? "\(model.agent.displayName) answers", size: 10.5,
                        color: line == nil ? Theme.text2 : Theme.accent)
                    .lineLimit(1)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .accessibilityLabel(line ?? "\(model.agent.displayName) answers")
                    .accessibilityIdentifier("chat.to")
                Button("FEEDBACK") {
                    let on = !toCaptain
                    if on { model.draftsForCaptain.insert(draftKey) } else { model.draftsForCaptain.remove(draftKey) }
                    // A tap on it is a tap to write, off the record too (the box is turned on by then).
                    focusing?.cancel()
                    Task { @MainActor in typing = on }
                }
                // Its capitals are written out: the style's would turn its value `on` to `ON` too.
                // On, it is filled with the accent, as its line beside it: never mistaken for SEND next to it.
                .buttonStyle(FlatButtonStyle(accent: toCaptain, height: 36, uppercase: false))
                .frame(width: 104)
                .accessibilityLabel("Feedback")
                .accessibilityValue(toCaptain ? "on" : "off")
                .accessibilityIdentifier("chat.feedback")
                Button("Send", action: send)
                    .buttonStyle(FlatButtonStyle(inverted: true, height: 36))
                    .frame(width: 84)
                    .disabled(!on || draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    .accessibilityIdentifier("chat.send")
            }
            .frame(height: 36)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(Theme.surface)
        .overlay(alignment: .top) { Rectangle().fill(typing ? Theme.ink : Theme.edge).frame(height: 1) }
    }

    /// The box's words (the prototype's): his own conversation asks a follow-up, a card is asked about, the empty
    /// page anything. *(w16)* A person's page from the Schedule is asked about by name, on one line (`given`: a long
    /// name is cut with `…`).
    nonisolated static func boxWords(onRecord: Bool, own: Bool, subject: String?, given: Bool) -> String {
        if !onRecord { return "Off the record · nothing is sent" }
        if own { return "Ask a follow-up" }
        guard let subject else { return "Ask anything" }
        return "Ask about \(given && subject.count > 28 ? String(subject.prefix(27)) + "…" : subject)"
    }

    /// *(w22 D3)* The card a line for the Captain carries: this page's, but on CHAT's pages (none yet, or a conversation
    /// of his own).
    private var attached: Card? { card?.kind == "chat" ? nil : card }

    /// *(w22 D3)* The box's words with FEEDBACK on.
    nonisolated static func feedbackWords(subject: String?) -> String {
        subject.map { "Feedback on \($0.count > 28 ? String($0.prefix(27)) + "…" : $0)" } ?? "Feedback for the Captain"
    }

    /// SEND: the question goes with the card as its subject, and the keyboard goes down so the answer has room.
    private func send() {
        focusing?.cancel()
        if toCaptain {
            // (w22 D3) Kept and on its way on a link of its own; the key goes off, so the next line is the agent's.
            guard let ref = model.sendFeedback(draft, about: attached, on: key) else { return }
            sentRef = ref
            model.draftsForCaptain.remove(draftKey)
            model.drafts[draftKey] = nil
        } else if let given {
            // (w16) From the Schedule a line belongs to no card: CHAT's path, saying whose page it was typed on. Its
            // conversation's page then shows, in the feed's place, so the page and the Schedule give way to it.
            guard model.askAbout(given.person?.name ?? "", draft) else { return }
            model.drafts[draftKey] = nil
        } else {
            guard model.ask(draft, on: key) else { return }
        }
        draft = ""
        typing = false
    }
}

/// (w16) A bar label that ends `· CLOSE`, drawn as a tag so it is seen (the design keeper, Dec 3, 10:43 AM: "He did not
/// see it at 11 pt"): the accent's ground, the accent keys' dark ink, mono 11 bold capitals, 28 pt high with 8 pt of
/// ground each side. A tap does what ✕ CLOSE does; what takes it is the tag's width and the bar's whole height. One
/// view for every such label (a card's page: `ASK WAITING · CLOSE`, `2 SESSIONS · CLOSE`; W15's `LEAVE? · CLOSE`).
struct BarTag: View {
    /// (CO3) The widest a bar's label, and so a tag, may be: its left edge clear of the recording key's 72 pt centred
    /// in the bar (ending at x 237 on a 402 pt screen), whose overlay would take a tap at the tag's left edge.
    static let maxWidth: CGFloat = 150
    let words: String
    var barHeight: CGFloat = 56
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(words.uppercased())
                .font(Theme.mono(11, .bold))
                .tracking(11 * 0.06)
                .lineLimit(1)
                .minimumScaleFactor(0.85)
                .foregroundStyle(Theme.onAccent)
                .padding(.horizontal, 8)
                .frame(height: 28)
                .background(Theme.accent)
                .frame(height: barHeight)
                .contentShape(Rectangle())
        }
        .buttonStyle(PressDim())
    }
}
