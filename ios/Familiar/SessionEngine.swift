@preconcurrency import AVFoundation
import Foundation
import os
#if canImport(UIKit)
import UIKit
#endif

/// The phone's side of one session: its local recording, the WebSocket to the server, and the order things go out
/// in. Every mutable field is touched only on `queue`; the UI hears back through `AppModel` on the main actor.
///
/// Audio: every sample the input delivers while recording is appended to the local file first, then sent from that
/// file in frames (8-byte big-endian sample index, then PCM). After a dropout the engine resumes the session and
/// re-sends from the server's `next_sample`. Control messages wait in `outbox` behind a sample barrier, so `ai_out`
/// follows exactly the audio recorded before it.
///
/// Local first: the recording begins at the Start tap, link or no link. `start` carries a `start_id` that stays the
/// same on every retry, so a lost `started` reattaches the same server session. End is kept in the local session
/// (`end_sample`): capture stays closed, and `stop` goes once that sample is acked, again on every new link until
/// `stopped` arrives, across relaunches too. *(w12)* The server may ask for that End (`end`, from `familiar stop`); the
/// hellos say this app takes it (`accepts_end`), and it ends the session exactly as End does.
///
/// A relaunched session appends nothing to its file until the server has settled its gates: the input's samples wait
/// in memory. A company consent tapped while the server could not hear it is kept on disk as pending and goes before
/// any audio on the next link whose first `status` does not already carry it.
///
/// Atin's off-the-record, back-on and mode taps are intents (`LocalSession.Intent`): kept on disk at the tap with
/// the recording's length as their boundary, sent after the audio before it, again on every new link and after a
/// relaunch, and cleared only when the server confirms them. A tap made while a relaunch holds its audio takes its
/// place among what is held and goes when that audio is written.
///
/// The engine alone reads the server's gate (`status.ai_out`, events `ai_out`/`ai_in`) and tells the screen. A report
/// that matches his oldest unconfirmed tap confirms it; while any tap of his waits, no report overrides it (it is from
/// before his taps, or confirms one). Only a change the phone did not ask for is a viewer's, and it is followed.
/// *(w15, review of 49b7993)* It alone reads why the session is off for no AIs too (`noAIsEchoed`, `status`), for the
/// same reason: only it knows which taps the server has not answered.
///
/// A pause made elsewhere (the web panel, a lens) that the phone could not hear keeps the phone writing: never lose
/// audio. `resumed` (or a reattaching `started`) names every pause the phone may have missed as wall-time spans
/// (`paused_spans`); the local session keeps the wall time of every chunk it records, so exactly the samples inside
/// each span (widened by 0.25 s) leave the file at once, before anything is sent, and nothing outside them. A pause
/// heard live as an `ai_out` event the phone did not ask for is cut the same way from the event's time. Off the record
/// wins, retroactively. A removal whose file write fails stays pending on disk: nothing past its first span is sent,
/// confirmed or stopped until a retry finishes it.
///
/// Nothing goes on a link before its first `status`: the server's gate is known before any audio or message.
///
/// Feedback (w7, a `react` with a `ref`; *(w14)* an `energy_feedback` with one) is kept here, in memory, until the
/// server answers it: its event (`react`, `energy_feedback`) or an `error`, by its ref. Until then it goes again on
/// every new link, ahead of everything else (so ahead of `stop`), and every `answerWait` on a live one; the server
/// records each ref once.
///
/// *(w13)* So is each question he types on a page (a `say` with its `ref`), until something settles it: a `card` or
/// `proposal` carrying its ref (in `ref` or `refs`), an `error` naming it, or the screen giving up on it (`forget`). It
/// goes again with the same ref on every new link (once per link), after his taps; the server never asks a ref twice
/// and answers a repeat with what settled it. Each keeps the barrier it was first queued at and goes again after the
/// audio before it: a new link may resend audio from an earlier sample. The screen hands a relaunch its questions from
/// the feed it kept. An ended session asks nothing more: End drops them, and the next Start says so on their cards.
///
/// *(w13)* So is each MORE (a `more` with a card's `id`) until its `more` comes back, with text or an error, or the
/// screen gives up on it: a link that drops takes its answer with it, and the server answers a repeat with the answer
/// it wrote or is writing. End drops them too.
///
/// The phone's own words (w6): every chunk recorded on the record also goes, after the file, to a recognizer run
/// (`LiveWords.swift`) that starts with the first such chunk and stops the moment recording does (off the record, an
/// end, a missing consent). What it hears goes to the screen; *(w16)* each final result also goes to the server as a
/// `words` line, ahead of any audio still to send, and the run goes on in the background. Lines wait for a link,
/// and those sent in the last minute go again on a new one; a span cut off the record drops the ones not yet sent.
/// *(w15, the review of a20681e)* The run lives with the recording, not with the screen: locked or in the background
/// it goes on, and its results are read here for a speaker's request for no AIs, connection or none. *(Atin, Dec 3,
/// 9:16 AM)* A request heard puts an ask card on the screen and nothing else: the engine never leaves the record by
/// itself; only his LEAVE on the card does, as his own tap.
final class SessionEngine: @unchecked Sendable {
    private struct Outgoing {
        var text: String
        var barrier: UInt64
        /// The intent this sends (its `seq`), if any.
        var intent: Int? = nil
        /// The feedback this sends (its `ref`), if any.
        var react: String? = nil
        /// *(w13)* The question this sends (its `ref`), if any.
        var say: String? = nil
        /// *(w13)* The card whose MORE this asks for (its `id`), if any.
        var more: String? = nil
        /// *(w13 My Card)* The card left this sends (its `ref`), if any.
        var leave: String? = nil
        /// *(w16, CO1)* The proposal SAY IT accepts with this `react` keep, if any: taken back while unsent.
        var keep: String? = nil
        /// *(w15, the Captain's fix 2)* A no-AIs answer that carries the request's words: when the request was made
        /// (`at`), and the same message without `heard`, which goes instead when that time lies in a span this phone
        /// knows was off the record (`offKnown`).
        var asked: Date? = nil
        var unheard: String? = nil
        /// *(w18)* His `prefs` (the card volume, *(w19)* the deeper look's dial): one at most waits to go, the newest.
        var prefs = false
        /// *(d3)* The offer whose STRIKE this taps (its `id`), if any: never kept past the link it was tapped on.
        var strike: String? = nil
    }

    /// What a relaunch holds in memory until the server settles its gates, in the order it came.
    private enum Held {
        /// Audio, and whether Atin's own tap back on the record authorized it (otherwise it is the relaunch's,
        /// taken while the gate was unknown).
        case audio(Data, authorized: Bool, at: Date)
        /// One of Atin's taps: its boundary falls here.
        case tap(Int)
        /// *(w12)* A line he typed: it goes after the audio held before it. *(w13)* Its `say` as it goes, and its ref.
        case say(String, ref: String)
        /// *(w13 My Card)* His card left (its ref): it goes after the audio held before it.
        case leave(String)
    }

    /// *(w16)* One `words` line as it goes (JSON), and when it last went (nil: not yet on this link).
    private struct WordsLine {
        let text: String
        var sent: Date?
    }

    // (w16) Lines sent this recently go again on a new link; a failed run starts again after `wordsRetry` (doubling,
    // at most 5 min); a run fed audio with nothing from it for `wordsQuiet` starts again. Probes shorten them.
    nonisolated(unsafe) static var wordsResend: TimeInterval = 60
    nonisolated(unsafe) static var wordsRetry: TimeInterval = 30
    nonisolated(unsafe) static var wordsQuiet: TimeInterval = 300
    private static let wordsKept = 400                 // (w16) lines waiting for a link, at most (the oldest leave)
    private static let frameSamples = 3_200          // 0.2 s per frame
    /// *(w16)* An Opus frame carries up to 1 s: a backlog goes in whole seconds (each frame's own encoder start and
    /// padding cost 16% at 0.2 s, 5% at 1 s); live, a frame is what was recorded since the last one went.
    private static let opusFrameSamples = 16_000
    private static let maxInFlight = 6
    private static let forScreen: Set<String> = ["started", "resumed", "transcript", "card", "proposal", "speak",
                                                  "event", "status", "error", "listener", "more", "energy",
                                                  "converse"]   // (w22 C2) a conversation opened or closed

    private let queue = DispatchQueue(label: "com.gregorovich.familiar.session")
    /// *(w12)* What the link and the input did, in the app's log (subsystem com.gregorovich.familiar, category session):
    /// when each message came in and was handled, when the input opened and closed, End and settle.
    private static let log = Logger(subsystem: "com.gregorovich.familiar", category: "session")
    private let config: LaunchConfig
    /// (w13) The Menu's Words as you speak (on this queue).
    private var wordsOn = true
    /// *(w18)* The Menu's card volume (`prefs` `cards`) and *(w19)* the deeper look's dial (`prefs` `deep`); *(w20)* the
    /// live mode's levers whole, its `prefs` as it goes and its gate's `decide` `by`, on this queue: nil until the
    /// screen gives them, and then sent after each link's first `status` and on each change. No `decide` until he
    /// has set a gate in the Mixer.
    private var levers: (prefs: String, decide: String?)?
    private let realm: Realm
    private let server: URL
    private let startMode: Mode
    /// The agent the session is started for; a resumed session keeps the one it was started for.
    private let agent: String
    /// *(w13)* The `start_id` of a new session's recording, made here so the screen knows its folder from the Start
    /// (`localID`): it keeps the feed there before the server names the session.
    private let startID: String
    /// *(w13)* The recording's folder name until the server names it: `pending-<start_id>`, or a resumed one's id.
    let localID: String
    private weak var model: AppModel?
    /// *(d3; Astra on 9ea22921, item 5)* The screen's model, kept past `release`, for a `strike` event alone: one that
    /// comes after End (his tap still out when he ended), or to an ended session finishing after a relaunch
    /// (`strikes(to:)`), still strikes the phone's own copy of the session's lines, cards and conversations
    /// (`AppModel.struckAfterEnd`), whatever the screen shows by then. Nothing else reaches it.
    private weak var strikesTo: AppModel?
    /// *(w16)* The links' session, made at the first link, with `LinkWatch` as its delegate (when a link opens, and
    /// what each attempt's DNS, TCP and TLS took).
    private var linkSession: URLSession?
    private var urlSession: URLSession {
        if let linkSession { return linkSession }
        let watch = LinkWatch()
        watch.engine = self
        let made = URLSession(configuration: .default, delegate: watch, delegateQueue: nil)
        linkSession = made
        return made
    }

    private var capture: AudioCapture?
    /// *(Mic Astra 1)* This engine as its inputs' recorder (`AudioCapture.Holder`): unique for the process's life.
    private let inputHolder = AudioCapture.newHolder()
    /// *(w10)* An input asked to open that has not answered yet (`AudioCapture.open`), and the run of the newest input:
    /// only its chunks are recorded.
    private var opening: AudioCapture?
    private var inputRun = 0
    /// How many times this engine has asked for an input to open (a probe reads it: never, for an ended session).
    private var inputOpens = 0
    private var store: LocalSession?
    /// *(w10)* The input's name as last read (on `AudioCapture.lifecycle`, never on this queue): the `start` hello's
    /// `input` and what `setSource` keeps.
    private var inputLabel: String
    /// *(w10)* In the server's naming line (`NamingLine`) until the server names this session or it finishes.
    private var inLine = false
    /// *(w10)* Runs on the main actor when the session is over, once the screen has let this engine go (`release`).
    private var onFinished: (@MainActor @Sendable () -> Void)?
    private var socket: URLSessionWebSocketTask?
    private var generation = 0
    private var linkReady = false
    private var retries = 0
    private var inFlight = 0
    private var nextToSend: UInt64 = 0
    private var outbox: [Outgoing] = []
    /// Feedback the server has not answered yet, in the order given.
    private var unanswered: [[String: String]] = []
    /// *(w13)* Questions not settled yet, in the order asked: each one's ref, its `say` as it goes (JSON), and the
    /// barrier it was first queued at (nil while it waits among what a relaunch holds).
    private var says: [(ref: String, text: String, barrier: UInt64?)] = []
    /// *(w13)* MOREs not answered yet, in the order asked: each card's id and its `more` as it goes (JSON).
    private var mores: [(id: String, text: String)] = []
    /// How long feedback that went out on a live link waits for its answer before the screen says so and it goes again.
    static let answerWait: TimeInterval = 5
    private var recording = false
    private var offRecord = false
    private var consented: Bool
    private var ending = false
    private var finished = false
    /// *(w17)* Ended on this phone (End now, or an End kept on disk before a relaunch): what is left is the upload, and
    /// its start or resume says so (`ended`), so a server with one phone at a time never refuses it nor lets it end
    /// another phone's recording.
    private var uploadOnly: Bool { ending || store?.endSample != nil }
    /// *(w12)* The recording this engine is for (its `start_id`; a session saved without one, its id): the key it holds
    /// in `Recorders`.
    let recordingKey: String
    /// *(w12)* Another engine not finished already held this recording when this one was made: this one never records,
    /// sends or finishes anything of it (`start` lets it go at once).
    private var duplicate = false
    private var observers: [NSObjectProtocol] = []
    /// A relaunched session's gates are settled by the server before any audio reaches the file: until then the
    /// input's samples wait in `held`, and the first `status` after `resumed` or `started` decides (see `settle`).
    private var settled = true
    private var awaitingStatus = false
    /// The off-the-record gate the relaunch found on disk (nil: never saved), until settled.
    private var localOff: Bool?
    private var held: [Held] = []
    private var heldSamples = 0
    /// Atin tapped off or on the record before the gate settled, in this launch or one before it (a tap still
    /// unconfirmed on disk): his tap decides the gate from then on.
    private var tappedUnsettled = false
    private static let maxHeldSamples = Int(AudioCapture.sampleRate) * 40
    /// A relaunched session that hears nothing from the server in this long follows its own saved gate.
    private static let settleTimeout = 30.0
    /// The consent was tapped and the server has not confirmed it: nothing goes on a link before its first `status`,
    /// which says whether the consent must be sent again.
    private var consentPending = false
    private var consentNote: String?
    /// The link generation whose first `status` arrived, and the one a consent went out on.
    private var statusSeenOn = -1
    private var consentSentOn = -1
    /// The link generation a `stop` went out on; a new link sends it again.
    private var stopSentOn = -1
    /// *(w12)* A `stopped` came while the server held less than the phone recorded, and the engine tried once more.
    private var stoppedRetried = false
    private var captureRetries = 0
    /// The pauses the server named on this link's `resumed`: held audio recorded inside one never reaches the file.
    private var missed: [LocalSession.WallSpan] = []
    /// *(w15, the Captain's fix 2)* Every off-the-record span this phone knows of, a viewer's above all: those named on
    /// any link's `resumed` or `started`, and those its `ai_out` and `ai_in` events opened and closed live. An answer to
    /// a request made inside one goes without its words.
    private var offKnown: [LocalSession.WallSpan] = []
    private var strikeOn = false                          // (d3) the server's `status.strike`: a strike is acted on
    private var removalRetries = 0
    /// The recognizer run hearing what is recorded now, if any, and its number (the screen ignores older runs).
    private var words: WordsSource?
    private var wordsRun = 0
    /// (w15) Hears a speaker's request in the run's final results, whether or not anyone sees the words.
    private var watch = NoAIsWatch()
    /// *(w16)* The phone's own lines (`words`): final results not sent yet, in order, and those sent within
    /// `wordsResend`, which go again first on a new link (a link that drops may lose what was in it; the server takes
    /// a ref once). `wordsTag` keeps refs apart across relaunches of the same session.
    private var wordsOut: [WordsLine] = []
    private var wordsSent: [WordsLine] = []
    private var wordsSeq = 0
    private let wordsTag = String(UUID().uuidString.prefix(8))
    /// *(w16)* The current run last said it is unavailable (failed, or trying again): a new run starts on a timer
    /// (`wordsRetry`, the n-th wait doubled) or back in the foreground. `wordsHeard`: when the run last gave a result
    /// or a status (a watchdog starts a new one after `wordsQuiet`).
    private var wordsFailed = false
    private var wordsRetries = 0
    private var wordsHeard = Date()
    /// The day's recording time as last told to the screen (w7): the day it counts, the other sessions' seconds in it,
    /// and the whole seconds of the day's total.
    private var toldDay: DateInterval?
    private var toldOthers: TimeInterval = 0
    private var toldTotal = -1
    /// *(w16, F65)* This session's whole seconds on the record as last told (the top line's time).
    private var toldSession = -1
    /// *(w16, F64)* The latest `audio_end` (seconds of stored audio) a round trip was measured on: a line at or before
    /// it is not measured again. A cut span moves the audio: it starts again from 0.
    private var tripEnd: Double = 0
    /// *(w16)* The Opus encoder (nil where the device has none: every link asks for PCM), and whether this link's
    /// server answered `codec` `opus`. A new link sends nothing before its answer, and decides again.
    private var opus = OpusFrames()
    private var linkOpus = false
    /// *(w16)* The whole seconds recorded and not yet acked, as last told to the screen.
    private var toldBehind = -1   // (w16) the first count is told, zero included
    /// *(w16)* A start's hello waits for the input to open (its `input` is the route's only then: Dec 3, the worn mic
    /// was sent as `builtin`): the link generation it waits on.
    private var helloWaitsOn: Int?
    private static let helloWait: TimeInterval = 3
    /// *(w16)* Dec 3 on cellular: 30.7 s from the phone's Start to the server's `started` (0.2 and 0.7 s on Wi-Fi that
    /// morning; nothing reached the server in between). A link whose WebSocket has not opened (TCP, TLS, the upgrade)
    /// in `openWait` is given up for a fresh one, which sends its first packets at once instead of behind a stuck
    /// attempt's backoff; the wait doubles while links do not open, up to `openWaitMax`, so a slow link that is
    /// opening still gets there. The links given up, and those that failed before opening, go in the next hello's
    /// `link` (`tries`: why, and what DNS, TCP and TLS took) with `since_start_ms`, for the server's log.
    static let openWait: TimeInterval = 5
    static let openWaitMax: TimeInterval = 40
    private var linkOpen = false
    private var linkBegan = Date()
    private var unopened = 0
    private var startedAt = Date()
    private var tries: [(task: ObjectIdentifier, report: [String: Any])] = []
    /// *(w16)* An input that stopped (`observeAudio`): when the input last delivered a chunk (nil until it opens),
    /// whether the audio session is interrupted and since when, how many reopens in a row brought nothing back, when a
    /// file input plays to its end (past it, silence is expected), and the once-a-second watch.
    private var lastChunk: Date?
    private var lastReopen: Date?
    private var reopenWhy: [String] = []   // the last `reopenWhyKept`, for probes
    private static let reopenWhyKept = 32
    private var interrupted = false
    private var interruptedAt = Date.distantPast
    private var reopens = 0
    private var fileEnds: Date?
    private var fileSeconds: TimeInterval?
    /// *(T4)* When a chunk last set the dead man's notification (`DeadMan`): at most once every `DeadMan.every`.
    private var deadManArmed: Date?
    private var inputWatch: DispatchSourceTimer?
    static let inputSilentAfter: TimeInterval = 3
    static let quickReopenTries = 3   // after a failed reopen: 0.5, 1 and 2 s, then the watch

    init(config: LaunchConfig, realm: Realm, mode: Mode, model: AppModel?) {
        self.config = config
        self.realm = realm
        self.server = config.server
        self.startMode = mode
        self.agent = config.agent ?? "gregorovich"
        self.startID = UUID().uuidString
        self.localID = LocalSession.pendingPrefix + startID
        self.model = model
        self.strikesTo = model
        self.consented = realm == .personal
        self.inputLabel = Self.label(config.input)
        // *(w12, w13)* One id made up front: the start's `start_id`, the pending folder's name and the recording's key.
        self.recordingKey = startID
        inLine = Self.line.join(ObjectIdentifier(self), server: server)
        duplicate = !Recorders.shared.join(self, recording: recordingKey, ending: false)
    }

    /// Picks up a session the app was killed in: resume it on the server and keep recording into its file.
    init(config: LaunchConfig, resuming local: LocalSession, model: AppModel?) {
        self.config = config
        self.realm = Realm(rawValue: local.meta.realm) ?? .personal
        // The session belongs to the server it started on, whatever the launch says now.
        self.server = local.serverURL ?? config.server
        self.startMode = Mode(rawValue: local.meta.mode) ?? .talk
        self.agent = local.meta.agent ?? "gregorovich"
        self.startID = local.meta.start_id ?? ""
        self.localID = local.id
        self.model = model
        self.strikesTo = model
        self.store = local
        self.consented = local.consented
        self.consentPending = local.consented && local.consentPending
        self.consentNote = local.consentNote
        self.offRecord = local.offRecord
        self.localOff = local.offRecordKnown
        // His newest unconfirmed off or on is his gate, before capture and before the server answers.
        if let out = local.pendingOut {
            self.offRecord = out
            self.tappedUnsettled = true
        }
        self.settled = false
        self.nextToSend = local.samplesAcked
        // His unconfirmed taps go again, in order, each after the audio recorded before it. Without one, a saved
        // Off is still his own and may not have reached the server before the kill: sent again (idempotent there).
        // Never an ai_in but his own tap: going back on the record is never a relaunch's doing.
        if local.pendingOut == nil && local.offRecordKnown == true {
            var out: [String: Any] = ["type": "ai_out"]
            if let leave = local.meta.no_ais { out.merge(Self.leaveFields(leave)) { $1 } }
            outbox.append(Outgoing(text: Self.json(out), barrier: local.samplesWritten))
        }
        outbox += local.intents.map(Self.outgoing)
        outbox += local.cardsLeft.map(Self.outgoing)      // (w13 My Card) cards left not yet answered
        self.ending = local.endSample != nil
        self.inputLabel = Self.label(config.input)
        self.recordingKey = local.recordingKey
        duplicate = !Recorders.shared.join(self, recording: recordingKey, ending: ending)
        if local.pending && !duplicate { inLine = Self.line.join(ObjectIdentifier(self), server: server) }
        updateRecording()
    }

    deinit {
        if inLine { Self.line.leave(ObjectIdentifier(self)) }
        Recorders.shared.left(ObjectIdentifier(self))
        linkSession?.finishTasksAndInvalidate()   // (w16) a session with a delegate holds it until invalidated
    }

    /// The input's name for the screen (the caller's thread: the screen's, at a Start or a launch).
    var inputName: String { Self.label(config.input) }

    private static func label(_ input: InputSource) -> String {
        switch input {
        case .file(let url): return "file:" + url.lastPathComponent
        case .microphone: return AudioCapture.microphoneName()
        }
    }

    /// *(w10)* Sessions the server has not named yet, per server, in the order they began on this phone: each sends
    /// its first `start` only once every one before it has been named or has finished, so the server names them in
    /// the order they began and its newest is the newest (review, Dec 1: after an offline End, a new Start's `start`
    /// could otherwise reach the server first, which would then name the ended session newest and stopped).
    private static let line = NamingLine()

    /// *(w10)* The server's refusals of a `start` that no retry changes (familiar/protocol.py `validate_start`).
    private static let refusedForGood: Set<String> = ["realm_required", "realm_invalid", "canon_refused",
                                                      "agent_invalid", "mode_invalid"]

    /// *(w10)* A `start` sent while later sessions wait in line gets this long for its `started`: a link that died
    /// silently would otherwise hold their starts until the system timed the socket out.
    private static let namingWait: TimeInterval = 10

    // MARK: actions (any thread)

    /// Opens the local recording (a new one, or the resumed one), starts capture at once, then reaches the server.
    func start() {
        queue.async {
            if self.duplicate {
                // (w12) Never two engines on one recording: the one already on it goes on; this one lets go.
                self.tell { $0.problem("this session is already being recorded") }
                self.store = nil
                self.finished = true
                Recorders.shared.left(ObjectIdentifier(self))
                if let done = self.onFinished {
                    self.onFinished = nil
                    Self.onMain(done)
                }
                return
            }
            if self.store == nil {
                do {
                    self.store = try LocalSession.begin(startID: self.startID, server: self.server,
                                                        realm: self.realm, mode: self.startMode,
                                                        agent: self.agent, consented: self.consented, offRecord: self.offRecord)
                } catch {
                    self.tell { $0.problem("could not create the local recording: \(error.localizedDescription)") }
                    self.finish()
                    return
                }
                if self.consentPending { self.store?.giveConsent(note: self.consentNote) }
            }
            self.startedAt = Date()   // (w16) the hello's `link.since_start_ms`
            self.updateRecording()
            self.observeInput()
            self.observeApp()
            self.observeAudio()
            self.startCapture()
            self.reportRecorded()
            if self.store?.pendingRemovalFrom != nil { self.retryRemoval() }
            self.connect()
            guard !self.settled else { return }
            self.queue.asyncAfter(deadline: .now() + Self.settleTimeout) { [weak self] in
                guard let self, !self.settled else { return }
                self.settle(serverOff: nil)   // offline: the saved gate holds; an unknown one stays off
            }
        }
    }

    func consent(note: String?) {
        queue.async {
            guard !self.consented else { return }
            self.consented = true
            self.consentPending = true
            self.consentNote = note.flatMap { $0.isEmpty ? nil : $0 }
            // Kept on disk at once, settled gate or not: a relaunch must not ask again, nor lose the note.
            self.store?.giveConsent(note: self.consentNote)
            // On a link whose status is in, it goes now; otherwise the link's first status decides.
            if self.linkReady && self.statusSeenOn == self.generation { self.sendConsent() }
            self.updateRecording()
            self.pump()
        }
    }

    /// Off the record (`on == false`) stops taking audio at once; back on resumes it. *(w15)* `reason`: his LEAVE on an
    /// ask card, sent and kept with the tap.
    func setOnRecord(_ on: Bool, reason: NoAIsLeave? = nil) {
        queue.async { self.gate(on: on, leave: reason) }
    }

    /// *(w15)* `leave`: off because a speaker asked for no AIs, sent and kept with the tap.
    private func gate(on: Bool, leave: NoAIsLeave?) {
        guard on == offRecord else { return }
        offRecord = !on
        if !settled {
            // His tap is known even before the server answers: kept at once. What the relaunch held before it is
            // still the server's to settle.
            tappedUnsettled = true
            store?.setGates(consented: consented, offRecord: offRecord)
        }
        tap(on ? "ai_in" : "ai_out", leave: on ? nil : leave)
        if !on { dropCardsLeft() }                        // (w13 My Card) off the record keeps no card left waiting
        saveGates()
        updateRecording()
    }

    /// (w15) The day's first Start: the agents' badges are showing (or none is needed). Goes once the session is named.
    func sendBadge(shown: Bool) {
        queue.async { self.enqueue(["type": "badge", "agents": BadgeDay.agents, "shown": shown]) }
    }

    /// *(w15)* STAY on an ask card: `no_ais_stay` with the ask's `by`, `heard` and `at`, sent as `badge` is. *(R7
    /// offline)* It goes at once, ahead of any audio not yet sent, with `samples`, what the phone had recorded at his
    /// tap: the server reads none of that backlog for the request again, however late its transcript comes. (Held
    /// behind the backlog instead, a request early in a long one could be asked before the STAY got through.)
    func sendStay(_ fields: [String: String]) {
        queue.async {
            // (w15 head B, the Merge Captain's verification of bb30816d) Kept with his other taps until the server's
            // `no_ais_stay` confirms it, so a relaunch still sends it; its `samples` moves with the file.
            guard let store = self.store else {
                var message: [String: Any] = fields
                message["type"] = LocalSession.Intent.stay
                self.enqueue(message)
                return
            }
            self.outbox.append(Self.outgoing(store.addStay(fields)))
            self.pump()
        }
    }

    /// *(w13 My Card)* He left his card (MY CARD on the record): kept on disk at once with the recording's length as
    /// its place, sent behind the audio before it, again on every new link and after a relaunch, until the server
    /// answers its ref (`leave`, kept or not, or an `error` naming it). His own tap off the record drops what waits
    /// (one the server already has is settled there: a pause after it keeps nothing). An ended session takes none.
    func leave(ref: String, at: String, with person: String?, tz: String) {
        queue.async {
            guard !self.ending, !self.finished, !self.offRecord, let store = self.store else { return }
            let card = store.addCardLeft(ref: ref, at: at, with: person, tz: tz)
            if self.settled {
                self.outbox.append(Self.outgoing(card))
                self.pump()
            } else {
                self.held.append(.leave(ref))
            }
            self.tellCardsLeft()
        }
    }

    private func dropCardsLeft() {
        guard let store, !store.cardsLeft.isEmpty else { return }
        store.settleCardsLeft()
        outbox.removeAll { $0.leave != nil }
        held.removeAll { if case .leave = $0 { return true } else { return false } }
        tellCardsLeft()
    }

    /// *(w13 My Card)* The server answered a card left: it is not sent again.
    private func cardLeftAnswered(_ ref: String) {
        guard let store, store.cardsLeft.contains(where: { $0.ref == ref }) else { return }
        store.settleCardsLeft(ref)
        outbox.removeAll { $0.leave == ref }
        tellCardsLeft()
    }

    private func tellCardsLeft() {
        let waiting = store?.cardsLeft.count ?? 0
        tell { $0.cardsLeftWaiting = waiting }
    }

    private static func outgoing(_ card: LocalSession.CardLeft) -> Outgoing {
        Outgoing(text: json(card.message), barrier: card.sample, leave: card.ref)
    }

    /// Talk or casual: kept and sent in order like any other tap of his. *(w16, talk signal)* From a card's START / END,
    /// with the talk it names (`talk`); from the Menu, none. `at`: the tap's time as the screen took it (its `at` on the
    /// wire, and how the server's `status.mode_at` names it).
    func setMode(_ mode: Mode, talk: String? = nil, at: String? = nil) {
        queue.async { self.tap("mode", mode: mode, talk: talk, at: at) }
    }

    /// *(w22)* HIGHLIGHT, pressed at `at` (`via` `phone` or `shortcut`): kept on disk with its place and queued behind
    /// the audio before it, as a mode tap is, and sent again on every link, after a relaunch too, until a card of the
    /// server's names it. None off the record, none once the session ends.
    func highlight(_ id: String, at: String, via: String) {
        queue.async {
            guard !self.ending, !self.finished, !self.offRecord, let store = self.store else { return }
            self.lineUp(store.addHighlight(id, at: at, via: via))
        }
    }

    /// *(w22)* A card (or an `error`) naming a press: the server has it, so it is not sent again.
    private func highlightAnswered(_ id: String) {
        guard let store, let press = store.intents.first(where: { $0.highlight == id }) else { return }
        store.confirm(press.seq)
        outbox.removeAll { $0.intent == press.seq }
    }

    func send(_ message: [String: String]) {
        queue.async { self.enqueue(message) }
    }

    /// (w16, CO1) How long SAY IT's keep may wait unsent before the screen takes it back (`withdraw(keep:)`): the room's
    /// own offer life. (CO4) Every hello says it (`keep_wait`), and only then does the server offer a typed line for 2
    /// minutes.
    static let keepWait: TimeInterval = 20

    /// (w16, CO1) SAY IT's `react` keep on proposal `id`, sent in order like any tap, and `withdraw(keep:)` can take
    /// it back while it is unsent.
    func sendKeep(_ id: String) {
        queue.async {
            self.outbox.append(Outgoing(text: Self.json(["type": "react", "id": id, "verdict": "keep", "via": "phone"]),
                                        barrier: 0, keep: id))
            self.pump()
        }
    }

    /// (F61) SAY OUT LOUD on card `id` (`say_aloud` with the press's `ref`), sent in order like any tap, and taken back
    /// like SAY IT's keep while unsent (`withdraw(keep:)` with the ref).
    func sendAloud(_ id: String, ref: String) {
        queue.async {
            self.outbox.append(Outgoing(text: Self.json(["type": "say_aloud", "id": id, "ref": ref]), barrier: 0,
                                        keep: ref))
            self.pump()
        }
    }

    /// (w16, CO1) Takes back proposal `id`'s keep if it has not gone out (the link down since the tap); the screen
    /// hears `keepWithdrawn` and SAY IT takes a tap again. A keep already sent is the server's to answer.
    func withdraw(keep id: String) {
        queue.async {
            guard self.outbox.contains(where: { $0.keep == id }) else { return }
            self.outbox.removeAll { $0.keep == id }
            self.tell { $0.keepWithdrawn(id) }
        }
    }

    /// (w13) A message the screen built whole, sent in order like any other (once: a question goes by `say`, a MORE by
    /// `more`, which send them again on a new link).
    func send(encoded text: String) {
        queue.async {
            self.outbox.append(Outgoing(text: text, barrier: 0))
            self.pump()
        }
    }

    /// (w13) Words as you speak, from the Menu: off stops the phone's recognizer now and starts no new run until on;
    /// on lets the next chunk on the record start one. *(w16)* Off, no lines go: the cards come from the audio.
    func setWords(on: Bool) {
        queue.async {
            guard self.wordsOn != on else { return }
            self.wordsOn = on
            self.stopWords(on ? "turned on in the Menu" : "turned off in the Menu")
        }
    }

    /// *(w18)* NEW CARDS' How many and *(w19)* Deeper cards; *(w20)* the live mode's levers whole: `prefs` (the
    /// message as `Levers.prefs` writes it: `cards`, `deep`, `spacing`, `writer`, `spoken`, and `angle` once set) and
    /// `decide` with the gate's `by` go now (queued for the link when there is none: each link sends them after its
    /// first `status`, `queuePrefs`), in place of any not yet sent; the same pair again sends nothing. An ended session
    /// sends none. A server before w18 answers `error` `bad_message` with no ref, which nothing here acts on, and the
    /// session goes on; one before w19 takes `cards` and ignores `deep`, one before w20 (or with FAMILIAR_MIXER off)
    /// takes `cards` and `deep` and ignores the rest. `decide` is w13's: a `by` already in force changes nothing; nil
    /// sends none (no gate set in the Mixer: the server's own stays).
    func setLevers(prefs: String, decide: String?) {
        queue.async {
            if let levers = self.levers, levers.prefs == prefs, levers.decide == decide { return }
            self.levers = (prefs, decide)
            guard self.linkReady else { return }
            self.queuePrefs()
            self.pump()
        }
    }

    /// *(w18)* His prefs at the head of what goes, the one waiting replaced: they wait for no audio. *(w20)* Then the
    /// gate's `decide`.
    private func queuePrefs() {
        outbox.removeAll { $0.prefs }
        guard let levers, !uploadOnly, !finished else { return }
        var head = [Outgoing(text: levers.prefs, barrier: 0, prefs: true)]
        if let by = levers.decide {
            head.append(Outgoing(text: Self.json(["type": "decide", "by": by]), barrier: 0, prefs: true))
        }
        outbox.insert(contentsOf: head, at: 0)
    }

    /// Feedback: a `react` (or *(w14)* an `energy_feedback`) with a `ref` of its own, sent until it is answered.
    func react(_ message: [String: String]) {
        queue.async {
            self.unanswered.append(message)
            self.outbox.append(Self.outgoing(react: message))
            self.pump()
        }
    }

    /// *(w13)* A question he typed: a `say` (`text`, the JSON as it goes) with its `ref`, kept and sent until something
    /// settles it. Once per link: a ref already waiting to go is not queued twice. An ended session takes none.
    /// *(w12)* It goes after the audio recorded before it, at the recording's length now, as his taps do (Dec 3: one
    /// queued at 0 went out on the link's first `status`, ahead of 33 minutes recorded offline). While a relaunch holds
    /// its audio in memory, the line waits among it, as a tap does, and is queued when the gate settles (review of
    /// 025c6ec, Fable F2: it went ahead of up to 30 s held after RESUME). Its barrier is kept with it: sent again, it goes
    /// after the same audio.
    func say(_ text: String, ref: String) {
        queue.async {
            guard !self.ending, !self.finished else { return }
            let i = self.says.firstIndex(where: { $0.ref == ref }) ?? self.says.endIndex
            if i == self.says.endIndex { self.says.append((ref, text, nil)) }
            guard !self.outbox.contains(where: { $0.say == ref }), !self.heldSays.contains(ref) else { return }
            if self.settled {
                self.outbox.append(self.toSend(say: i))
                self.pump()
            } else {
                self.held.append(.say(text, ref: ref))
            }
        }
    }

    /// *(w13)* The question at `says[i]`, to go (again) at the barrier it was first queued at, which is the recording's
    /// length now when it has none yet: after the audio recorded before it, whatever sample a link resends from (the
    /// Merge Captain's follow-up after 0.8: sent again at 0, it could reach the server ahead of that audio).
    private func toSend(say i: Int) -> Outgoing {
        let barrier = says[i].barrier ?? store?.samplesWritten ?? 0
        says[i].barrier = barrier
        return Outgoing(text: Self.placed(says[i].text, at: barrier), barrier: barrier, say: says[i].ref)
    }

    /// *(d3, 5b)* A `say` with its place, `sample`: the recording's length when he typed it (its barrier), so an ask
    /// to strike typed into a backlog, or sent again on a later link, strikes the minute before he typed it. A server
    /// before d3 (or with FAMILIAR_STRIKE off) reads nothing of it.
    private static func placed(_ text: String, at sample: UInt64) -> String {
        guard var msg = (try? JSONSerialization.jsonObject(with: Data(text.utf8))) as? [String: Any] else { return text }
        msg["sample"] = NSNumber(value: sample)
        return json(msg)
    }

    /// *(w13)* MORE on a card (`text`, the `more` as it goes, with the card's `id`), kept and sent until its `more`
    /// comes back or the screen gives up on it; again on every new link, once per link. An ended session asks none.
    func more(_ text: String, id: String) {
        queue.async {
            guard !self.ending, !self.finished else { return }
            if !self.mores.contains(where: { $0.id == id }) { self.mores.append((id, text)) }
            guard !self.outbox.contains(where: { $0.more == id }) else { return }
            self.outbox.append(Outgoing(text: text, barrier: 0, more: id))
            self.pump()
        }
    }

    /// *(d3)* His tap on an offer's STRIKE key (`text`, the `strike` as it goes, with the offer's `id`), sent in order
    /// like any tap, but only on a link that is up: an offer lapses in 10 minutes, so a tap with no link is kept for no
    /// later one, and the screen hears `strikeUnsent`. An ending or ended session sends none.
    func strike(_ text: String, id: String) {
        queue.async {
            guard self.linkReady, !self.ending, !self.finished else {
                self.tell { $0.strikeUnsent(id) }
                return
            }
            self.outbox.append(Outgoing(text: text, barrier: 0, strike: id))
            self.pump()
        }
    }

    /// *(w13)* The screen gave up on this MORE (its wait ran out): it is never sent again.
    func forget(more id: String) {
        queue.async { self.settled(more: id) }
    }

    /// *(w12, w13)* The refs of questions waiting among what a relaunch holds: they go when the gate settles.
    private var heldSays: Set<String> {
        Set(held.compactMap { if case .say(_, let ref) = $0 { return ref } else { return nil } })
    }

    /// *(w13)* The screen gave up on this question (its answer's time ran out): it is never sent again.
    func forget(say ref: String) {
        queue.async { self.settled(says: [ref]) }
    }

    /// *(w13)* The refs of the questions kept to send again (the probes read it).
    /// *(w16)* Internal, for probes: the samples on disk now, under the session's folder whatever its name.
    var samplesWrittenForProbe: Int { queue.sync { Int(store?.samplesWritten ?? 0) } }

    var saysWaiting: [String] { queue.sync { says.map { $0.ref } } }

    /// *(w14)* The room's energy readings on or off for this session: `energy_switch` with `on` a JSON boolean, which
    /// `send`'s strings cannot carry. Queued like any message, so it goes on the next link when there is none now.
    func switchEnergy(_ on: Bool) {
        queue.async { self.enqueue(["type": "energy_switch", "on": on]) }
    }

    /// Sends what is unsent, waits for the ack of the last sample, then `stop`. Kept on disk: a relaunch finishes it.
    ///
    /// *(w10)* End is on disk before this returns, so before the start screen shows: a kill a moment after the tap
    /// never loses it, and the next launch finishes the end instead of recording into the session again (A3 at
    /// 2d14def: End waited behind the input's close for over 3 s, the app was killed, and its relaunch resumed the
    /// session as live). The wait is this queue's current work, which never waits for the link or the audio system
    /// (inputs open and close on `AudioCapture.lifecycle`); the input then closes, and `stop` and its `stopped` never
    /// wait for that either. The engine lets the screen go as it ends (`release`): `finished` runs once it is over.
    func end(then finished: @escaping @MainActor @Sendable () -> Void) {
        queue.sync {
            self.released(finished)
            self.endHere()
        }
    }

    /// End, on this queue: kept on disk at the samples written, the input closed at once, the rest sent, then `stop`.
    /// An engine already ending or finished does nothing more.
    private func endHere() {
        guard !ending, !finished else { return }
        ending = true
        // (w13) An ended session asks nothing more: a question or MORE not yet settled is not sent (or sent again).
        settled(says: says.map { $0.ref })
        mores = []
        outbox.removeAll { $0.more != nil }
        Recorders.shared.ended(self)
        updateRecording()
        guard let store else {
            closeInput()
            finish()
            return
        }
        store.markEnd(at: store.samplesWritten)
        Self.log.notice("end: kept at \(store.samplesWritten) samples")
        closeInput()
        pump()
    }

    /// *(w12)* The server asked for this session's End (`end`, from `familiar stop`; review of 025c6ec, repair 1: a
    /// server stop left the audio not yet sent on the phone for good). It ends as at End, and the screen showing it goes
    /// to the start screen; no other engine ends. An ended engine never opens the input again (`startCapture`), so a
    /// link reopened after it takes nothing new; what a relaunch held in memory before it goes to the file at `settle`,
    /// inside the End.
    private func endAsked() {
        guard !ending, !finished else { return }
        endHere()
        tell { $0.endedByServer() }
    }

    /// *(w12)* A `stopped` while the server holds less than the phone recorded: no `stop` of this engine's asked for it
    /// (`stop` goes only once End's last sample is acked). A server answers so when it finalized the session as the
    /// phone came back (the reviewer's probe of 3ab36e0: the tail dropped, then `stopped`). The first such `stopped`
    /// ends the session as the server's `end` does (End kept at the samples written, the input closed, the start
    /// screen) and tries once more on a new link, where a server that reopens the session (closed after the grace
    /// period, or asked to end) takes the rest. A second one finishes it: what was not sent stays in its file
    /// (`samples_acked` below `samples_written` in session.json, which FAMILIAR_RESET never forgets), and nothing tries
    /// again.
    private func stoppedWithAudioUnsent() -> Bool {
        guard let store, !store.pending else { return false }
        let unsent = store.samplesWritten > store.samplesAcked ? store.samplesWritten - store.samplesAcked : 0
        guard unsent > 0 || heldSamples > 0 else { return false }
        if stoppedRetried {
            Self.log.notice("stopped again: \(unsent) samples stay on the phone")
            return false
        }
        stoppedRetried = true
        Self.log.notice("stopped with \(unsent) samples unsent: ending, one more link")
        endAsked()
        lost(generation)
        return true
    }

    /// *(w10)* Lets the screen go: nothing more from this engine reaches it, and `finished` runs on the main actor once
    /// the session is over (the server's `stopped`, or it no longer knows the session), at once if it already is. An
    /// ended session finishes so, on its own engine and its own recording, while the screen starts another.
    func release(then finished: @escaping @MainActor @Sendable () -> Void) {
        queue.sync { self.released(finished) }
    }

    /// *(d3; Astra on 9ea22921, item 5)* An ended session finishing with no screen (a relaunch's `finishEnded`): a
    /// `strike` sent to it again on its resume still strikes the phone's copy, through `model`.
    func strikes(to model: AppModel) {
        queue.sync { self.strikesTo = model }
    }

    private func released(_ finished: @escaping @MainActor @Sendable () -> Void) {
        model = nil
        if self.finished {
            Self.onMain(finished)
        } else {
            onFinished = finished
        }
    }

    private func leaveLine() {
        guard inLine else { return }
        inLine = false
        Self.line.leave(ObjectIdentifier(self))
    }

    /// How many times this engine has asked for an input to open.
    var inputOpenCount: Int { queue.sync { inputOpens } }

    /// The input stops taking audio now and closes off this queue (`AudioCapture.close`), as does one still opening.
    /// *(w16)* `keepSession` when another input opens right after (a reopen): the audio session stays active.
    private func closeInput(keepSession: Bool = false) {
        inputRun += 1
        Self.log.notice("input: closed (run \(self.inputRun - 1))")
        if let opening {
            self.opening = nil
            opening.close(keepSession: keepSession)   // after its open, in order
        }
        guard let capture else {
            // (Mic Open Crash, Astra 1) Nothing open: an audio session this engine kept for an input of its own (a
            // refused open's retry) is let go; one another engine kept is not.
            if !keepSession { AudioCapture.releaseSession(for: inputHolder) }
            return
        }
        self.capture = nil
        capture.close(keepSession: keepSession)
    }

    // MARK: an input that stops (w16)

    /// *(w16)* Dec 3, 10:14:50 on cellular: the phone's input stopped and nothing opened it again. The screen still said
    /// it was recording, a reconnect found nothing new to send, and with no audio running iOS suspended the app in the
    /// background, so the link dropped and stayed down until Atin opened the app, which reconnected and sent nothing.
    /// The audio system stops an input without closing it (a call, Siri, another app's audio, a route it loses). Now an
    /// interruption says NOT HEARING at once and its end opens the input again; so do a reset of the audio system and
    /// the app coming to the front with its input silent; and any input that delivers nothing for `inputSilentAfter`
    /// while it should (on or off the record: the input runs either way) is opened again, at growing intervals while
    /// reopening does not bring it back.
    private func observeAudio() {
        #if os(iOS)
        let center = NotificationCenter.default
        observers.append(center.addObserver(forName: AVAudioSession.interruptionNotification, object: nil,
                                            queue: nil) { [weak self] note in
            let at = Date()   // as the tap stamps a chunk: on arrival, before the engine's queue
            let raw = note.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt
            let began = raw.flatMap(AVAudioSession.InterruptionType.init(rawValue:)) == .began
            guard let self else { return }
            self.queue.async { self.interruption(began: began, at: at) }
        })
        observers.append(center.addObserver(forName: AVAudioSession.mediaServicesWereResetNotification, object: nil,
                                            queue: nil) { [weak self] _ in
            guard let self else { return }
            self.queue.async { self.reopenInput("the audio system was reset") }
        })
        observers.append(center.addObserver(forName: UIApplication.willEnterForegroundNotification, object: nil,
                                            queue: nil) { [weak self] _ in
            guard let self else { return }
            self.queue.async { self.cameToFront() }
        })
        #endif
        let timer = DispatchSource.makeTimerSource(queue: queue)
        timer.schedule(deadline: .now() + 1, repeating: 1)
        timer.setEventHandler { [weak self] in self?.watchInput() }
        timer.resume()
        inputWatch = timer
    }

    private func interruption(began: Bool, at: Date) {
        guard !finished, !ending else { return }
        Self.log.notice("input: interruption \(began ? "began" : "ended", privacy: .public)")
        if began {
            interrupted = true
            interruptedAt = at
            tell { $0.captureFailed("the input was interrupted (a call, Siri or another app's audio)") }
        } else {
            // (w16, verify of ac48901 F1) The end is news: the backoff the watch built up during it starts again.
            interrupted = false
            reopens = 0
            reopenInput("the interruption ended")
        }
    }

    private func cameToFront() {
        guard !finished, !ending, store != nil else { return }
        let silent = lastChunk.map { Date().timeIntervalSince($0) >= 1 } ?? (capture != nil)
        let failed = capture == nil && opening == nil && lastReopen != nil   // a reopen that did not open (in the background)
        if interrupted || failed || (silent && inputShouldDeliver) {
            interrupted = false
            reopenInput("the app came to the front with its input silent")
        }
    }

    /// The input should be delivering now: one is open, and a file input has not played to its end.
    private var inputShouldDeliver: Bool {
        guard capture != nil, opening == nil else { return false }
        if let fileEnds, Date() >= fileEnds { return false }
        return true
    }

    /// Armed while interrupted too (the merge review of d73dabc, C3): iOS does not promise an end for every began, and
    /// a reopen during a real interruption only fails and is tried again later. An input whose reopen failed (none
    /// open, none opening) is tried again the same way. An input that never opened counts from the began (verify of
    /// 148bf5b, C2-1: a call starting as the first open fails leaves no chunk and no reopen to count from, and `opened`
    /// leaves it to the watch). While interrupted the wait stops growing at 12 s, so a call that ends with no `.ended`
    /// leaves him deaf 12 s at most (about 150 quick failed opens in a 30-minute call).
    private func watchInput() {
        guard !finished, !ending, store != nil, opening == nil else { return }
        if let fileEnds, Date() >= fileEnds { return }   // a file input past its end is silent by design
        guard let last = lastChunk ?? lastReopen ?? (interrupted ? interruptedAt : nil) else { return }
        let quiet = Date().timeIntervalSince(last)
        guard quiet >= Self.inputSilentAfter * Double(1 << min(reopens, interrupted ? 2 : 4)) else { return }
        reopenInput(capture == nil ? "the input did not open" : "no audio from the input for \(Int(quiet)) s")
    }

    private func reopenInput(_ why: String) {
        guard !finished, !ending, store != nil else { return }
        reopens += 1
        lastReopen = Date()
        captureRetries = 0   // a few quick tries if this open fails (`opened`), then the watch's backoff
        reopenWhy.append(why)
        if reopenWhy.count > Self.reopenWhyKept { reopenWhy.removeFirst(reopenWhy.count - Self.reopenWhyKept) }
        Self.log.notice("input: reopen \(self.reopens) (\(why, privacy: .public))")
        tell { $0.captureFailed("the input stopped (\(why)); opening it again") }
        closeInput(keepSession: true)
        lastChunk = nil
        startCapture()
    }

    /// *(w16)* Internal, for probes: the input stops as the audio system stops it, with no word to anyone.
    func haltInputForProbe() {
        queue.async { self.capture?.haltForProbe() }
    }

    /// *(w16)* Internal, for probes: a chunk of silence (20 ms) from the open input, as if its tap had stamped it `at`.
    func chunkForProbe(capturedAt at: Date) {
        queue.async { self.record(Data(count: 640), at: at, run: self.inputRun) }
    }

    /// *(w16)* Internal, for probes: why the input was opened again, in order (the last 32).
    var reopenReasons: [String] { queue.sync { reopenWhy } }

    private static func seconds(of url: URL) -> TimeInterval? {
        guard let file = try? AVAudioFile(forReading: url), file.processingFormat.sampleRate > 0 else { return nil }
        return Double(file.length) / file.processingFormat.sampleRate
    }

    // MARK: the link

    private func connect() {
        guard !finished else { return }
        if inLine, store?.pending ?? true,
           !Self.line.turn(ObjectIdentifier(self), retry: { [weak self] in
               guard let queue = self?.queue else { return }
               queue.async { [weak self] in
                   guard let self, self.socket == nil, !self.finished else { return }
                   self.connect()
               }
           }) {
            return   // an earlier session to this server is not named yet: recording goes on, the start waits
        }
        generation += 1
        let gen = generation
        let task = urlSession.webSocketTask(with: server)
        task.maximumMessageSize = 8 << 20
        socket = task
        linkReady = false
        linkOpus = false
        inFlight = 0
        linkOpen = false
        linkBegan = Date()
        task.resume()
        receive(task, gen)
        // (w16) A link that does not open in time is given up for a fresh one.
        let wait = min(Self.openWait * pow(2, Double(unopened)), Self.openWaitMax)
        queue.asyncAfter(deadline: .now() + wait) { [weak self] in self?.openOverdue(gen, task: task, after: wait) }
        // (w16) A start names its input: while the input is still opening, the hello waits for it (at most
        // `helloWait`), since the route has its input only once the audio session is set for recording.
        helloWaitsOn = nil
        if store?.pending ?? true, opening != nil {
            helloWaitsOn = gen
            queue.asyncAfter(deadline: .now() + Self.helloWait) { [weak self] in self?.releaseHello(gen) }
            return
        }
        sendHello(gen)
    }

    /// *(w16)* A link that has neither opened nor been answered in `wait`: given up for a fresh one.
    private func openOverdue(_ gen: Int, task: URLSessionWebSocketTask, after wait: TimeInterval) {
        guard gen == generation, !finished, !linkOpen, !linkReady else { return }
        unopened += 1
        noteTry(task, why: "not open in \(Int(wait)) s")
        Self.log.notice("link \(gen): not open in \(Int(wait)) s; a fresh link")
        lost(gen)
    }

    /// *(w16)* A link given up or failed before it opened, for the next hello's `link.tries` (at most 8 kept).
    private func noteTry(_ task: URLSessionTask, why: String) {
        let id = ObjectIdentifier(task)
        guard !tries.contains(where: { $0.task == id }) else { return }
        tries.append((id, ["why": why, "ms": Int(Date().timeIntervalSince(linkBegan) * 1000)]))
        if tries.count > 8 { tries.removeFirst(tries.count - 8) }
    }

    /// *(w16)* `LinkWatch`: a link's WebSocket opened (any thread).
    func linkOpened(_ task: URLSessionWebSocketTask) {
        queue.async {
            guard task === self.socket else { return }
            self.linkOpen = true
            self.unopened = 0
            Self.log.notice("link \(self.generation): open in \(Int(Date().timeIntervalSince(self.linkBegan) * 1000)) ms")
        }
    }

    /// *(w16)* `LinkWatch`: what an attempt's DNS, TCP and TLS took (any thread). Kept for a link that never opened.
    func linkMeasured(_ task: URLSessionTask, _ timings: [String: Int], stuckIn: String?) {
        let id = ObjectIdentifier(task)
        queue.async {
            let shown = timings.map { "\($0.key)=\($0.value)" }.sorted().joined(separator: " ")
            Self.log.notice("link timings: \(shown, privacy: .public) stuck in \(stuckIn ?? "nothing", privacy: .public)")
            guard let at = self.tries.firstIndex(where: { $0.task == id }) else { return }
            self.tries[at].report.merge(timings.filter { $0.key != "ms" }) { old, _ in old }
            if let stuckIn { self.tries[at].report["stuck_in"] = stuckIn }
        }
    }

    /// *(w16)* The hello's `link`: how long since the Start (a `start`) or this link's try, and the tries before it.
    private func linkReport(start: Bool) -> [String: Any] {
        var report: [String: Any] = ["since_start_ms": Int(Date().timeIntervalSince(startedAt) * 1000),
                                     "attempt_ms": Int(Date().timeIntervalSince(linkBegan) * 1000)]
        if !start { report.removeValue(forKey: "since_start_ms") }
        if !tries.isEmpty { report["tries"] = tries.map(\.report) }
        tries = []
        return report
    }

    /// *(w16)* The hello that waited on the input goes: the input answered, or `helloWait` passed.
    private func releaseHello(_ gen: Int) {
        guard helloWaitsOn == gen else { return }
        helloWaitsOn = nil
        sendHello(gen)
    }

    /// The link's first message: `resume` for a session the server named, else `start` with the input as now named.
    private func sendHello(_ gen: Int) {
        guard gen == generation, let task = socket, !finished else { return }
        var hello: [String: Any]
        if let store, !store.pending {
            hello = ["type": "resume", "session_id": store.id]
        } else {
            var start: [String: Any] = ["type": "start", "realm": realm.rawValue, "agent": agent,
                                        "canon": "private", "mode": startMode.rawValue, "input": inputLabel,
                                        "sample_rate": Int(AudioCapture.sampleRate),
                                        "energy": config.energy]
            if let startID = store?.meta.start_id { start["start_id"] = startID }
            if let began = store?.meta.started_at { start["began_at"] = began }   // (w12) the phone's own Start time
            hello = start
        }
        hello["accepts_end"] = true   // (w12) this app ends the session when its server asks (`end`)
        hello["keep_wait"] = Self.keepWait   // (w16, CO4) and takes back a keep it could not send (`withdraw(keep:)`)
        if uploadOnly { hello["ended"] = true }   // (w17) ended here: only the rest goes, it records nothing
        if opus != nil { hello["codec"] = OpusFrames.codec }   // (w16) an older server ignores it and takes PCM
        hello["link"] = linkReport(start: hello["type"] as? String == "start")   // (w16) for the server's log
        Self.log.notice("link \(gen): hello \(hello["type"] as? String ?? "?", privacy: .public)")
        task.send(.string(Self.json(hello))) { [weak self] error in
            guard let self, error != nil else { return }
            self.queue.async { self.lost(gen) }
        }
        if inLine, hello["type"] as? String == "start" {
            queue.asyncAfter(deadline: .now() + Self.namingWait) { [weak self] in
                guard let self, gen == self.generation, self.inLine, !self.linkReady,
                      Self.line.holds(ObjectIdentifier(self)) else { return }
                self.lost(gen)   // no `started` and a later session waits: a new link, the same start_id
            }
        }
    }

    private func receive(_ task: URLSessionWebSocketTask, _ gen: Int) {
        task.receive { [weak self] result in
            guard let self else { return }
            if case .success(.string(let text)) = result {
                Self.log.notice("link \(gen): in \(Self.messageType(text), privacy: .public)")
            }
            self.queue.async {
                guard gen == self.generation else { return }
                switch result {
                case .success(.string(let text)):
                    self.handle(Data(text.utf8))
                    self.receive(task, gen)
                case .success(.data(let data)):
                    self.handle(data)
                    self.receive(task, gen)
                case .success:
                    self.receive(task, gen)
                case .failure(let error):
                    if !self.linkOpen {   // (w16) a link that failed before it opened: why, for the next hello
                        let ns = error as NSError
                        self.noteTry(task, why: "\(ns.domain) \(ns.code)")
                    }
                    self.lost(gen)
                }
            }
        }
    }

    private func lost(_ gen: Int) {
        guard gen == generation, !finished else { return }
        socket?.cancel(with: .goingAway, reason: nil)
        socket = nil
        linkReady = false
        linkOpus = false
        helloWaitsOn = nil
        inFlight = 0
        generation += 1
        outbox.removeAll { $0.strike != nil }                 // (d3) a STRIKE tap still here goes on no later link
        let state: LinkState = (store?.pending ?? true) ? .offline : .reconnecting
        tell { $0.linkChanged(state) }
        let delay = min(0.25 * pow(2, Double(retries)), 1.0)
        retries += 1
        queue.asyncAfter(deadline: .now() + delay) { [weak self] in self?.connect() }
    }

    private func handle(_ data: Data) {
        guard let msg = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let type = msg["type"] as? String else { return }
        Self.log.notice("link \(self.generation): handle \(type, privacy: .public)")
        switch type {
        case "started":
            // The first answer to this recording's start, or a repeated one (same start_id) after a lost reply.
            guard let store, let id = msg["session_id"] as? String, store.pending || id == store.id else { break }
            leaveLine()   // (w10) named: the next session to this server may send its start
            if !uploadOnly { PhoneBusy.shared.clear(server) }   // (w17) a recording's start answered: none waits
            do {
                try store.adopt(id)
            } catch {
                tell { $0.problem("could not name the local recording: \(error.localizedDescription)") }
            }
            let next = (msg["next_sample"] as? NSNumber)?.uint64Value ?? 0
            store.acked(next)
            nextToSend = min(next, store.samplesWritten)
            linkOpus = opus != nil && msg["codec"] as? String == OpusFrames.codec
            missedPauses(msg["paused_spans"])
            becameLive()
            if !settled { awaitingStatus = true }
            if capture == nil && !ending { startCapture() }
        case "resumed":
            let next = (msg["next_sample"] as? NSNumber)?.uint64Value ?? 0
            store?.acked(next)
            nextToSend = min(next, store?.samplesWritten ?? next)
            linkOpus = opus != nil && msg["codec"] as? String == OpusFrames.codec
            missedPauses(msg["paused_spans"])
            becameLive()
            if !settled { awaitingStatus = true }
            if capture == nil && !ending { startCapture() }
        case "status":
            strikeOn = msg["strike"] as? Bool ?? false        // (d3) absent (off, or an older server): never struck here
            if consentPending {
                if msg["consent"] as? Bool == true {
                    consentPending = false
                    store?.consentDelivered()
                } else if consentSentOn != generation {
                    sendConsent()
                }
            }
            statusSeenOn = generation
            confirmsByTap = msg.keys.contains("mode_at")   // (w16) a server that names his mode taps by their time
            store?.serverEndsOnce(msg.keys.contains("mode_by"))   // (w22 T2) kept: an END offline shows casual too
            confirm(mode: msg["mode"] as? String, talk: Self.reported("talk", in: msg),
                    modeAt: Self.reported("mode_at", in: msg))
            if let out = msg["ai_out"] as? Bool {
                // A status names no time: pauses the phone missed came on `resumed`.
                serverGate(out: out, at: nil, plain: out && msg.keys.contains("ai_out_reason")
                           && msg["ai_out_reason"] as? String != NoAIsLeave.reason)
                // (w15) Why it is off, as the server says, while no tap of his waits. *(review)* A leave the phone
                // missed is kept with no time made up: its own time comes with its `ai_out`. *(review of 49b7993, R8)*
                // Out with no reason (a server that says one), no tap of his waiting: a plain pause, no reason kept.
                if let store, store.pendingOut == nil {
                    if !out {
                        reportNoAIs(nil)
                    } else if msg["ai_out_reason"] as? String == NoAIsLeave.reason {
                        if store.meta.no_ais == nil { reportNoAIs(NoAIsLeave(by: "server")) }
                    } else if msg.keys.contains("ai_out_reason") {
                        reportNoAIs(nil)
                    }
                }
            } else if !settled && awaitingStatus {
                settle(serverOff: false)
            }
        case "event":
            switch msg["kind"] as? String {
            case "ai_out":
                // (review of 49b7993, R8) Whether it answers a tap of his, read before the gate confirms that tap.
                let answersTap = store?.intents.first(where: \.isRecord)?.type == "ai_out"
                if let from = (msg["at"] as? String).flatMap(Clock.parse), !offKnown.contains(where: { $0.to == nil }) {
                    offKnown.append(LocalSession.WallSpan(from: from, to: nil))   // (fix 2) a span it knows of
                }
                serverGate(out: true, at: (msg["at"] as? String).flatMap(Clock.parse),
                           held: (msg["samples"] as? NSNumber)?.uint64Value,
                           plain: msg["reason"] as? String != NoAIsLeave.reason)
                noAIsEchoed(msg, answersTap: answersTap)
            case "strike":
                // (d3) The server struck a span at his word: this phone's own recording of it goes silent too, in
                // place (sample = seconds x 16 kHz on both, as the phone's own words count it).
                if strikeOn, let store, let from = (msg["from"] as? NSNumber)?.doubleValue,
                   let to = (msg["to"] as? NSNumber)?.doubleValue, to > from, from >= 0 {
                    let rate = AudioCapture.sampleRate
                    do {
                        let n = try store.silence(from: UInt64((from * rate).rounded(.down)),
                                                  to: UInt64((to * rate).rounded(.up)))
                        Self.log.notice("strike: \(n, privacy: .public) samples silenced")
                    } catch {
                        Self.log.error("strike: the recording could not be silenced: \(error.localizedDescription)")
                    }
                }
                // (d3; Astra on 9ea22921, item 5) The screen let this session go (End, or a relaunch finishing it):
                // the screen hears nothing of it now, but its copy of the session is struck all the same.
                if strikeOn, model == nil, let owner = strikesTo, let id = store?.id, store?.pending == false {
                    Self.log.notice("strike: after End, to the phone's copy of \(id, privacy: .public)")
                    Self.onMain { owner.struckAfterEnd(data, session: id) }
                }
            case "ai_in":
                let back = (msg["at"] as? String).flatMap(Clock.parse) ?? Date()   // (fix 2) the span it knows closes
                offKnown = offKnown.map { $0.to == nil ? LocalSession.WallSpan(from: $0.from, to: back) : $0 }
                serverGate(out: false, at: nil)
                if store?.pendingOut == nil { reportNoAIs(nil) }
            case "mode": confirm(mode: msg["mode"] as? String, modeAt: confirmsByTap ? Self.namesNoTap : nil)
            case LocalSession.Intent.stay:
                // (w15 head B) The server has his STAY: it is not sent again.
                if let store, let stay = store.intents.first(where: \.isStay) { store.confirm(stay.seq) }
            case "react", "energy_feedback": answered(msg)
            default: break
            }
        case "leave":                                     // (w13 My Card) a card left, answered
            if let ref = msg["ref"] as? String { cardLeftAnswered(ref) }
        case "ack":
            if let n = (msg["samples"] as? NSNumber)?.uint64Value { store?.acked(n) }
            reportBehind()
        case "need":
            if let n = (msg["from_sample"] as? NSNumber)?.uint64Value { nextToSend = min(n, store?.samplesWritten ?? n) }
        case "end":
            // (w12) The server's End: only one naming this session, never one naming another or none.
            guard let store, !store.pending, msg["session_id"] as? String == store.id else { break }
            endAsked()
        case "stopped":
            // (w12) Only this session's end ends it: a `stopped` naming another session is not this one's.
            if let id = msg["session_id"] as? String, let store, !store.pending, id != store.id { break }
            if stoppedWithAudioUnsent() { return }
            finish()
            return
        case "transcript":
            measureTrip(msg)   // (w16, F64)
        case "card", "proposal":
            settled(says: Self.refs(msg))
            if let press = msg["highlight"] as? String { highlightAnswered(press) }   // (w22)
        case "more":
            // (w13) Its answer, or why there is none: a later MORE on the card is the screen's to ask.
            if let id = msg["id"] as? String { settled(more: id) }
        case "error":
            if linkOpus, msg["audio"] as? Bool == true {
                // (w16, review C2) The server could not read one of this link's Opus frames: resending the same bytes
                // would be refused every round. This session sends PCM from here, on a new link that asks for none.
                let why = msg["message"] as? String ?? ""
                Self.log.notice("link \(self.generation): an Opus frame refused (\(why, privacy: .public)); PCM from here")
                opus = nil
                lost(generation)
                return
            }
            if let ref = msg["ref"] as? String {
                answered(msg)
                settled(says: [ref])
                cardLeftAnswered(ref)                     // (w13 My Card) refused: it never will be taken
                highlightAnswered(ref)                    // (w22) a press refused, the same
            }
            if msg["code"] as? String == "unknown_session" {
                // The server no longer knows this session: nothing more can reach it.
                finish()
                return
            }
            if msg["code"] as? String == "phone_busy", store?.pending ?? true {
                // (w17) Another phone records (the server's FAMILIAR_ONE_PHONE): its words go on screen, whichever
                // session is there (`PhoneBusy`). This recording goes on, and its start is tried again on each new
                // link until the other phone ends.
                let words = msg["message"] as? String ?? "Another phone is recording. End it there first."
                PhoneBusy.shared.refused(server, words)
            }
            if ending, store?.pending ?? true, let code = msg["code"] as? String, Self.refusedForGood.contains(code) {
                // (w10) An ended session's start refused for good (the hello itself is wrong): every retry would be
                // refused the same way and hold the start screen's line and every later session's start. It ends
                // here; its recording stays on the phone. Any other error (the server's engines failed, say) is
                // tried again on the next link, as before.
                finish()
                return
            }
        default:
            break
        }
        // Link bookkeeping (ack, need, resumed) stays here; the main actor hears only what the screen shows.
        if Self.forScreen.contains(type) { tell { $0.received(data) } }
        pump()
    }

    private func becameLive() {
        linkReady = true
        retries = 0
        // (w16) The phone's lines sent lately go again first (the link that dropped may have lost them; the server
        // takes a ref once), then those still waiting.
        wordsOut = wordsSent.filter { -($0.sent ?? .distantPast).timeIntervalSinceNow <= Self.wordsResend } + wordsOut
        wordsSent = []
        // (w13) Questions not settled go again with their refs, after his taps and feedback (inserted before them
        // here), unless one already waits to go, or waits among what a relaunch holds (it goes after that audio). Each
        // goes at the barrier it was first queued at, never at 0: this link may resend audio from an earlier sample
        // (`resumed`, `need`), and the question goes after the audio before it; at once when the server has that.
        // (w13 My Card) So does each card left not answered, at its own place, after the questions.
        if let store {
            let heldCards = Set(held.compactMap { item -> String? in
                if case .leave(let ref) = item { return ref }
                return nil
            })
            let queuedCards = Set(outbox.compactMap(\.leave)).union(heldCards)
            outbox.insert(contentsOf: store.cardsLeft.filter { !queuedCards.contains($0.ref) }.map(Self.outgoing), at: 0)
        }
        let queuedSays = Set(outbox.compactMap(\.say)).union(heldSays)
        outbox.insert(contentsOf: says.indices.filter { !queuedSays.contains(says[$0].ref) }
            .map { toSend(say: $0) }, at: 0)
        // (w13) So does each MORE not answered, once per link, unless it already waits to go: the link that dropped took
        // its answer with it. After his taps, ahead of the questions (it waits for no audio).
        let queuedMores = Set(outbox.compactMap(\.more))
        outbox.insert(contentsOf: mores.filter { !queuedMores.contains($0.id) }
            .map { Outgoing(text: $0.text, barrier: 0, more: $0.id) }, at: 0)
        // Taps that went out on an earlier link and were never confirmed go again first, in order.
        if let store {
            let heldTaps = held.compactMap { item -> Int? in
                if case .tap(let seq) = item { return seq }
                return nil
            }
            let waiting = Set(outbox.compactMap(\.intent) + heldTaps)
            outbox.insert(contentsOf: store.intents.filter { !waiting.contains($0.seq) }.map(Self.outgoing), at: 0)
        }
        // So does feedback that went out and was not answered, unless it already waits to go.
        let queued = Set(outbox.compactMap(\.react))
        outbox.insert(contentsOf: unanswered.filter { !queued.contains($0["ref"] ?? "") }
            .map { Self.outgoing(react: $0) }, at: 0)
        // (w18) His prefs first of all, once on every link: a server restarted since, or another link's, hears them.
        queuePrefs()
        tell { $0.linkChanged(.live) }
    }

    /// The server's answer to feedback: its `react` (*(w14)* `energy_feedback`) event or an `error`, by its ref. A server
    /// before w7 echoes no ref on a `react`: then it is the first with that card and verdict, via phone. Nothing of what
    /// is answered goes again.
    private func answered(_ msg: [String: Any]) {
        let before = unanswered
        if let ref = msg["ref"] as? String {
            unanswered.removeAll { $0["ref"] == ref }
        } else if msg["via"] as? String == "phone", let id = msg["target_id"] as? String,
                  let verdict = msg["verdict"] as? String,
                  let first = unanswered.firstIndex(where: { $0["id"] == id && $0["verdict"] == verdict }) {
            unanswered.remove(at: first)
        }
        let waiting = Set(unanswered.compactMap { $0["ref"] })
        outbox.removeAll { item in item.react.map { !waiting.contains($0) } ?? false }
        let refused = msg["type"] as? String == "error"
        keepRatings(before.filter { !unanswered.contains($0) }, sent: !refused,
                    why: refused ? (msg["message"] as? String) ?? (msg["code"] as? String) ?? "refused" : nil)
    }

    /// *(w13)* Ratings answered (or never to be): each outcome kept with its card in this session's own feed, which
    /// tells the screen. A rating belongs to its session: after End this engine still delivers it, unseen.
    private func keepRatings(_ ratings: [[String: String]], sent: Bool, why: String?) {
        guard let store, !store.pending else { return }
        for rating in ratings where rating["type"] == "react" {
            guard let ref = rating["ref"] else { continue }
            LocalSession.settleRating(ref, in: store.id, sent: sent, why: why)
        }
    }

    /// *(w13)* These questions are settled (answered, refused, or given up): never sent again.
    private func settled(says refs: [String]) {
        guard !refs.isEmpty else { return }
        says.removeAll { refs.contains($0.ref) }
        outbox.removeAll { $0.say.map(refs.contains) ?? false }
    }

    /// *(w13)* MORE on this card is answered (its `more`, with text or an error) or given up: never sent again.
    private func settled(more id: String) {
        mores.removeAll { $0.id == id }
        outbox.removeAll { $0.more == id }
    }

    /// *(w13)* The refs a card or proposal settles: its `ref` and its `refs`.
    static func refs(_ msg: [String: Any]) -> [String] {
        var out = msg["refs"] as? [String] ?? []
        if let ref = msg["ref"] as? String, !out.contains(ref) { out.append(ref) }
        return out
    }

    /// Feedback just went out on this link: the screen hears of it, and it goes again if it is still unanswered
    /// `answerWait` from now on the same link.
    private func wentOut(_ ref: String) {
        tell { $0.feedbackWent(ref) }
        let gen = generation
        queue.asyncAfter(deadline: .now() + Self.answerWait) { [weak self] in
            guard let self, gen == self.generation, !self.finished,
                  let message = self.unanswered.first(where: { $0["ref"] == ref }),
                  !self.outbox.contains(where: { $0.react == ref }) else { return }
            self.outbox.append(Self.outgoing(react: message))
            self.pump()
        }
    }

    /// The server's off-the-record gate, from a `status` or an `ai_out`/`ai_in` event. It confirms his oldest
    /// unconfirmed tap when it matches; while a tap of his waits, it changes nothing (a report from before his taps
    /// reached the server). On a relaunch, the first report after `resumed` settles the gate. Otherwise a gate the
    /// phone did not ask for is a viewer's: followed on capture and screen, and an `ai_out` event's pause (from its
    /// time `at`) cut from the file, never below the samples the server says it holds (`held`).
    ///
    /// *(the Merge Captain's verification of 09eea77a, item 3)* `plain`: off with no reason (a viewer's plain pause, or
    /// a `status` that names none). It never confirms his LEAVE still waiting: that LEAVE is confirmed only by an
    /// `ai_out` with its reason, so a viewer's `ai_in` after a crossing plain pause never brings him back on.
    private func serverGate(out: Bool, at: Date?, held: UInt64? = nil, plain: Bool = false) {
        guard let store else { return }
        let waiting = store.pendingOut != nil
        if let tap = store.intents.first(where: \.isRecord), (tap.type == "ai_out") == out,
           !(plain && tap.reason == NoAIsLeave.reason) {
            store.confirm(tap.seq)
        }
        if !settled {
            if awaitingStatus { settle(serverOff: out) }
            return
        }
        guard !waiting, out != offRecord else { return }
        followViewer(out: out)
        if out, let at { cut([LocalSession.WallSpan(from: at, to: nil)], held: held ?? 0) }
    }

    /// (w15) An `ai_out` event's reason, while off (a late one, after his tap back on, changes nothing). *(the Merge
    /// Captain's review of 49b7993, R8)* It is kept only with the leave it echoes (`NoAIsLeave.matches`): an earlier
    /// LEAVE's echo, come late after his return and his own pause, never lands on that pause, nor on a later LEAVE. With
    /// no leave of his kept, a reason is the session's own only when no tap of his made this pause (a viewer's); a plain
    /// `ai_out` with no tap of his still waiting is the session's state now: a plain pause, no reason.
    private func noAIsEchoed(_ msg: [String: Any], answersTap: Bool) {
        guard let store, offRecord else { return }
        let waiting = store.pendingOut != nil
        let plain = msg["reason"] as? String != NoAIsLeave.reason
        if let kept = store.meta.no_ais {
            if kept.matches(event: msg) {
                reportNoAIs(NoAIsLeave.from(event: msg, known: kept))
            } else if plain, !waiting {
                reportNoAIs(nil)
            }
        } else if !plain, !answersTap, !waiting {
            reportNoAIs(NoAIsLeave.from(event: msg, known: nil))
        }
    }

    /// (w15) Why the session is off, kept in the session and *(review of 49b7993, R8)* told to the screen as a change
    /// from what was kept: the screen takes it only while it still shows that (a tap of his since then wins).
    private func reportNoAIs(_ leave: NoAIsLeave?) {
        guard let store, store.meta.no_ais != leave else { return }
        let was = store.meta.no_ais
        store.setNoAIs(leave)
        tell { $0.noAIsReported(was: was, now: leave) }
    }

    /// A gate change the phone did not ask for: followed on capture and screen.
    private func followViewer(out: Bool) {
        offRecord = out
        saveGates()
        updateRecording()
        tell { $0.gateChanged(on: !out) }
    }

    /// The pauses the server says this phone may have missed while away (`paused_spans`, wall time): the samples it
    /// recorded inside them leave its file now, before anything goes on this link. One still open with no tap of his
    /// waiting is followed at once, so nothing more is recorded into it.
    private func missedPauses(_ value: Any?) {
        let spans = (value as? [[String: Any]] ?? []).compactMap { item -> LocalSession.WallSpan? in
            guard let from = (item["from"] as? String).flatMap(Clock.parse) else { return nil }
            return LocalSession.WallSpan(from: from, to: (item["to"] as? String).flatMap(Clock.parse))
        }
        missed = spans
        for span in spans {                               // (fix 2) kept: an answer still to go may name one
            offKnown.removeAll { $0.from == span.from || $0.to == nil && span.to == nil }
            offKnown.append(span)
        }
        guard let store, !spans.isEmpty else { return }
        if settled, !offRecord, store.pendingOut == nil, spans.contains(where: { $0.to == nil }) {
            followViewer(out: true)
        }
        cut(spans)
    }

    /// Removes the samples recorded inside `spans` from the file, none of the first `held` (the server has them).
    private func cut(_ spans: [LocalSession.WallSpan], held: UInt64 = 0) {
        guard let store else { return }
        removed(store.remove(store.samples(during: spans, held: held)))
    }

    /// A removal's outcome: what waits to go moves with the file; a pending one is tried again shortly.
    private func removed(_ outcome: LocalSession.Outcome) {
        switch outcome {
        case .none:
            break
        case .removed(let removal):
            removalRetries = 0
            // The recording just lost a span said off the record: its words go, and a new run starts on the file as
            // it is now, so no time runs backwards.
            stopWords("a span said off the record left the recording")
            // (w16) Lines not sent yet may hold words from it, and their times are the file's before the cut: none
            // goes. Atlas's lines decide on what they said.
            wordsOut = []
            wordsSent = []
            outbox = outbox.map { var item = $0; item.barrier = removal.moved(item.barrier); return item }
            // (w15 head B) A STAY still waiting says where his tap is in the file as it is now; *(w22)* so does a press.
            if let store {
                outbox = outbox.map { item in
                    guard let seq = item.intent,
                          let tap = store.intents.first(where: { $0.seq == seq && ($0.isStay || $0.isHighlight) })
                    else { return item }
                    return Self.outgoing(tap)
                }
            }
            says = says.map { var item = $0; item.barrier = item.barrier.map(removal.moved); return item }   // (w13)
            // (w13 My Card) A card left inside the span was left off the record: the store let it go, so does this.
            let cards = Dictionary(uniqueKeysWithValues: (store?.cardsLeft ?? []).map { ($0.ref, $0) })
            outbox = outbox.compactMap { item in              // the rest carry their moved place in the message too
                guard let ref = item.leave else { return item }
                return cards[ref].map(Self.outgoing)
            }
            held.removeAll { if case .leave(let ref) = $0 { return cards[ref] == nil } else { return false } }
            tellCardsLeft()
            nextToSend = min(removal.moved(nextToSend), store?.samplesWritten ?? 0)
            tripEnd = 0   // (w16, F64) later lines' audio times are the cut file's
            reportRecorded()
            pump()
        case .pending:
            reportRecorded()   // the span no longer counts, though its samples are still in the file
            tell { $0.problem("could not remove an off-the-record span from the recording; trying again") }
            let delay = min(0.25 * pow(2, Double(removalRetries)), 5.0)
            removalRetries += 1
            queue.asyncAfter(deadline: .now() + delay) { [weak self] in self?.retryRemoval() }
        }
    }

    private func retryRemoval() {
        guard let store, !finished, store.pendingRemovalFrom != nil else { return }
        removed(store.retryRemoval())
    }

    /// The server's report confirms his mode taps (`confirmed`): *(w16, talk signal)* by their time when it names one
    /// (`modeAt`), else the oldest when its mode matches (a report that does not match is from before the tap reached
    /// it). The mode reported with no tap still waiting is kept for a relaunch, and the status's `talk` with it when it
    /// has the key (`talk`); by mode alone, not the talk of the report that confirmed a tap.
    private func confirm(mode: String?, talk: String?? = nil, modeAt: String?? = nil) {
        guard let store, let mode, let reported = Mode(rawValue: mode) else { return }
        let waited = store.pendingMode != nil
        let taps = store.intents.filter { $0.type == "mode" }
        let count = Self.confirmed(taps.map { ModeTap(mode: $0.mode ?? "", at: $0.tapped_at) }, reported: mode,
                                   modeAt: modeAt)
        for tap in taps.prefix(count) { store.confirm(tap.seq) }
        store.modeReported(reported, talk: (modeAt != nil || !waited) ? talk : nil)
    }

    /// *(w16, talk signal)* The server confirms mode taps by their time: its last `status` had `mode_at`. A `mode` event
    /// then confirms none.
    private var confirmsByTap = false

    /// *(w16, talk signal)* A mode tap waiting for the server, as a report confirms it: its mode and its own time (its
    /// `tapped_at`, its `at` on the wire).
    struct ModeTap: Equatable, Sendable {
        var mode: String
        var at: String
    }

    /// *(w16, talk signal)* How many of the mode taps waiting (oldest first) a report confirms, from the front. With
    /// `modeAt` (a `status` that has the key, nil inside for JSON null; or a `mode` event once the server confirms by
    /// time): the tap whose time it names and every one before it, sent before it in order; none when it names none of
    /// them, whatever the report's mode or talk. Without (an older server, or its switch off): the oldest, when its
    /// mode is the one reported.
    static func confirmed(_ taps: [ModeTap], reported mode: String, modeAt: String??) -> Int {
        guard let modeAt else { return taps.first?.mode == mode ? 1 : 0 }
        guard let at = modeAt, let i = taps.firstIndex(where: { $0.at == at }) else { return 0 }
        return i + 1
    }

    /// *(w16, talk signal)* A `modeAt` that names no tap: what a `mode` event confirms once the server confirms by time.
    static let namesNoTap: String?? = .some(nil)

    /// *(w16, talk signal)* A key of a status: its value (nil inside: JSON null), or nil with no key.
    static func reported(_ key: String, in msg: [String: Any]) -> String?? {
        guard msg.keys.contains(key) else { return nil }
        return .some(msg[key] as? String)
    }

    /// One tap of his: kept on disk with its boundary, then queued behind the audio before it. While a relaunch
    /// holds audio in memory, it waits among that audio and is queued when the gate settles.
    private func tap(_ type: String, mode: Mode? = nil, talk: String? = nil, at: String? = nil,
                     leave: NoAIsLeave? = nil) {
        guard let store else {
            var msg: [String: Any] = ["type": type]
            if let mode { msg["mode"] = mode.rawValue }
            if let talk { msg["talk"] = talk }
            if type == "mode" { msg["at"] = at ?? Clock.stamp() }
            if let leave { msg.merge(Self.leaveFields(leave)) { $1 } }
            enqueue(msg)
            return
        }
        lineUp(store.addIntent(type: type, mode: mode, talk: talk, tappedAt: at, leave: leave))
    }

    /// A tap kept on disk, queued behind the audio before it, or held among the audio a relaunch holds.
    private func lineUp(_ intent: LocalSession.Intent) {
        if settled {
            outbox.append(Self.outgoing(intent))
            pump()
        } else {
            held.append(.tap(intent.seq))
        }
    }

    private func finish() {
        guard !finished else { return }
        finished = true
        // (w10) Kept first: from here a relaunch resumes nothing, whatever the input's close takes.
        store?.markStopped()
        // (w13) A rating still unanswered now never will be: its card says so.
        keepRatings(unanswered, sent: false, why: "the session ended")
        Recorders.shared.left(ObjectIdentifier(self))
        leaveLine()
        stopWords("the session ended")
        updateRecording()
        observers.forEach(NotificationCenter.default.removeObserver)
        observers = []
        inputWatch?.cancel()
        inputWatch = nil
        closeInput()
        socket?.cancel(with: .normalClosure, reason: nil)
        socket = nil
        generation += 1
        tell { $0.sessionEnded() }
        if let done = onFinished {
            onFinished = nil
            Self.onMain(done)
        }
    }

    // MARK: audio

    /// Opens the input. A file input keeps its real-time clock in the local session: after a relaunch it carries on
    /// where the room would be now, never replaying what already played.
    ///
    /// *(w10)* The open runs off this queue (`AudioCapture.open`) and reports back here: this queue never waits for
    /// the audio system, so End is never held behind it. Each input is a run (`inputRun`); chunks from any other run
    /// (one closing, or replaced before it opened) are not recorded.
    private func startCapture() {
        guard capture == nil, opening == nil, !ending, !finished, let store else { return }
        var source = config.input
        var isFile = false
        let name = inputLabel
        if case .file(let url) = config.input {
            isFile = true
            if store.meta.input == name, let origin = store.meta.source_origin.flatMap(Clock.parse) {
                source = .file(Self.file(url, from: Date().timeIntervalSince(origin)))
            }
        }
        inputRun += 1
        inputOpens += 1
        let run = inputRun
        Self.log.notice("input: open run \(run)")
        let capture = AudioCapture(source: source, holder: inputHolder) { [weak self] pcm in
            guard let self else { return }
            let at = Date()
            self.queue.async { self.record(pcm, at: at, run: run) }
        }
        opening = capture
        let fromFile = isFile
        capture.open { [weak self] result in
            guard let self else {
                capture.close()   // its engine is gone: nothing will take this input
                return
            }
            self.queue.async { self.opened(capture, run: run, result, file: fromFile) }
        }
    }

    /// The input of run `run` opened, or did not: it becomes the session's input, unless End, the session's finish
    /// or another run came first, when it is closed again.
    private func opened(_ capture: AudioCapture, run: Int, _ result: Result<AudioCapture.Opened, Error>,
                        file isFile: Bool) {
        // Replaced or closed while it opened: `closeInput` already closed it.
        guard run == inputRun, opening === capture else { return }
        opening = nil
        Self.log.notice("input: run \(run) answered")
        switch result {
        case .success(let input):
            guard !ending, !finished, let store else {
                inputRun += 1
                capture.close()
                return
            }
            self.capture = capture
            inputLabel = input.name
            if store.meta.input != input.name {
                store.setSource(input: input.name, origin: isFile ? input.began : nil)
            }
            lastChunk = Date()                  // (w16) the watch counts from the open
            if isFile, case .file(let url) = config.input {
                if fileSeconds == nil { fileSeconds = Self.seconds(of: url) }
                let origin = store.meta.source_origin.flatMap(Clock.parse) ?? input.began
                fileEnds = fileSeconds.map { origin.addingTimeInterval($0) }
            }
            captureRetries = 0
            let live = input.name
            tell { $0.captureChanged(true, input: live) }
            if let gen = helloWaitsOn { releaseHello(gen) }   // (w16) the start names the input as it opened
        case .failure(let error):
            tell { $0.captureFailed("the input did not start: \(error.localizedDescription)") }
            if let gen = helloWaitsOn { releaseHello(gen) }   // (w16) the start goes with the name it had
            guard !ending, !finished else { break }
            // (w16, verify of ac48901 F1) A reopen that fails is the watch's to try again, on its 3 to 48 s backoff:
            // at once while interrupted (a call or Siri holds the input, so each quick try would only fail, every 5 s
            // for the length of a call; the watch's wait stops at 12 s then, and an input that never opened counts
            // from the began), else after three quick tries (the audio a call held can take a moment to come free
            // after its end).
            if interrupted || (lastReopen != nil && captureRetries >= Self.quickReopenTries) { break }
            // An input busy at launch (the audio session of the instance before) is tried again shortly.
            let delay = min(0.5 * pow(2, Double(captureRetries)), 5.0)
            captureRetries += 1
            queue.asyncAfter(deadline: .now() + delay) { [weak self] in
                guard let self, !self.finished, self.capture == nil else { return }
                self.startCapture()
            }
        }
        updateRecording()
    }

    /// A microphone that goes away, or a route that changes, is followed: the name on screen is the live route's, a
    /// stopped engine is started again, and an input that failed to start is tried again.
    private func observeInput() {
        guard case .microphone = config.input else { return }
        let center = NotificationCenter.default
        #if os(iOS)
        observers.append(center.addObserver(forName: AVAudioSession.routeChangeNotification, object: nil,
                                            queue: nil) { [weak self] _ in
            self?.queue.async { self?.inputRouteChanged() }
        })
        #endif
        observers.append(center.addObserver(forName: .AVAudioEngineConfigurationChange, object: nil,
                                            queue: nil) { [weak self] _ in
            self?.queue.async { self?.inputEngineChanged() }
        })
    }

    private func inputRouteChanged() {
        guard !finished, !ending else { return }
        if capture == nil, store != nil {
            startCapture()
        } else if let capture {
            // (w10) The route is read on the audio queue, never this one.
            capture.name { [weak self] name in
                guard let queue = self?.queue else { return }
                queue.async { [weak self] in
                    guard let self, self.capture === capture else { return }
                    self.inputLabel = name
                    self.tell { $0.captureChanged(true, input: name) }
                }
            }
        }
    }

    private func inputEngineChanged() {
        guard !finished, !ending, capture != nil else { return }
        closeInput(keepSession: true)   // (w16) in the background a deactivated session may not record again
        startCapture()   // opens after that close, in order (`AudioCapture.lifecycle`)
    }

    private func saveGates() {
        guard settled else { return }              // an unknown gate is never saved as a guess
        store?.setGates(consented: consented, offRecord: offRecord)
    }

    private func updateRecording() {
        recording = settled && consented && !offRecord && !ending && !finished && store != nil
        if !recording {
            stopWords(offRecord ? "off the record" : ending ? "the session is ending" : "not recording yet")
        }
    }

    /// The pending consent, ahead of every message and every sample not yet sent: the server takes no company audio
    /// before it. Once per link; a later status confirms it.
    private func sendConsent() {
        consentSentOn = generation
        var msg: [String: Any] = ["type": "consent"]
        if let consentNote { msg["note"] = consentNote }
        outbox.insert(Outgoing(text: Self.json(msg), barrier: 0), at: 0)
    }

    /// Fixes a relaunched session's off-the-record gate. What the relaunch held before any tap of his goes to the file
    /// only when the saved gate and the server's (`serverOff`: a pause made while the phone was gone; nil when the
    /// server never answered) are both on, and never what was recorded inside a pause `resumed` named; what came after
    /// his own tap back on is his. An unknown saved gate follows the server, and stays off without it. His taps *(w12)*
    /// and typed lines take their boundaries in the file as it is written. What an earlier launch wrote inside a missed
    /// pause already left the file on `resumed`.
    private func settle(serverOff: Bool?) {
        guard !settled else { return }
        settled = true
        awaitingStatus = false
        let gateOff = localOff == true || (serverOff ?? (localOff == nil))
        localOff = nil
        if !tappedUnsettled { offRecord = gateOff }
        saveGates()
        updateRecording()
        let waiting = held
        held = []
        heldSamples = 0
        let on = !offRecord
        tell { $0.gateChanged(on: on) }
        guard let store else { return }
        var wrote = false
        for item in waiting {
            switch item {
            case .audio(let pcm, let authorized, let at):
                guard consented, authorized || (!gateOff && !LocalSession.inside(at, missed)) else { continue }
                do {
                    try store.append(pcm, at: at)
                    wrote = true
                } catch {
                    tell { $0.problem("could not write the recording: \(error.localizedDescription)") }
                }
            case .tap(let seq):
                if let intent = store.place(seq, at: store.samplesWritten) { outbox.append(Self.outgoing(intent)) }
            case .say(let text, let ref):
                // Settled meanwhile (End); else its barrier falls here among the audio, kept for a new link (w13).
                guard let i = says.firstIndex(where: { $0.ref == ref }) else { continue }
                says[i].barrier = store.samplesWritten
                outbox.append(Outgoing(text: Self.placed(text, at: store.samplesWritten), barrier: store.samplesWritten,
                                       say: ref))
            case .leave(let ref):
                if let card = store.placeCardLeft(ref, at: store.samplesWritten) { outbox.append(Self.outgoing(card)) }
            }
        }
        // What waited was taken before End, if End came meanwhile: it is part of the session.
        if wrote, ending { store.markEnd(at: store.samplesWritten) }
        Self.log.notice("settle: \(waiting.count) held, \(store.samplesWritten) samples written, ending \(self.ending)")
        if wrote { reportRecorded() }
        pump()
    }

    private func record(_ pcm: Data, at: Date, run: Int) {
        guard run == inputRun else { return }   // (w10) an input closing, or replaced before it opened
        lastChunk = at                          // (w16) the input delivers: the watch rests
        reopens = 0
        // (T4) And the dead man's notification moves on, on or off the record: it comes only once audio stops.
        if deadManArmed.map({ at.timeIntervalSince($0) >= DeadMan.every || at < $0 }) ?? true {
            deadManArmed = at
            tell { $0.inputHeard() }
        }
        if interrupted, at > interruptedAt {
            // (w16, review C3) An interruption whose input still delivers, or came back by itself: it hears. Only a
            // chunk captured after the began says so (verify of ac48901 F4): one from before it, reaching this queue
            // after it, is no news of the input.
            interrupted = false
            let name = inputLabel
            tell { $0.captureChanged(true, input: name) }
        }
        if !settled {
            // Held in memory, never on disk, until the gate is known; a known Off, his own Off or a missing consent
            // takes nothing.
            let authorized = tappedUnsettled
            guard consented, !ending, !finished, heldSamples < Self.maxHeldSamples,
                  authorized ? !offRecord : localOff != true else { return }
            held.append(.audio(pcm, authorized: authorized, at: at))
            heldSamples += pcm.count / 2
            return
        }
        guard recording, let store else { return }
        let first = store.samplesWritten
        do {
            try store.append(pcm, at: at)
        } catch {
            tell { $0.problem("could not write the recording: \(error.localizedDescription)") }
            return
        }
        hear(pcm, at: first)
        reportRecorded()
        reportBehind()
        pump()
    }

    /// *(w16)* Tells the screen how far the server is behind the phone: the whole seconds recorded and not yet acked,
    /// each time that number changes (once a second at most while it grows; the screen shows it from
    /// `AppModel.behindShownFrom`).
    private func reportBehind() {
        guard let store else { return }
        let unacked = store.samplesWritten > store.samplesAcked ? store.samplesWritten - store.samplesAcked : 0
        let seconds = Int(Double(unacked) / AudioCapture.sampleRate)
        guard seconds != toldBehind else { return }
        toldBehind = seconds
        let source = ObjectIdentifier(self)
        tell { $0.behindChanged(seconds, from: source) }
    }

    // MARK: the day's recording time (w7)

    /// Tells the screen how long has been recorded today (the phone's local day): every other stored session's
    /// recording in the day, read once per day, and this one's. Only when the total passes a whole second or the day
    /// changes, so the screen hears of it once a second at most while recording, not at all while nothing is
    /// recorded, and the whole seconds it shows are always those of what is on disk.
    private func reportRecorded() {
        guard let store else { return }
        let now = Date()
        guard let day = Calendar.current.dateInterval(of: .day, for: now) else { return }
        if toldDay != day {
            toldDay = day
            toldOthers = LocalSession.recorded(in: day, except: store.dir.lastPathComponent)
            toldTotal = -1
        }
        let mine = store.recorded(in: day)
        let others = toldOthers
        let session = store.recordedInAll
        guard Int(others + mine) != toldTotal || Int(session) != toldSession else { return }
        toldTotal = Int(others + mine)
        toldSession = Int(session)
        let source = ObjectIdentifier(self)
        tell { $0.recordedChanged(RecordedToday(day: day, others: others, mine: mine, session: session), from: source) }
    }

    // MARK: the round trip (w16, F64)

    /// *(w16, F64)* A final transcript line just arrived: from when it was said (its `audio_end` on the phone's own
    /// clock, `LocalSession.recordedAt`) to now is the round trip, told to the screen at each arrival. A line no later
    /// in the audio than one already measured (sent again, or out of order) is not measured.
    private func measureTrip(_ msg: [String: Any]) {
        guard msg["final"] as? Bool != false, let store,
              let end = (msg["audio_end"] as? NSNumber)?.doubleValue, end.isFinite, end > tripEnd else { return }
        tripEnd = end
        let said = store.recordedAt(UInt64((end * AudioCapture.sampleRate).rounded()))
        let trip = max(0, Date().timeIntervalSince(said))
        let source = ObjectIdentifier(self)
        tell { $0.tripChanged(trip, from: source) }
    }

    // MARK: the phone's own words

    /// A chunk just recorded, at its sample in the session, goes to the recognizer too; the first one on the record
    /// starts a run.
    /// *(w16)* The run goes on in the background too: its final lines go to the server, which decides on them at once.
    /// *(w15, review)* And it hears for the rule there, not only for the screen.
    private func hear(_ pcm: Data, at sample: UInt64) {
        if words != nil, -wordsHeard.timeIntervalSinceNow > Self.wordsQuiet {
            stopWords("nothing from the words for \(Int(Self.wordsQuiet)) s; starting again")   // (w16) a stalled run
        }
        if words == nil { startWords() }
        words?.feed(pcm, at: sample)
    }

    private func startWords() {
        guard config.words != .off, wordsOn else { return }
        wordsRun += 1
        let run = wordsRun
        watch.clear()
        let model = self.model
        let source = ObjectIdentifier(self)
        // The screen hears of the run before anything the run reports.
        Self.onMain { if let model, model.isLive(source) { model.wordsStarted(run) } }
        let screen = Self.wordsReport(to: model, run: run, source: source)
        // (w16) A final result is also a line for the server (`words`), on this queue; *(w15, review)* every result is
        // read there for the rule too, in order, whatever the screen is doing.
        wordsFailed = false
        wordsHeard = Date()
        let report: @Sendable (WordsEvent) -> Void = { [weak self] event in
            screen(event)
            guard let self else { return }
            self.queue.async { self.wordsEvent(event, run: run) }
        }
        switch config.words {
        case .relay(let address):
            if let relay = RelayWords(address, report: report) {
                words = relay
            } else {
                report(.status(.unavailable("FAMILIAR_WORDS names no relay at \(address)")))
                words = NoWords()
            }
        default:
            words = SpeechWords(report: report)
        }
    }

    /// *(w16)* What the run hearing now reported, on this queue: a final result goes as a line; a failure starts a new
    /// run after a wait (`wordsRetry`, doubled each time in a row, at most 5 min), unless a status after it says the
    /// run recovered. *(w15, review; Atin, Dec 3, 9:16 AM)* A result that holds a speaker's request for no AIs, while
    /// recording on the record, also asks him on a card (`by` phone, `at` now), whatever the screen is doing; nothing
    /// else changes. A stopped run's late reports go nowhere.
    private func wordsEvent(_ event: WordsEvent, run: Int) {
        guard run == wordsRun, words != nil else { return }
        wordsHeard = Date()
        switch event {
        case .result(let result):
            wordsRetries = 0
            if let found = watch.read(result.text, final: result.final), recording, !offRecord {
                let ask = NoAIsAsk(by: "phone", heard: found, at: Clock.stamp())
                tell { $0.noAIsAsked(ask) }
            }
            if result.final { phoneLine(result, run: run) }
        case .status(let status):
            guard case .unavailable = status else {
                wordsFailed = false
                return
            }
            wordsFailed = true
            let wait = min(Self.wordsRetry * pow(2, Double(min(wordsRetries, 8))), 300)
            wordsRetries += 1
            queue.asyncAfter(deadline: .now() + wait) { [weak self] in
                guard let self, run == self.wordsRun, self.wordsFailed, !self.finished else { return }
                self.stopWords("the words failed; starting again")   // the next chunk on the record starts a run
            }
        }
    }

    /// *(w16)* A final result of the run hearing now: a `words` line for the server, sent ahead of any audio still to
    /// go. Only the current run's (a run stops the moment recording does, so never off the record), never one with no
    /// word in it, nor one with a span that is no span (not finite, backwards, or over 120 s). `said_at` is when its
    /// last sample was recorded.
    private func phoneLine(_ result: WordsResult, run: Int) {
        guard run == wordsRun, words != nil, !finished, result.start.isFinite, result.end.isFinite, result.start >= 0,
              result.end >= result.start, result.end - result.start <= 120 else { return }
        let text = String(result.text.split(whereSeparator: \.isWhitespace).joined(separator: " ").prefix(2_000))
        guard text.contains(where: { $0.isLetter || $0.isNumber }) else { return }
        wordsSeq += 1
        let said = store?.recordedAt(UInt64(result.end * AudioCapture.sampleRate)) ?? Date()
        let message: [String: Any] = ["type": "words", "text": text, "audio_start": result.start,
                                      "audio_end": result.end, "ref": "w\(wordsTag)-\(wordsSeq)",
                                      "said_at": Clock.stamp(said)]
        wordsOut.append(WordsLine(text: Self.json(message)))
        if wordsOut.count > Self.wordsKept { wordsOut.removeFirst(wordsOut.count - Self.wordsKept) }
        pump()
    }

    /// The words run in the foreground and the background alike (w16; *(w15, review)* the run hears a speaker's
    /// request with the screen locked); the day's time is told again on return.
    private func observeApp() {
        #if canImport(UIKit)
        let center = NotificationCenter.default
        // (w16) The words no longer stop in the background: their lines go to the server, seen or not. A run that
        // failed there (the system may refuse the recognizer to an app behind the lock) starts again on return.
        observers.append(center.addObserver(forName: UIApplication.willEnterForegroundNotification, object: nil,
                                            queue: nil) { [weak self] _ in
            guard let self else { return }
            self.queue.async {
                if self.wordsFailed { self.stopWords("the run failed while the app was in the background") }
                self.reportRecorded()
            }
        })
        // Midnight, a clock change or another time zone starts another day, paused or not.
        for name in [UIApplication.significantTimeChangeNotification, Notification.Name.NSSystemTimeZoneDidChange] {
            observers.append(center.addObserver(forName: name, object: nil, queue: nil) { [weak self] _ in
                guard let self else { return }
                self.queue.async { self.reportRecorded() }
            })
        }
        #endif
    }

    private static func wordsReport(to model: AppModel?, run: Int, source: ObjectIdentifier)
        -> @Sendable (WordsEvent) -> Void {
        { [weak model] event in
            let target = model
            onMain { if let target, target.isLive(source) { target.wordsReported(event, run: run) } }
        }
    }

    /// On the main queue, in the order called: a run's reports never pass each other or its start.
    private static func onMain(_ body: @escaping @MainActor @Sendable () -> Void) {
        DispatchQueue.main.async { MainActor.assumeIsolated(body) }
    }

    /// Stops the run at once (its words leave the screen); the next chunk on the record starts a new one.
    private func stopWords(_ why: String) {
        guard let words else { return }
        self.words = nil
        watch.clear()
        words.stop()
        let run = wordsRun
        let model = self.model
        let source = ObjectIdentifier(self)
        Self.onMain { if let model, model.isLive(source) { model.wordsStopped(run, why: why) } }
    }

    // MARK: sending

    private func enqueue(_ message: [String: Any], barrier: UInt64 = 0) {
        outbox.append(Outgoing(text: Self.json(message), barrier: barrier))
        pump()
    }

    /// Sends what may go now, in order: audio up to the next message's barrier, then the message. Once End is kept
    /// and everything before it is out and acked, `stop`, once per link. Nothing goes before the link's first
    /// `status` (a pause made elsewhere is known first); a pending consent then goes first.
    private func pump() {
        guard let task = socket, linkReady, let store, !store.pending, statusSeenOn == generation else { return }
        while inFlight < Self.maxInFlight {
            // (w16) The phone's own lines first: they wait for no audio, so a card comes while the audio is behind. A
            // consent still to confirm goes first, and nothing goes past a removal still pending.
            if !wordsOut.isEmpty, store.pendingRemovalFrom == nil, !consentPending {
                var line = wordsOut.removeFirst()
                sendFrame(task, .string(line.text))
                line.sent = Date()                        // the resend window runs from here, not from when it was heard
                wordsSent.removeAll { -($0.sent ?? .distantPast).timeIntervalSinceNow > Self.wordsResend }
                wordsSent.append(line)
                continue
            }
            // A removal still pending holds back everything from its first span: no audio, message or stop past it.
            let cutFrom = store.pendingRemovalFrom
            let sendable = min(store.samplesWritten, cutFrom ?? .max)
            let limit = outbox.first.map { min($0.barrier, sendable) } ?? sendable
            if nextToSend < limit {
                guard sendAudio(task, store, upTo: limit) else { return }
                continue
            }
            if let head = outbox.first, cutFrom.map({ head.barrier <= $0 }) ?? true {
                outbox.removeFirst()
                // (w15, the Captain's fix 2) A request made in a span it knows was off the record: its words stay here.
                if let asked = head.asked, let unheard = head.unheard, Self.askedOff(asked, offKnown) {
                    sendFrame(task, .string(unheard))
                } else {
                    sendFrame(task, .string(head.text))
                }
                if let ref = head.react { wentOut(ref) }
                if let ref = head.say { tell { $0.sayWent(ref) } }
                continue
            }
            // An unsettled relaunch may still owe the file what it holds in memory: stop waits for it.
            if settled, cutFrom == nil, let end = store.endSample, store.samplesAcked >= end, stopSentOn != generation {
                stopSentOn = generation
                sendFrame(task, .string(Self.json(["type": "stop"])))
            }
            return
        }
    }

    private func sendAudio(_ task: URLSessionWebSocketTask, _ store: LocalSession, upTo limit: UInt64) -> Bool {
        let most = linkOpus ? Self.opusFrameSamples : Self.frameSamples
        let count = Int(min(UInt64(most), limit - nextToSend))
        guard let pcm = try? store.read(from: nextToSend, count: count), !pcm.isEmpty else { return false }
        var header = nextToSend.bigEndian
        var frame = Data(bytes: &header, count: 8)
        if linkOpus {
            // (w16) Encoded as it goes; the file stays PCM. If a frame will not encode, this engine stops asking for
            // Opus: a new link, which goes on in PCM.
            guard let body = opus?.body(pcm) else {
                Self.log.error("link \(self.generation): a frame did not encode as Opus; PCM from the next link")
                opus = nil
                lost(generation)
                return false
            }
            frame.append(body)
        } else {
            frame.append(pcm)
        }
        nextToSend += UInt64(pcm.count / 2)
        sendFrame(task, .data(frame))
        return true
    }

    private func sendFrame(_ task: URLSessionWebSocketTask, _ message: URLSessionWebSocketTask.Message) {
        inFlight += 1
        let gen = generation
        task.send(message) { [weak self] error in
            guard let self else { return }
            self.queue.async {
                guard gen == self.generation else { return }
                self.inFlight -= 1
                if error != nil {
                    self.lost(gen)
                } else {
                    self.pump()
                }
            }
        }
    }

    // MARK: helpers

    /// To the screen, if this is still its session's engine (w10: an ended session finishes on its own, unseen).
    private func tell(_ body: @escaping @MainActor @Sendable (AppModel) -> Void) {
        let model = self.model
        let source = ObjectIdentifier(self)
        // (w10) The main queue, in order: what was told before End reaches the screen before End's start screen.
        Self.onMain {
            if let model, model.isLive(source) { body(model) }
        }
    }

    /// A file URL with a media fragment `#t=<seconds>`: AudioCapture starts that far into the file.
    private static func file(_ url: URL, from seconds: TimeInterval) -> URL {
        guard seconds > 0, var parts = URLComponents(url: url, resolvingAgainstBaseURL: false) else { return url }
        parts.fragment = "t=" + String(format: "%.3f", seconds)
        return parts.url ?? url
    }

    private static func outgoing(_ intent: LocalSession.Intent) -> Outgoing {
        var message: [String: Any] = intent.message
        // (w15) His STAY goes at once, ahead of the backlog, and says where his tap was in it (`samples`).
        if intent.isStay { message["samples"] = NSNumber(value: intent.sample) }
        if intent.isHighlight { message["sample"] = NSNumber(value: intent.sample) }   // (w22) the sample at the press
        var item = Outgoing(text: json(message), barrier: intent.isStay ? 0 : intent.sample, intent: intent.seq)
        // (w15, the Captain's fix 2) A no-AIs answer with the request's words: the same without them, for `pump`.
        if intent.heard != nil, let asked = intent.at.flatMap(Clock.parse) {
            message["heard"] = nil
            item.asked = asked
            item.unheard = json(message)
        }
        return item
    }

    /// *(w15, the Captain's fix 2)* Whether a request made at `asked` was made off the record, as the server reads it:
    /// inside one of `spans`, widened by `askEdge` before it and `askLag` after it (a request's `at` is when its words
    /// were final, after they were said).
    static func askedOff(_ asked: Date, _ spans: [LocalSession.WallSpan]) -> Bool {
        spans.contains { span in
            asked.timeIntervalSince(span.from) >= -askEdge && (span.to.map { asked.timeIntervalSince($0) <= askLag } ?? true)
        }
    }
    static let askEdge: TimeInterval = 1
    static let askLag: TimeInterval = 10

    private static func outgoing(react message: [String: String]) -> Outgoing {
        Outgoing(text: json(message), barrier: 0, react: message["ref"])
    }

    /// (w15) The fields an `ai_out` carries for a speaker's request.
    private static func leaveFields(_ leave: NoAIsLeave) -> [String: Any] {
        var out: [String: Any] = ["reason": NoAIsLeave.reason, "by": leave.by]
        if let at = leave.asked_at ?? leave.left_at { out["at"] = at }   // when the request was made
        if let heard = leave.heard { out["heard"] = heard }
        return out
    }

    private static func json(_ object: [String: Any]) -> String {
        guard let data = try? JSONSerialization.data(withJSONObject: object) else { return "{}" }
        return String(decoding: data, as: UTF8.self)
    }

    /// A message's type, for the log.
    private static func messageType(_ text: String) -> String {
        guard let data = text.data(using: .utf8),
              let msg = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return "?" }
        return msg["type"] as? String ?? "?"
    }
}

/// A run that hears nothing (a relay address that names none): it holds the run's place, so no new run starts.
private final class NoWords: WordsSource {
    func feed(_ pcm: Data, at sample: UInt64) {}
    func stop() {}
}

/// *(w10)* The order in which sessions not yet named by their server may send their first `start`: per server, the
/// order they joined (began on this phone). `turn` says whether a session is first for its server; if not, its `retry`
/// runs once the line moves (a session ahead of it named or finished).
private final class NamingLine: @unchecked Sendable {
    private let lock = NSLock()
    private var order: [(id: ObjectIdentifier, server: String)] = []
    private var waiting: [ObjectIdentifier: @Sendable () -> Void] = [:]

    /// Joins at the back of `server`'s line; always true, for the caller to keep.
    func join(_ id: ObjectIdentifier, server: URL) -> Bool {
        lock.withLock { order.append((id, server.absoluteString)) }
        return true
    }

    /// True when no session ahead of `id` to its server is still waiting to be named; otherwise `retry` is kept and
    /// runs when the line moves.
    func turn(_ id: ObjectIdentifier, retry: @escaping @Sendable () -> Void) -> Bool {
        lock.withLock {
            guard let mine = order.firstIndex(where: { $0.id == id }) else { return true }
            let server = order[mine].server
            guard order[..<mine].contains(where: { $0.server == server }) else { return true }
            waiting[id] = retry
            return false
        }
    }

    /// True when a later session to the same server waits behind `id`.
    func holds(_ id: ObjectIdentifier) -> Bool {
        lock.withLock {
            guard let mine = order.firstIndex(where: { $0.id == id }) else { return false }
            return order[(mine + 1)...].contains { $0.server == order[mine].server }
        }
    }

    /// `id` was named or finished: every waiting session looks again.
    func leave(_ id: ObjectIdentifier) {
        let wake: [@Sendable () -> Void] = lock.withLock {
            order.removeAll { $0.id == id }
            waiting[id] = nil
            defer { waiting = [:] }
            return Array(waiting.values)
        }
        wake.forEach { $0() }
    }
}

/// *(w12)* Every session engine in the process that has not finished, so nothing records unseen (Dec 3: a session
/// begun by a Start right after an offline End recorded and streamed for hours, and no End ever reached it). Weak
/// references under a lock, oldest first: each engine joins when it is made, says when it stops taking audio (End),
/// and leaves when it finishes or goes. One engine per recording: a second engine for a recording already held is
/// refused. Each change is posted on the main queue (`changed`), for the screens.
final class Recorders: @unchecked Sendable {
    static let shared = Recorders()
    static let changed = Notification.Name("com.gregorovich.familiar.recorders")

    private struct Entry {
        let id: ObjectIdentifier
        weak var engine: SessionEngine?
        let recording: String
        var ending: Bool
    }

    private let lock = NSLock()
    private var entries: [Entry] = []

    /// Joins `engine` for `recording`; false (and nothing kept) when another engine not finished already holds it.
    func join(_ engine: SessionEngine, recording: String, ending: Bool) -> Bool {
        let joined: Bool = lock.withLock {
            entries.removeAll { $0.engine == nil }
            guard !entries.contains(where: { $0.recording == recording }) else { return false }
            entries.append(Entry(id: ObjectIdentifier(engine), engine: engine, recording: recording, ending: ending))
            return true
        }
        if joined { post() }
        return joined
    }

    /// `engine` takes no more audio (End): it is finishing, no longer a recorder.
    func ended(_ engine: SessionEngine) {
        let id = ObjectIdentifier(engine)
        lock.withLock {
            if let i = entries.firstIndex(where: { $0.id == id }) { entries[i].ending = true }
        }
        post()
    }

    /// The engine finished, or is gone.
    func left(_ id: ObjectIdentifier) {
        let removed: Bool = lock.withLock {
            let before = entries.count
            entries.removeAll { $0.id == id || $0.engine == nil }
            return entries.count != before
        }
        if removed { post() }
    }

    /// Every engine still taking audio, or able to (not ended, not finished), oldest first.
    var recording: [SessionEngine] {
        lock.withLock { entries.filter { !$0.ending }.compactMap(\.engine) }
    }

    /// True while `engine` has not finished (ended or not).
    func holds(_ engine: SessionEngine) -> Bool {
        let id = ObjectIdentifier(engine)
        return lock.withLock { entries.contains { $0.id == id && $0.engine != nil } }
    }

    /// The engine not finished that holds `recording`, if any.
    func holder(of recording: String) -> SessionEngine? {
        lock.withLock { entries.first { $0.recording == recording }?.engine }
    }

    private func post() {
        DispatchQueue.main.async { NotificationCenter.default.post(name: Self.changed, object: nil) }
    }
}

/// *(w17)* The words of the last `phone_busy` refusal, by server: another phone records there, and this phone's start
/// waits. Kept apart from every engine, so they show on whichever session is on screen (after an End then a Start, the
/// refusals may reach the ended engine first in line, which is not), until a recording's start to that server is
/// answered or a Start begins anew. Each change is posted on the main queue (`changed`).
final class PhoneBusy: @unchecked Sendable {
    static let shared = PhoneBusy()
    static let changed = Notification.Name("com.gregorovich.familiar.phonebusy")

    private let lock = NSLock()
    private var byServer: [String: String] = [:]

    func words(for server: URL) -> String? { lock.withLock { byServer[server.absoluteString] } }

    func refused(_ server: URL, _ words: String) { set(server, words) }

    func clear(_ server: URL) { set(server, nil) }

    private func set(_ server: URL, _ words: String?) {
        let changed: Bool = lock.withLock {
            guard byServer[server.absoluteString] != words else { return false }
            byServer[server.absoluteString] = words
            return true
        }
        if changed {
            DispatchQueue.main.async { NotificationCenter.default.post(name: Self.changed, object: nil) }
        }
    }
}

/// *(w16)* The delegate of an engine's links: when each link's WebSocket opens, and what each attempt's DNS, TCP and
/// TLS took (`URLSessionTaskMetrics`, which comes when an attempt ends). Holds its engine weakly.
final class LinkWatch: NSObject, URLSessionWebSocketDelegate, @unchecked Sendable {
    weak var engine: SessionEngine?

    func urlSession(_ session: URLSession, webSocketTask: URLSessionWebSocketTask,
                    didOpenWithProtocol protocol: String?) {
        engine?.linkOpened(webSocketTask)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didFinishCollecting metrics: URLSessionTaskMetrics) {
        engine?.linkMeasured(task, Self.timings(metrics), stuckIn: Self.stuck(metrics))
    }

    /// The step an attempt began and never finished (`dns`, `tcp`, `tls`, `upgrade`), or nil.
    static func stuck(_ metrics: URLSessionTaskMetrics) -> String? {
        guard let t = metrics.transactionMetrics.last else { return "dns" }
        if t.domainLookupStartDate != nil && t.domainLookupEndDate == nil { return "dns" }
        if t.connectStartDate != nil && t.connectEndDate == nil {
            return t.secureConnectionStartDate == nil ? "tcp" : "tls"
        }
        if t.connectStartDate == nil && t.fetchStartDate != nil && t.domainLookupEndDate == nil { return "dns" }
        if t.requestStartDate != nil && t.responseStartDate == nil { return "upgrade" }
        return nil
    }

    /// Milliseconds: the whole attempt, then DNS, TCP, TLS and the upgrade where each happened.
    static func timings(_ metrics: URLSessionTaskMetrics) -> [String: Int] {
        func ms(_ from: Date?, _ to: Date?) -> Int? {
            guard let from, let to else { return nil }
            return Int((to.timeIntervalSince(from) * 1000).rounded())
        }
        var out: [String: Int] = ["ms": Int((metrics.taskInterval.duration * 1000).rounded())]
        guard let t = metrics.transactionMetrics.last else { return out }
        out["dns_ms"] = ms(t.domainLookupStartDate, t.domainLookupEndDate)
        out["tcp_ms"] = ms(t.connectStartDate, t.secureConnectionStartDate ?? t.connectEndDate)
        out["tls_ms"] = ms(t.secureConnectionStartDate, t.secureConnectionEndDate)
        out["upgrade_ms"] = ms(t.requestStartDate, t.responseStartDate)
        return out
    }
}
