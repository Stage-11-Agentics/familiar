import SwiftUI
import UIKit
import XCTest

/// The full card Atin asked for while testing 0.6 (w12, seat W12 Card), on the app's own code with a fixed clock: talk
/// times that count down in the phone's zone, a person's link keys with and without the server's `links`, and the
/// links and named works in their text. `testShots` draws the card to `/tmp/familiar-shots/w12-*.png` on the machine
/// running the simulator, for a person to look at.
@MainActor
final class W12Probes: XCTestCase {
    private let pacific = TimeZone(identifier: "America/Los_Angeles")!
    private let tokyo = TimeZone(identifier: "Asia/Tokyo")!

    /// `2026-12-05T17:00:00-08:00` and the like.
    private func at(_ text: String) throws -> Date {
        try XCTUnwrap(Clock.parse(text), text)
    }

    private func talk(_ start: Date, minutes: Double? = 30, stage: String = "Stage 2",
                      title: String = "Slow drift", url: String = "") -> Talk {
        Talk(startsAt: start, endsAt: minutes.map { start.addingTimeInterval($0 * 60) }, stage: stage, title: title,
             url: url)
    }

    // MARK: talk times

    func testTheCountdownInEachRange() throws {
        let start = try at("2026-12-05T17:00:00-08:00")
        let t = talk(start)
        let cases: [(TimeInterval, String)] = [
            (3 * 3600, "in 3 h"), (2 * 3600 + 1, "in 2 h"), (2 * 3600, "in 2 h"), (2 * 3600 - 60, "in 1 h 59 min"), (2 * 3600 - 59, "in 2 h"),
            (85 * 60 + 5, "in 1 h 26 min"), (85 * 60, "in 1 h 25 min"), (3600, "in 1 h"), (3600 - 59, "in 1 h"), (3600 - 60, "in 59 min"),
            (25 * 60, "in 25 min"), (30, "in 1 min"), (48 * 3600 - 60, "in 47 h"), (48 * 3600, "in 2 d"),
            (69 * 3600, "in 2 d"), (0, "now"), (-29 * 60, "now"), (-30 * 60, "ended"), (-86_400, "ended"),
        ]
        for (before, want) in cases {
            XCTAssertEqual(TalkTime.countdown(t, now: start.addingTimeInterval(-before)), want, "\(before) s before")
        }
        // A talk with no end is over at its start.
        XCTAssertEqual(TalkTime.countdown(talk(start, minutes: nil), now: start), "ended")
        // No countdown is wider than the space kept for it.
        let widest = TalkTime.widest.count
        for (before, _) in cases {
            XCTAssertLessThanOrEqual(TalkTime.countdown(t, now: start.addingTimeInterval(-before)).count, widest)
        }
    }

    func testTheDayIsAWordOnThePhonesClockAndZone() throws {
        let now = try at("2026-12-05T14:00:00-08:00")      // a Saturday afternoon in Pacific time
        let cases: [(String, String)] = [
            ("2026-12-05T17:00:00-08:00", "Today"), ("2026-12-06T09:00:00-08:00", "Tomorrow"),
            ("2026-12-04T09:00:00-08:00", "Yesterday"), ("2026-12-07T09:00:00-08:00", "Mon"),
            ("2026-12-11T09:00:00-08:00", "Fri"), ("2026-12-12T09:00:00-08:00", "Sat Dec 12"),
            ("2026-11-28T09:00:00-08:00", "Sat Nov 28"), ("2026-11-29T09:00:00-08:00", "Sun"),
        ]
        for (when, want) in cases {
            XCTAssertEqual(TalkTime.day(try at(when), now: now, zone: pacific), want, when)
        }
        // The same instants in Tokyo: 2 PM Saturday Pacific is 7 AM Sunday there, and 5 PM Pacific is 10 AM.
        let five = try at("2026-12-05T17:00:00-08:00")
        XCTAssertEqual(TalkTime.day(five, now: now, zone: tokyo), "Today")
        XCTAssertEqual(TalkTime.clock(five, zone: tokyo), "10:00 AM")
        XCTAssertEqual(TalkTime.clock(five, zone: pacific), "5:00 PM")
        XCTAssertEqual(TalkTime.day(five, now: now, zone: pacific, inSentence: true), "today")
    }

    func testTheSpeakingLineCarriesItsCountdown() throws {
        let start = try at("2026-12-05T17:00:00-08:00")
        var person = Person(slug: "selma", name: "Selma Haddix", oneLine: "", lookFor: "", openers: [], photo: nil)
        person.talks = [talk(start)]
        let line = try XCTUnwrap(TalkLine.of(person, at: start.addingTimeInterval(-3 * 3600), zone: pacific))
        // (w13) The feed card draws it in two lines: when, then where and what.
        XCTAssertEqual(line, TalkLine(text: "Speaks today 5:00 PM, Stage 2 · Slow drift", state: .upcoming,
                                      countdown: "in 3 h", when: "Speaks today 5:00 PM",
                                      place: "Stage 2 · Slow drift"))
        let tokyoLine = try XCTUnwrap(TalkLine.of(person, at: start.addingTimeInterval(-3 * 3600), zone: tokyo))
        XCTAssertEqual(tokyoLine.text, "Speaks today 10:00 AM, Stage 2 · Slow drift")
        let running = try XCTUnwrap(TalkLine.of(person, at: start.addingTimeInterval(60), zone: pacific))
        XCTAssertEqual([running.text, running.countdown], ["Speaking now, Stage 2 · Slow drift", "now"])
        let over = try XCTUnwrap(TalkLine.of(person, at: start.addingTimeInterval(86_400), zone: pacific))
        XCTAssertEqual([over.text, over.countdown, over.state.rawValue],
                       ["Spoke yesterday 5:00 PM, Stage 2 · Slow drift", "ended", "past"])
        person.talks = []
        person.speaking = "Sun Dec 6, 2:00–2:30 PM, Stage 3"
        XCTAssertEqual(TalkLine.of(person, at: start, zone: pacific),
                       TalkLine(text: "Sun Dec 6, 2:00–2:30 PM, Stage 3", state: .listed,
                                when: "Sun Dec 6, 2:00–2:30 PM, Stage 3"))
    }

    func testTheCardWakesAtEachChangeAndOnlyThen() throws {
        let start = try at("2026-12-05T17:00:00-08:00")
        let t = talk(start)
        let now = start.addingTimeInterval(-(85 * 60 + 5))
        XCTAssertEqual(TalkTime.nextChange([t], after: now, zone: pacific), now.addingTimeInterval(5))
        let whole = start.addingTimeInterval(-3 * 3600)
        XCTAssertEqual(TalkTime.nextChange([t], after: whole, zone: pacific), whole.addingTimeInterval(60))
        XCTAssertEqual(TalkTime.nextChange([t], after: start.addingTimeInterval(-10), zone: pacific), start)
        XCTAssertEqual(TalkTime.nextChange([t], after: start.addingTimeInterval(60), zone: pacific),
                       start.addingTimeInterval(30 * 60))
        // Past every talk, only midnight changes anything (Today becomes Yesterday).
        let late = start.addingTimeInterval(3600)
        XCTAssertEqual(TalkTime.nextChange([t], after: late, zone: pacific), try at("2026-12-06T00:00:00-08:00"))
        XCTAssertNil(TalkTime.nextChange([], after: late, zone: pacific))
        // Every countdown between two wakes is the same: it changes only at a wake (a wake need not change it).
        var probe = start.addingTimeInterval(-(2 * 3600 + 17))
        while probe < start {
            let next = try XCTUnwrap(TalkTime.nextChange([t], after: probe, zone: pacific))
            XCTAssertEqual(TalkTime.countdown(t, now: probe), TalkTime.countdown(t, now: next.addingTimeInterval(-0.01)))
            probe = next
        }
    }

    func testTheTalkClockStartsAtTheGivenInstantAndMovesOn() throws {
        let instant = try at("2026-12-05T14:00:00-08:00")
        var config = LaunchConfig.current(["FAMILIAR_CLOCK": "2026-12-05T14:00:00-08:00"])
        XCTAssertEqual(config.clock, instant)
        XCTAssertEqual(LaunchConfig.current(["FAMILIAR_CLOCK": "1796508000"]).clock,
                       Date(timeIntervalSince1970: 1_796_508_000))
        config.still = true
        config.silentSpeech = true
        config.words = .off
        _ = AppModel(config: config)
        XCTAssertEqual(TalkClock.now().timeIntervalSince(instant), 0, accuracy: 1)
        _ = AppModel(config: LaunchConfig())
        XCTAssertEqual(TalkClock.now().timeIntervalSinceNow, 0, accuracy: 1)
    }

    // MARK: link keys

    func testKeysFromTheServersLinksProfileAndTalkFirst() throws {
        var person = Person(slug: "selma", name: "Selma Haddix", oneLine: "", lookFor: "", openers: [], photo: nil)
        func link(_ kind: PersonLink.Kind, _ url: String, _ label: String) throws -> PersonLink {
            PersonLink(kind: kind, url: try XCTUnwrap(URL(string: url)), label: label)
        }
        person.links = [try link(.x, "https://x.com/zz_test_selma", "X @zz_test_selma"),
                        try link(.site, "https://example.edu/lab/people/", "The lab, people"),
                        try link(.profile, "https://tickets.example.org/people/p-4417", "Conference profile"),
                        try link(.schedule, "https://tickets.example.org/schedule/s-9301", "Saturday, Stage 2"),
                        try link(.substack, "https://zz-test-selma.substack.com", "Substack"),
                        try link(.github, "https://github.com/zz-test-selma", "GitHub")]
        person.handles = "@SomeoneElse (X)"           // the server's links win: handles are not read
        person.siteProfile = SiteProfile(line: "", about: "", links: ["https://example.org/elsewhere"],
                                         url: "https://tickets.example.org/people/p-4417")
        XCTAssertEqual(PersonLinks.of(person).map(\.kind), [.profile, .schedule, .x, .site, .substack, .github])
        // A list with no profile or talk entry gets them from the card's other fields; each page once.
        person.links = [try link(.x, "https://twitter.com/zz_test_selma/", "X")]
        person.talks = [talk(Date(), url: "https://tickets.example.org/schedule/s-9301")]
        XCTAssertEqual(PersonLinks.of(person).map { "\($0.kind.rawValue) \($0.url.absoluteString)" },
                       ["profile https://tickets.example.org/people/p-4417", "schedule https://tickets.example.org/schedule/s-9301",
                        "x https://twitter.com/zz_test_selma/"])
        // A second talk's page the list does not hold is added; a talk's key reads as its title, not the file's
        // label (written in Pacific time).
        person.links = [try link(.schedule, "https://tickets.example.org/schedule/s-9301", "Saturday, Stage 2")]
        person.talks = [talk(Date(), title: "Slow drift", url: "https://tickets.example.org/schedule/s-9301"),
                        talk(Date(), title: "Second", url: "https://tickets.example.org/schedule/s-9302")]
        XCTAssertEqual(PersonLinks.of(person).map { "\($0.kind.rawValue) \($0.shown)" },
                       ["profile Conference profile", "schedule Slow drift", "schedule Second"])
    }

    /// (w13) One row on a 370-pt page (W12 Settings, "A person's link keys: one row"): one width per page by the
    /// number of links, the links moving sideways from seven; every name, and his key's MY QR, fits its narrowest key
    /// on one line at the 0.7 it may shrink to, so none is cut to `…`. The key at the foot holds *(w22)* MY CARD on
    /// one line in its 112 pt.
    func testTheKeysAreOneRowAndEveryNameFits() throws {
        let row: CGFloat = 370
        let cases: [(Int, CGFloat, Bool)] = [(0, 67.6, false), (4, 67.6, false), (5, 55, false), (6, 46, false),
                                             (7, 50, true), (10, 50, true)]
        for (links, width, sideways) in cases {
            let got = CardBody.keyWidth(row, links: links)
            XCTAssertEqual(got.width, width, accuracy: 0.01, "\(links) links")
            XCTAssertEqual(got.sideways, sideways, "\(links) links")
        }
        // A narrower phone (375 pt) never draws a key under 46: six links move sideways there.
        XCTAssertTrue(CardBody.keyWidth(343, links: 6).sideways)

        let small: [NSAttributedString.Key: Any] = [.font: UIFont.monospacedSystemFont(ofSize: 9, weight: .semibold),
                                                    .kern: 0.4]
        let names = PersonLink.Kind.allCases.map { $0.title.uppercased() } + ["TALK 10", "MY QR"]
        for name in names {
            let width = (name as NSString).size(withAttributes: small).width
            XCTAssertLessThanOrEqual(width * 0.7, 46, "\(name) is \(width) pt at full size")
        }
        let large: [NSAttributedString.Key: Any] = [.font: UIFont.monospacedSystemFont(ofSize: 12, weight: .bold),
                                                    .kern: 12 * 0.06]
        let words = (LiveView.contactWords.uppercased() as NSString).size(withAttributes: large).width
        let symbol = try XCTUnwrap(UIImage(systemName: "qrcode",
                                           withConfiguration: UIImage.SymbolConfiguration(pointSize: 15,
                                                                                          weight: .semibold)))
        // FlatButtonStyle's 10 at each side, the symbol and 7 after it.
        XCTAssertLessThanOrEqual(10 + symbol.size.width + 7 + words + 10, LiveView.contactWidth,
                                 "MY CARD is \(words) pt")
    }

    func testKeysFromHandlesWhenTheServerSendsNone() {
        func keys(_ handles: String) -> [String] {
            PersonLinks.handles(handles).map { "\($0.kind.rawValue) \($0.url.absoluteString)" }
        }
        XCTAssertEqual(keys("@zz_test_handle_1 (X)"), ["x https://x.com/zz_test_handle_1"])
        XCTAssertEqual(keys("X @zz_test_handle_2; LessWrong zz-test-handle-2; Hugging Face ZzTestHandle2; LinkedIn zz-test-2"),
                       ["x https://x.com/zz_test_handle_2", "lesswrong https://www.lesswrong.com/users/zz-test-handle-2",
                        "huggingface https://huggingface.co/ZzTestHandle2", "linkedin https://www.linkedin.com/in/zz-test-2"])
        XCTAssertEqual(keys("Substack @zz_test_handle_3; LessWrong \"Zed\"; X not found"),
                       ["substack https://substack.com/@zz_test_handle_3"])
        XCTAssertEqual(keys("@zz_test_handle_4 (X, protected account), zz-test-handle-4.example, GitHub zz_test_handle_4, LessWrong zz_test_handle_4, zz-test-handle-4.substack.com"),
                       ["x https://x.com/zz_test_handle_4", "site https://zz-test-handle-4.example", "github https://github.com/zz_test_handle_4",
                        "lesswrong https://www.lesswrong.com/users/zz_test_handle_4", "substack https://zz-test-handle-4.substack.com"])
        XCTAssertEqual(keys("@zz_test_handle_5 (X, display name \"zed five\"), zz_test_handle_5 (GitHub), zz-test-handle-5.substack.com, zz-test-handle-5.example"),
                       ["x https://x.com/zz_test_handle_5", "github https://github.com/zz_test_handle_5",
                        "substack https://zz-test-handle-5.substack.com", "site https://zz-test-handle-5.example"])
        XCTAssertEqual(keys("@zz_test_handle_6 (X); GitHub zz_test_handle_6; company X @zz_test_company"),
                       ["x https://x.com/zz_test_handle_6", "github https://github.com/zz_test_handle_6"])
        XCTAssertEqual(keys("@zz_test_handle_7 (X), zz-test-handle-7.github.io, github.com/zz_test_handle_7"),
                       ["x https://x.com/zz_test_handle_7", "site https://zz-test-handle-7.github.io",
                        "github https://github.com/zz_test_handle_7"])
        XCTAssertEqual(keys("X handle not found, LinkedIn zz-test-handle-8"),
                       ["linkedin https://www.linkedin.com/in/zz-test-handle-8"])
        XCTAssertEqual(keys("@zz_test_handle_9 (X), Zedco on X @zz_test_zedco (formerly @zz_test_zedco_old)"), ["x https://x.com/zz_test_handle_9"])
        XCTAssertEqual(keys(""), [])
    }

    // MARK: links and named works in the text

    func testTextLinksNamedWorksAndKnownNames() throws {
        let lately = "Haddix posted the preprint \"[Slow drift of tidal "
            + "clocks in salt marshes](https://www.biorxiv.org/content/1)\", calling it \"[a small result, but ours]"
            + "(https://x.com/a/status/1)\". She walked back the \"marshes keep time\" reading. "
            + "He wrote \"Notes for a patient machine\" and \"Keeping the Lamp\", and Slow drift of tidal "
            + "clocks in salt marshes was covered by [Nature](https://www.nature.com/articles/d1). "
            + "See https://example.org/a_(b). Or www.example.com/x, today."
        let known = RichText.known([lately])
        XCTAssertEqual(known.map(\.name), ["Slow drift of tidal clocks in salt marshes"],
                       "a one-word link (Nature) and a lower-case one never link elsewhere")
        let runs = RichText.runs(lately, known: known)
        let links = runs.compactMap { run -> String? in
            if case .link(let text, let url) = run { return "\(text) -> \(url.absoluteString)" }
            return nil
        }
        XCTAssertEqual(links, [
            "Slow drift of tidal clocks in salt marshes -> https://www.biorxiv.org/content/1",
            "a small result, but ours -> https://x.com/a/status/1",
            "Slow drift of tidal clocks in salt marshes -> https://www.biorxiv.org/content/1",
            "Nature -> https://www.nature.com/articles/d1",
            "https://example.org/a_(b) -> https://example.org/a_(b)",
            "www.example.com/x -> https://www.example.com/x",
        ])
        let works = runs.compactMap { run -> String? in
            if case .work(let name) = run { return name }
            return nil
        }
        XCTAssertEqual(works, ["Notes for a patient machine", "Keeping the Lamp"])
        let shown = runs.map { run -> String in
            switch run {
            case .text(let t), .link(let t, _), .work(let t): t
            }
        }.joined()
        XCTAssertEqual(shown, RichText.plain(lately))
        XCTAssertFalse(shown.contains("]("), "never brackets")
        XCTAssertTrue(shown.hasSuffix("See https://example.org/a_(b). Or www.example.com/x, today."))
        // A named work's tap carries its name back; nothing else reads as one.
        XCTAssertEqual(RichText.work(from: RichText.workURL("Notes for a patient machine")), "Notes for a patient machine")
        XCTAssertNil(RichText.work(from: try XCTUnwrap(URL(string: "https://example.org"))))
        // A link to anything but a web page is shown as its name, never opened.
        XCTAssertEqual(RichText.runs("A [note](javascript:alert(1)) here."), [.text("A note here.")])
        XCTAssertEqual(RichText.plain("[Saltmarsh Labs](https://example.org/saltmarsh) builds gauges."), "Saltmarsh Labs builds gauges.")
        // Quotes that are words someone said are never works: a whole opener in quotes, a question, a second
        // sentence, the first person, speech's contractions. A comma inside the closing quote is not the title's.
        let said = "\"You studied newts before anyone else did. What did the sensors let you ask?\""
        XCTAssertEqual(RichText.runs(said), [.text(said)])
        let whole = "\u{201C}The newt work changed the field.\u{201D}"
        XCTAssertEqual(RichText.runs(whole), [.text(whole)], "a quote that is the whole text is an opener, not a title")
        for quote in ["I think it's better if tools stay simple", "That's where the trouble starts", "GOT IT!",
                      "What if a map could read the tide?", "Rain falls. Tides turn."] {
            XCTAssertEqual(RichText.runs("She wrote \"\(quote)\" once."), [.text("She wrote \"\(quote)\" once.")], quote)
        }
        XCTAssertEqual(RichText.runs("He wrote \u{201C}Shared harbours: an economic argument,\u{201D} in May."), [
            .text("He wrote \u{201C}"), .work("Shared harbours: an economic argument"),
            .text(",\u{201D} in May.")])
        // Citation marks never show; brackets inside a link's text go; a bare address ends before `**` or a backtick.
        XCTAssertEqual(RichText.plain("which he calls \"our first buoy\" [r5, r6, r1c]. Then [3] (Source 2) more."),
                       "which he calls \"our first buoy\". Then more.")
        XCTAssertEqual(RichText.runs("See [[PDF] A paper](https://ex.com/a)."),
                       [.text("See "), .link("PDF A paper", try XCTUnwrap(URL(string: "https://ex.com/a"))), .text(".")])
        XCTAssertEqual(RichText.runs("**https://x.com/a** and `https://ex.com/b`"), [
            .text("**"), .link("https://x.com/a", try XCTUnwrap(URL(string: "https://x.com/a"))), .text("** and `"),
            .link("https://ex.com/b", try XCTUnwrap(URL(string: "https://ex.com/b"))), .text("`")])
        // A two-word name links again only in its own case: a talk called "First drafts" leaves the phrase alone.
        let drafts = RichText.known([], talks: [talk(Date(), title: "First drafts", url: "https://example.org/s/9")])
        XCTAssertEqual(RichText.runs("Writes first drafts.", known: drafts), [.text("Writes first drafts.")])
        XCTAssertEqual(RichText.runs("Her talk First drafts.", known: drafts).count, 3)
    }

    func testTheAskAndSearchSayWhatTheyAreAbout() throws {
        XCTAssertEqual(CardBody.question("Notes for a patient machine", person: "Tobin Fairweather"),
                       "Tell me about Notes for a patient machine, from Tobin Fairweather's card")
        let search = try XCTUnwrap(CardBody.search("Notes for a patient machine", person: "Tobin Fairweather"))
        XCTAssertEqual(search.absoluteString, "https://www.google.com/search?q=Notes%20for%20a%20patient%20machine%20Tobin%20Fairweather")
    }

    // MARK: pictures

    private let size = CGSize(width: 402, height: 778)
    private let out = URL(fileURLWithPath: "/tmp/familiar-shots")

    private func shoot(_ name: String, _ view: some View, height: CGFloat? = nil) throws {
        let size = CGSize(width: self.size.width, height: height ?? self.size.height)
        let controller = UIHostingController(rootView: AnyView(view.preferredColorScheme(.dark)))
        controller.safeAreaRegions = []
        let window = UIWindow(frame: CGRect(origin: .zero, size: size))
        window.overrideUserInterfaceStyle = .dark
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        RunLoop.current.run(until: Date().addingTimeInterval(0.6))
        controller.view.layoutIfNeeded()
        let format = UIGraphicsImageRendererFormat()
        format.scale = 3
        let image = UIGraphicsImageRenderer(bounds: window.bounds, format: format).image { context in
            UIColor(Theme.surface).setFill()
            context.fill(window.bounds)
            controller.view.layer.render(in: context.cgContext)
        }
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        try XCTUnwrap(image.pngData()).write(to: out.appendingPathComponent("\(name).png"))
        window.isHidden = true
    }

    /// The full card of an invented speaker (every field filled, with links and a named work), three hours before
    /// their talk, and the stage card beside it.
    func testShots() throws {
        let start = Date().addingTimeInterval(3 * 3600 + 120)
        var config = LaunchConfig()
        config.still = true
        config.silentSpeech = true
        config.words = .off
        config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
        let m = AppModel(config: config)
        m.screen = .live
        m.link = .live
        m.capturing = true
        m.startedAt = Date().addingTimeInterval(-600)
        var person = Person(slug: "imre", name: "Imre Castellanos",
                            oneLine: "Acoustics engineer at [a small bridge-monitoring shop](https://example.org/shop) "
                                + "who listens to old footbridges for the creaks that come before a crack.",
                            lookFor: "", openers: [
                                "Which footbridge has the loudest creak you have recorded, and did it turn out to "
                                    + "matter?",
                                "If the [listening kit](https://example.org/kit) costs less than a coat of paint, "
                                    + "why do towns still wait for an inspector?",
                            ], photo: nil)
        person.listedAs = "Acoustics engineer"
        person.track = "Infrastructure"
        person.lately = "Imre published \"[Listening to Footbridges](https://example.org/paper)\", a field guide "
            + "for town engineers, and wrote \"A Ledger of Creaks\" for "
            + "[an engineering newsletter](https://example.org/newsletter). He is building a cheaper kit next."
        person.talks = [Talk(startsAt: start, endsAt: start.addingTimeInterval(1800), stage: "Stage 2",
                             title: "Listening to Footbridges",
                             description: "Contact microphones on a dozen footbridges, and what a year of their "
                                + "sounds says about which ones need work.", url: "https://example.org/talks/t-301")]
        person.siteProfile = SiteProfile(line: "Acoustics engineer, an independent studio", about: "", links: [],
                                         url: "https://example.org/attendees/a-417")
        person.links = [
            PersonLink(kind: .x, url: URL(string: "https://x.com/zz_test_imre")!, label: "X @zz_test_imre"),
            PersonLink(kind: .site, url: URL(string: "https://example.org/shop")!, label: "The shop"),
            PersonLink(kind: .profile, url: URL(string: "https://example.org/attendees/a-417")!,
                       label: "Conference profile"),
            PersonLink(kind: .schedule, url: URL(string: "https://example.org/talks/t-301")!, label: "Talk page"),
            PersonLink(kind: .github, url: URL(string: "https://github.com/zz-test-imre")!, label: "GitHub"),
            PersonLink(kind: .scholar, url: URL(string: "https://scholar.google.com/citations?user=x")!,
                       label: "Scholar"),
        ]
        person.xBio = "Footbridges, microphones, patience. https://example.org/imre"
        let card = Card(id: "c-imre", kind: "person", text: "", emittedAt: Date(), person: person, photoURL: nil,
                        heardAs: "Emre Castellanos", heard: "mentioned")
        m.lines = [TranscriptLine(id: "t1", text: "I hope to hear Imre Castellanos on Saturday.", audioStart: 0,
                                  audioEnd: 3, emittedAt: Date().addingTimeInterval(-1))]
        m.cards = [card]
        m.surfaced = card.id
        m.dossiers[person.slug] = .shown(section: "Who", paragraphs: [
            "Imre is an acoustics engineer at [a small bridge-monitoring shop](https://example.org/shop). He "
                + "played the cello for years before he took up engineering, and still tunes his microphones by ear.",
        ])
        func screen() -> some View {
            ZStack {
                Theme.surface.ignoresSafeArea()
                LiveView(model: m)
            }
            .foregroundStyle(Theme.text)
            .monospacedDigit()
            .environment(\.still, true)
        }
        try shoot("w12-1-stage", screen())
        m.page = card.id
        try shoot("w12-2-full-top", screen())
        try shoot("w12-3-full-whole", screen(), height: 2_400)
        // (w13) Seven links: they move sideways left of his key, the sixth cut at the edge.
        person.links.append(PersonLink(kind: .youtube, url: URL(string: "https://youtube.com/@zz_test_imre")!,
                                       label: "YouTube"))
        let seven = Card(id: "c-imre-7", kind: "person", text: "", emittedAt: Date(), person: person, photoURL: nil,
                         heardAs: "Emre Castellanos", heard: "mentioned")
        m.cards = [card, seven]
        m.page = seven.id
        try shoot("w12-4-full-seven-links", screen())
        let names = try FileManager.default.contentsOfDirectory(atPath: out.path).filter { $0.hasPrefix("w12-") }
        XCTAssertGreaterThanOrEqual(names.count, 3, "drew \(names.sorted())")
    }
}
