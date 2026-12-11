import Foundation
import Observation

/// (w13) The Menu's settings, kept on the phone (`UserDefaults.standard`): each a key and two values, the first the
/// default (*(w18)* Volume has three, normal the default; *(w19)* Deep four, normal the default). A missing or unknown value is the default; FAMILIAR_RESET=1
/// clears them all. The launch environment wins
/// over a stored value, so the checks stay exact: FAMILIAR_CARDS over Cards, FAMILIAR_WORDS over Words, FAMILIAR_MODE
/// over Spoken lines. The agent picked on the start screen is remembered.
///
/// *(w20)* The Mixer's two lever sets, one per mode (`Levers`): `conversation` and `talk`, each kept whole as JSON
/// (`familiar.levers.conversation`, `familiar.levers.talk`). How many (`cards`), Deeper cards (`deep`) and Spoken lines
/// (`spoken`) live in them now. A phone with no set kept starts both from what it kept before w20, every other lever
/// as the server has it today, and keeps both at that launch, so nothing changes for him until he moves one (and a
/// change to one never reseeds the other); the talk set's Spoken lines is NEVER
/// (talk mode speaks no lines). The conversation set's three go to their keys from before w20 as well, so an older
/// build reads them as they are.
@MainActor @Observable
final class Settings {
    /// How the feed moves: one card under another, newest on top, or one card to a page sideways.
    enum Cards: String, CaseIterable { case vertical, sideways }
    /// The phone's own words as he speaks.
    enum Words: String, CaseIterable { case on, off }
    /// Whether the screen may lock while a session records.
    enum Screen: String, CaseIterable { case auto, on }
    /// Spoken lines: the agent asks first, or never asks to speak. *(w20)* A lever of the conversation's set, sent as
    /// `prefs` `spoken`; it no longer switches the session into talk mode (talk mode speaks no lines whatever it is).
    enum Spoken: String, CaseIterable, Codable, Sendable { case ask, never }
    /// *(w18)* A buzz when a new card comes (Atin, Dec 3: "Whenever there's a card, I want to get a vibration on the
    /// phone, optionally"): on by default.
    enum Buzz: String, CaseIterable { case on, off }
    /// *(w18)* How many cards he wants (Atin, Dec 3: "I want to be able to turn up the amount of cards I get"), sent to
    /// the session's server as `prefs` `cards`. Normal by default; drawn in this order.
    enum Volume: String, CaseIterable, Codable, Sendable { case fewer, normal, more }
    /// *(w19)* How often the deeper look's stronger model looks (Atin, Dec 4, 9:15 AM: "some mechanism for dialing up
    /// or down the stronger cards would be useful"), sent to the session's server as `prefs` `deep`. Normal by
    /// default; drawn in this order.
    enum Deep: String, CaseIterable, Codable, Sendable { case off, fewer, normal, more }

    static let keys = (cards: "familiar.cards", words: "familiar.words", screen: "familiar.screen",
                       spoken: "familiar.spoken", agent: "familiar.agent", buzz: "familiar.buzz",
                       volume: "familiar.volume", deep: "familiar.deep",
                       conversation: "familiar.levers.conversation", talk: "familiar.levers.talk")

    @ObservationIgnored private let store: UserDefaults

    var cards: Cards { didSet { keep(Self.keys.cards, cards.rawValue) } }
    var words: Words { didSet { keep(Self.keys.words, words.rawValue) } }
    var screen: Screen { didSet { keep(Self.keys.screen, screen.rawValue) } }
    var agent: Agent { didSet { keep(Self.keys.agent, agent.rawValue) } }
    var buzz: Buzz { didSet { keep(Self.keys.buzz, buzz.rawValue) } }
    /// *(w20)* The conversation's levers (casual mode) and the talk's. Changed only through `edit`.
    private(set) var conversation: Levers { didSet { if conversation != oldValue { keepLevers(.casual) } } }
    private(set) var talk: Levers { didSet { if talk != oldValue { keepLevers(.talk) } } }
    /// The mode a Start opens in: FAMILIAR_MODE's, else casual. *(w20)* Spoken lines no longer chooses it.
    let mode: Mode

    init(config: LaunchConfig, store: UserDefaults = .standard) {
        self.store = store
        if config.reset {
            for key in [Self.keys.cards, Self.keys.words, Self.keys.screen, Self.keys.spoken, Self.keys.agent,
                        Self.keys.buzz, Self.keys.volume, Self.keys.deep, Self.keys.conversation, Self.keys.talk] {
                store.removeObject(forKey: key)
            }
        }
        // A value the launch environment gives is what shows; a tap still changes it, and is kept.
        let words: Words? = switch config.words {
        case .off: .off
        case .device, .relay: config.wordsGiven ? .on : nil
        }
        cards = config.cards.flatMap(Cards.init(rawValue:)) ?? Self.read(store, Self.keys.cards) ?? .vertical
        // (Dec 6, Atin) Words as you speak is no longer in the Menu: always on, whatever the phone kept, unless the
        // launch environment turns it off.
        self.words = words ?? .on
        screen = Self.read(store, Self.keys.screen) ?? .auto
        agent = Self.read(store, Self.keys.agent) ?? .gregorovich
        buzz = Self.read(store, Self.keys.buzz) ?? .on
        mode = config.mode ?? .casual
        // (w20) Each set as kept; else from what the phone kept before the Mixer, and kept at once: the conversation's
        // writes the keys from before w20 at its first change, which must not reseed a talk set never kept (Merge's
        // verifier on 219c5177: Deeper cards OFF in NEW CARDS turned the untouched talk set's OFF at the next launch).
        let volume: Volume = Self.read(store, Self.keys.volume) ?? .normal
        let deep: Deep = Self.read(store, Self.keys.deep) ?? .normal
        let keptConversation = Self.levers(store, Self.keys.conversation)
        let keptTalk = Self.levers(store, Self.keys.talk)
        var conversation = keptConversation
            ?? Levers(cards: volume, deep: deep, spoken: Self.read(store, Self.keys.spoken) ?? .ask)
        var talk = keptTalk ?? Levers(cards: volume, deep: deep, spoken: .never)
        talk.spoken = .never
        if keptConversation == nil { Self.keep(store, conversation, Self.keys.conversation) }
        if keptTalk == nil { Self.keep(store, talk, Self.keys.talk) }
        // FAMILIAR_MODE shows in Spoken lines, as before w20.
        if let given = config.mode { conversation.spoken = given == .talk ? .never : .ask }
        self.conversation = conversation
        self.talk = talk
    }

    /// Spoken lines as the Menu shows it: the conversation's (*(w20)* talk mode never asks to speak).
    var spoken: Spoken {
        get { conversation.spoken }
        set { edit(.casual) { $0.spoken = newValue } }
    }

    /// *(w20)* The levers of `mode`'s set.
    func levers(_ mode: Mode) -> Levers { mode == .talk ? talk : conversation }

    /// *(w20)* What goes while `mode` is live: its set's `prefs` and its gate's `decide` `by`. The writer and the gate
    /// go only once he has set one in either set (the lever, or a preset for the gate): an untouched Mixer leaves the
    /// server's own in force (FAMILIAR_COMPOSE_MODEL, FAMILIAR_DECIDE_BY; Merge's verifier on 219c5177). Once one is
    /// set, each mode sends its own, the shown default (Opus, on) where its set never set it, so START TALK and END
    /// still put each mode's back.
    func sent(_ mode: Mode) -> (prefs: String, decide: String?) {
        let set = levers(mode)
        let writing = conversation.writer != nil || talk.writer != nil
        let gating = conversation.gate != nil || talk.gate != nil
        return (set.prefs(writing: writing), gating ? set.decide : nil)
    }

    /// *(w20)* Changes `mode`'s set and keeps it; the talk set's Spoken lines stays NEVER.
    func edit(_ mode: Mode, _ change: (inout Levers) -> Void) {
        var set = levers(mode)
        change(&set)
        if mode == .talk {
            set.spoken = .never
            if set != talk { talk = set }
        } else if set != conversation {
            conversation = set
        }
    }

    private func keep(_ key: String, _ value: String) {
        store.set(value, forKey: key)
    }

    /// *(w20)* A set kept whole; the conversation's How many, Deeper cards and Spoken lines under their keys from
    /// before w20 too.
    private func keepLevers(_ mode: Mode) {
        let set = levers(mode)
        Self.keep(store, set, mode == .talk ? Self.keys.talk : Self.keys.conversation)
        guard mode == .casual else { return }
        keep(Self.keys.volume, set.cards.rawValue)
        keep(Self.keys.deep, set.deep.rawValue)
        keep(Self.keys.spoken, set.spoken.rawValue)
    }

    private static func keep(_ store: UserDefaults, _ set: Levers, _ key: String) {
        if let data = try? JSONEncoder().encode(set) { store.set(String(decoding: data, as: UTF8.self), forKey: key) }
    }

    private static func levers(_ store: UserDefaults, _ key: String) -> Levers? {
        store.string(forKey: key).flatMap { try? JSONDecoder().decode(Levers.self, from: Data($0.utf8)) }
    }

    private static func read<T: RawRepresentable>(_ store: UserDefaults, _ key: String) -> T? where T.RawValue == String {
        store.string(forKey: key).flatMap(T.init(rawValue:))
    }
}
