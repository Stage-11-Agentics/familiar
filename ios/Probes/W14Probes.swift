import CoreImage
import SwiftUI
import UIKit
import XCTest

/// His contact card as a code (w14, seat W14 Leave; *(w13 My Card)* since Thu Dec 3: a QR code and Signal, X and Email
/// under it, at once, with nothing written or approved), on the app's own code: the vCard's exact text, its escaping,
/// the QR code read back as it was written, the rows, the server's card read as the phone keeps it, and MY CARD opened
/// with no network: the code and the rows there at once, drawn. Every contact here is made up.
@MainActor
final class W14Probes: XCTestCase {
    private let ada = LeaveContact(name: "Ada Quill", first: "Ada", last: "Quill", org: "Tide Lab", title: "Researcher",
                                   phones: ["+1 555 0100"], emails: ["ada@example.com"],
                                   urls: ["https://x.com/AdaQuill", "https://example.org/ada/notes"],
                                   signal: "ada.42", signalLink: "https://signal.me/#eu/Zm9vYmFyYmF6")

    // MARK: the vCard

    func testTheVCardOfAFullContact() {
        XCTAssertEqual(LeaveModel.vcard(contact: ada),
                       "BEGIN:VCARD\r\nVERSION:3.0\r\nN:Quill;Ada;;;\r\nFN:Ada Quill\r\nORG:Tide Lab\r\n"
                       + "TITLE:Researcher\r\nTEL;TYPE=CELL:+1 555 0100\r\nEMAIL;TYPE=INTERNET:ada@example.com\r\n"
                       + "URL:https://x.com/AdaQuill\r\nURL:https://example.org/ada/notes\r\n"
                       + "URL:https://signal.me/#eu/Zm9vYmFyYmF6\r\nNOTE:Signal: ada.42\r\nEND:VCARD\r\n")
        // No Signal: no Signal URL and no NOTE; a link alone: the URL and no NOTE.
        var none = ada
        none.signal = ""
        none.signalLink = ""
        XCTAssertFalse(LeaveModel.vcard(contact: none).contains("NOTE"))
        XCTAssertFalse(LeaveModel.vcard(contact: none).contains("signal.me"))
        var link = none
        link.signalLink = "https://signal.me/#eu/abc"
        XCTAssertTrue(LeaveModel.vcard(contact: link).contains("\r\nURL:https://signal.me/#eu/abc\r\nEND:VCARD\r\n"))
    }

    func testTheVCardOfANameAlone() throws {
        // The server's card with a name and nothing else: first and last from the name, no other line.
        let alone = try XCTUnwrap(LeaveContact(json: ["name": " Ada Quill ", "org": "", "phones": [String](), "urls": [""]]))
        XCTAssertEqual(LeaveModel.vcard(contact: alone),
                       "BEGIN:VCARD\r\nVERSION:3.0\r\nN:Quill;Ada;;;\r\nFN:Ada Quill\r\nEND:VCARD\r\n")
        XCTAssertEqual(LeaveModel.rows(alone), [], "no way set: no rows")
        // One word is a first name alone: an empty last name, no stray space; several addresses, no phone.
        let one = try XCTUnwrap(LeaveContact(json: ["name": "Ada", "urls": ["https://example.com/a", "https://example.com/b"]]))
        XCTAssertEqual([one.first, one.last], ["Ada", ""])
        XCTAssertEqual(LeaveModel.vcard(contact: one),
                       "BEGIN:VCARD\r\nVERSION:3.0\r\nN:;Ada;;;\r\nFN:Ada\r\nURL:https://example.com/a\r\n"
                       + "URL:https://example.com/b\r\nEND:VCARD\r\n")
        // The server's own first and last stand.
        let given = try XCTUnwrap(LeaveContact(json: ["name": "Ada Maria Quill", "first": "Ada", "last": "Quill"]))
        XCTAssertTrue(LeaveModel.vcard(contact: given).contains("\r\nN:Quill;Ada;;;\r\nFN:Ada Maria Quill\r\n"))
        let split = try XCTUnwrap(LeaveContact(json: ["name": "Ada Maria Quill"]))
        XCTAssertEqual([split.first, split.last], ["Ada Maria", "Quill"])
        XCTAssertNil(LeaveContact(json: ["name": "  ", "phones": ["+1 555 0100"]]), "no card without a name")
    }

    func testEscaping() {
        XCTAssertEqual(LeaveModel.escape(#"a, b; c\d"#), #"a\, b\; c\\d"#)
        XCTAssertEqual(LeaveModel.escape("one\ntwo\r\nthree\rfour"), #"one\ntwo\nthree\nfour"#)
        var odd = ada
        odd.name = "Quill, Ada; PhD"
        odd.last = "Quill; Jr"
        odd.signal = "ada;42,x"
        let card = LeaveModel.vcard(contact: odd)
        XCTAssertTrue(card.contains("\r\nN:Quill\\; Jr;Ada;;;\r\nFN:Quill\\, Ada\\; PhD\r\n"), card)
        XCTAssertTrue(card.contains("\r\nNOTE:Signal: ada\\;42\\,x\r\n"), card)
        // Every line of the card ends in CRLF, and no value breaks a line.
        let lines = card.components(separatedBy: "\r\n")
        XCTAssertEqual(lines.last, "")
        XCTAssertFalse(lines.contains { $0.contains("\n") || $0.contains("\r") })
    }

    // MARK: the rows

    func testTheRowsUnderTheCode() {
        XCTAssertEqual(LeaveModel.rows(ada), [
            ContactRow(kind: .signal, handle: "ada.42", code: "https://signal.me/#eu/Zm9vYmFyYmF6"),
            ContactRow(kind: .x, handle: "@AdaQuill", code: "https://x.com/AdaQuill"),
            ContactRow(kind: .email, handle: "ada@example.com", code: "mailto:ada@example.com"),
        ])
        // Signal unset: no Signal row; X and Email keep their order.
        var noSignal = ada
        noSignal.signal = ""
        noSignal.signalLink = ""
        XCTAssertEqual(LeaveModel.rows(noSignal).map(\.kind), [.x, .email])
        // A username alone: the row shows it and offers no code; a link alone: the link shown short.
        var username = noSignal
        username.signal = "ada.42"
        XCTAssertEqual(LeaveModel.rows(username).first, ContactRow(kind: .signal, handle: "ada.42", code: nil))
        var link = noSignal
        link.signalLink = "https://signal.me/#eu/Zm9vYmFyYmF6cXV4cXV1eGNvcmdl"
        XCTAssertEqual(LeaveModel.rows(link).first?.handle, "signal.me/#eu/Zm9vYmFyYmF6c…")
        // X from the first address on x.com or twitter.com, in any of its spellings.
        for (address, handle) in [("https://x.com/___Wren___", "___Wren___"), ("https://twitter.com/ada_q/", "ada_q"),
                                  ("http://www.x.com/AdaQ?s=21", "AdaQ"), ("mobile.twitter.com/ada", "ada"),
                                  ("HTTPS://X.COM/Ada", "Ada")] {
            XCTAssertEqual(LeaveModel.xHandle(address), handle, address)
        }
        for address in ["https://x.com/", "https://example.com/AdaQuill", "https://notx.com/ada", "https://x.com/a.b"] {
            XCTAssertNil(LeaveModel.xHandle(address), address)
        }
        var twoX = noSignal
        twoX.urls = ["https://stage11.example", "https://x.com/first", "https://x.com/second"]
        twoX.emails = []
        XCTAssertEqual(LeaveModel.rows(twoX), [ContactRow(kind: .x, handle: "@first", code: "https://x.com/first")])
    }

    // MARK: the code

    /// What a camera reads from the code: Core Image's QR detector on the image as drawn.
    private func read(_ image: UIImage) -> String? {
        guard let cg = image.cgImage else { return nil }
        let detector = CIDetector(ofType: CIDetectorTypeQRCode, context: nil,
                                  options: [CIDetectorAccuracy: CIDetectorAccuracyHigh])
        return (detector?.features(in: CIImage(cgImage: cg)) ?? []).compactMap { ($0 as? CIQRCodeFeature)?.messageString }
            .first
    }

    /// The image on a white margin, as it shows on screen.
    private func onWhite(_ image: UIImage, margin: CGFloat = 40) -> UIImage {
        let size = CGSize(width: image.size.width + 2 * margin, height: image.size.height + 2 * margin)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        return UIGraphicsImageRenderer(size: size, format: format).image { context in
            UIColor.white.setFill()
            context.fill(CGRect(origin: .zero, size: size))
            image.draw(at: CGPoint(x: margin, y: margin))
        }
    }

    func testTheCodeReadsBackAsWritten() throws {
        var accented = ada
        accented.name = "Adélie Quill — Tide Lab"
        accented.first = "Adélie"
        let payloads = [LeaveModel.vcard(contact: accented), LeaveModel.vcard(contact: ada)]
            + LeaveModel.rows(ada).compactMap(\.code)
        for payload in payloads {
            let image = try XCTUnwrap(ShareCode.qr(payload), "no code for \(payload.prefix(40))")
            XCTAssertEqual(read(onWhite(image)), payload)
        }
    }

    func testTheCodeIsCrisp() throws {
        let image = try XCTUnwrap(ShareCode.qr("https://example.org/schedule/7", scale: 12))
        let cg = try XCTUnwrap(image.cgImage)
        XCTAssertEqual(cg.width, cg.height)
        XCTAssertEqual(cg.width % 12, 0, "a whole number of pixels per module")
        // Drawn without smoothing: every pixel black or white, none between.
        let width = cg.width, height = cg.height
        var gray = [UInt8](repeating: 0, count: width * height)
        let drawn = gray.withUnsafeMutableBytes { buffer -> Bool in
            guard let context = CGContext(data: buffer.baseAddress, width: width, height: height, bitsPerComponent: 8,
                                          bytesPerRow: width, space: CGColorSpaceCreateDeviceGray(),
                                          bitmapInfo: CGImageAlphaInfo.none.rawValue) else { return false }
            context.interpolationQuality = .none
            context.draw(cg, in: CGRect(x: 0, y: 0, width: width, height: height))
            return true
        }
        XCTAssertTrue(drawn)
        let between = gray.filter { $0 > 8 && $0 < 247 }.count
        XCTAssertEqual(between, 0, "\(between) pixels neither black nor white")
        XCTAssertTrue(gray.contains(0) && gray.contains(255))
    }

    /// *(w13 My Card)* The code in the sheet's band (W12 Settings, Dec 3, 10:34 AM: module size is scanning distance):
    /// its modules the largest whole number of pixels that keeps it 22 pt from each edge and four modules of white
    /// inside the band; drawn bare (no margin: the band is its white), crisp, a true QR size.
    func testTheCodeInTheBandIsAsLargeAsItCanBe() throws {
        XCTAssertEqual(LeaveSheet.modulePixels(65, band: 402, scale: 3), 16, "a contact card: 347 pt")
        XCTAssertEqual(LeaveSheet.modulePixels(25, band: 402, scale: 3), 36, "an X address: 300 pt")
        for modules in [21, 25, 33, 45, 65, 89] {
            for (band, scale) in [(CGFloat(402), CGFloat(3)), (375, 2), (320, 2)] {
                let fits = { (pixels: Int) -> Bool in
                    CGFloat(modules * pixels) <= (band - 2 * LeaveSheet.codeInset) * scale
                        && CGFloat((modules + 8) * pixels) <= band * scale
                }
                let pixels = LeaveSheet.modulePixels(modules, band: band, scale: scale)
                XCTAssertTrue(fits(pixels), "\(modules) modules at \(pixels) px overflow \(band) pt at \(scale)x")
                XCTAssertFalse(fits(pixels + 1), "\(modules) modules in \(band) pt at \(scale)x could be larger")
            }
        }
        let code = try XCTUnwrap(ShareCode.bare(LeaveModel.vcard(contact: ada)) { _ in 16 })
        XCTAssertEqual(code.width, code.height)
        XCTAssertEqual(code.width % 16, 0, "a whole number of pixels per module")
        XCTAssertEqual(code.width / 16 % 4, 1, "a QR code is 17 + 4v modules a side: a margin was left on")
        let width = code.width
        var gray = [UInt8](repeating: 0, count: width * width)
        gray.withUnsafeMutableBytes { buffer in
            let context = CGContext(data: buffer.baseAddress, width: width, height: width, bitsPerComponent: 8,
                                    bytesPerRow: width, space: CGColorSpaceCreateDeviceGray(),
                                    bitmapInfo: CGImageAlphaInfo.none.rawValue)
            context?.interpolationQuality = .none
            context?.draw(code, in: CGRect(x: 0, y: 0, width: width, height: width))
        }
        XCTAssertEqual(gray.filter { $0 > 8 && $0 < 247 }.count, 0, "pixels neither black nor white")
        for corner in [0, width * (width - 1)] {   // the left column's ends: a finder pattern either way up
            XCTAssertLessThan(gray[corner], 8, "a finder pattern's corner is not at the image's edge: white margin")
        }
    }

    // MARK: the card the phone keeps

    func testTheServersCardAsThePhoneKeepsIt() throws {
        let body = #"{"contact": {"name": "Ada Quill", "first": "Ada", "last": "Quill", "org": " Tide Lab ", "title": "","#
            + #" "phones": ["+1 555 0100", " "], "emails": ["ada@example.com"], "urls": [], "signal": " ada.42 ","#
            + #" "signal_link": ""}, "event": " CheckCon "}"#
        let card = try XCTUnwrap(LeaveCard.parse(Data(body.utf8)))
        XCTAssertEqual(card, LeaveCard(contact: LeaveContact(name: "Ada Quill", first: "Ada", last: "Quill",
                                                             org: "Tide Lab", phones: ["+1 555 0100"],
                                                             emails: ["ada@example.com"], signal: "ada.42")))
        XCTAssertNil(LeaveCard.parse(Data(#"{"reason": "no_contact"}"#.utf8)))
        // Kept on the phone and read back at the next launch.
        let defaults = try XCTUnwrap(UserDefaults(suiteName: "w14-probes-\(UUID().uuidString)"))
        defaults.set(try JSONEncoder().encode(card), forKey: LeaveModel.cacheKey)
        XCTAssertEqual(LeaveModel(defaults: defaults).card, card)
        // A card kept by 0.8 (no Signal fields, an `event`) still reads: the phone already holds his card.
        let old = #"{"contact": {"name": "Ada Quill", "first": "Ada", "last": "Quill", "org": "", "title": "","#
            + #" "phones": [], "emails": ["ada@example.com"], "urls": ["https://x.com/AdaQuill"]}, "event": "Summit"}"#
        defaults.set(Data(old.utf8), forKey: LeaveModel.cacheKey)
        let kept = try XCTUnwrap(LeaveModel(defaults: defaults).card)
        XCTAssertEqual(kept.contact.emails, ["ada@example.com"])
        XCTAssertEqual(LeaveModel.rows(kept.contact).map(\.kind), [.x, .email])
    }

    func testAFetchKeepsAGoodCardAndARefusalForgetsNothing() async throws {
        let defaults = try XCTUnwrap(UserDefaults(suiteName: "w14-probes-\(UUID().uuidString)"))
        let leave = LeaveModel(defaults: defaults)
        leave.open()
        XCTAssertEqual(leave.state, .unavailable)
        XCTAssertEqual(leave.caption, "It comes the next time the server is reached")
        XCTAssertEqual(leave.payload, "")
        // A card that arrives while the sheet says there is none shows at once.
        leave.fetched(.card(LeaveCard(contact: ada)))
        XCTAssertEqual(leave.state, .card)
        XCTAssertEqual(leave.payload, LeaveModel.vcard(contact: ada))
        XCTAssertNotNil(defaults.data(forKey: LeaveModel.cacheKey), "a good card is kept on the phone")
        // A newer card while the sheet shows one waits for the next open: nothing moves under his thumb.
        var newer = ada
        newer.signal = ""
        newer.signalLink = ""
        leave.fetched(.card(LeaveCard(contact: newer)))
        XCTAssertEqual(leave.rows.map(\.kind), [.signal, .x, .email])
        leave.close()
        leave.open()
        XCTAssertEqual(leave.rows.map(\.kind), [.x, .email])
        leave.close()
        // A refusal or no answer never forgets the card kept.
        leave.fetched(.none("no_contact"))
        leave.fetched(.unreachable)
        XCTAssertEqual(LeaveModel(defaults: defaults).card, LeaveCard(contact: newer))
        leave.open()
        XCTAssertEqual(leave.state, .card)
        // refresh fetches in the background, one at a time, and an open never does.
        let asked = Counter()
        let full = LeaveCard(contact: ada)
        leave.fetch = { _ in
            asked.add()
            return .card(full)
        }
        leave.close()
        leave.refresh(origin: URL(string: "http://127.0.0.1:9/"))
        leave.refresh(origin: URL(string: "http://127.0.0.1:9/"))
        var waited = 0
        while leave.card != full, waited < 80 {
            try await Task.sleep(for: .milliseconds(25))
            waited += 1
        }
        XCTAssertEqual(leave.card, full)
        XCTAssertEqual(asked.count, 1, "two refreshes at once fetched twice")
        leave.open()
        leave.choose(.x)
        leave.close()
        try await Task.sleep(for: .milliseconds(100))
        XCTAssertEqual(asked.count, 1, "an open, a row's tap or a close fetched the card")
    }

    // MARK: MY CARD with no network

    /// The brief's probe: with a card kept on the phone and no server at all, MY CARD (as SHARE MY CONTACT opens it)
    /// is the contact code and the three rows at once, drawn on its first frame and read back by a camera's detector;
    /// a row's tap puts its link in the code, a second tap the card again. With Signal unset, its row is not there.
    func testMyCardShowsTheCodeAndTheRowsAtOnceWithNoNetwork() throws {
        let saved = UserDefaults.standard.data(forKey: LeaveModel.cacheKey)
        defer {
            if let saved {
                UserDefaults.standard.set(saved, forKey: LeaveModel.cacheKey)
            } else {
                UserDefaults.standard.removeObject(forKey: LeaveModel.cacheKey)
            }
        }
        for withSignal in [true, false] {
            var contact = ada
            if !withSignal {
                contact.signal = ""
                contact.signalLink = ""
            }
            UserDefaults.standard.set(try JSONEncoder().encode(LeaveCard(contact: contact)), forKey: LeaveModel.cacheKey)
            var config = LaunchConfig()
            config.still = true
            config.silentSpeech = true
            config.words = .off
            config.server = URL(string: "ws://127.0.0.1:9/ws")!       // nothing listens there
            config.input = .file(URL(fileURLWithPath: "/tmp/room.wav"))
            let model = AppModel(config: config)
            let asked = Counter()
            model.leave.fetch = { _ in
                asked.add()
                return .unreachable
            }
            model.openLeave()
            // At once: no await between the tap and what the sheet holds.
            XCTAssertEqual(model.leave.state, .card)
            XCTAssertEqual(model.leave.payload, LeaveModel.vcard(contact: contact))
            XCTAssertEqual(model.leave.caption, "Scan to save my contact")
            let kinds: [ContactKind] = withSignal ? [.signal, .x, .email] : [.x, .email]
            XCTAssertEqual(model.leave.rows.map(\.kind), kinds)
            XCTAssertEqual(model.leave.rows.map(\.handle),
                           (withSignal ? ["ada.42"] : []) + ["@AdaQuill", "ada@example.com"])
            let drawn = try draw(LeaveSheet(model: model), name: withSignal ? "my-card" : "my-card-no-signal")
            XCTAssertEqual(read(drawn), LeaveModel.vcard(contact: contact), "the code on the first frame")

            model.leave.choose(.x)
            XCTAssertEqual(model.leave.payload, "https://x.com/AdaQuill")
            XCTAssertEqual(model.leave.caption, "Scan to find me on X")
            XCTAssertEqual(read(try draw(LeaveSheet(model: model), name: withSignal ? "my-card-x" : "")),
                           "https://x.com/AdaQuill")
            model.leave.choose(.email)
            XCTAssertEqual(model.leave.payload, "mailto:ada@example.com")
            model.leave.choose(.email)
            XCTAssertEqual(model.leave.payload, LeaveModel.vcard(contact: contact), "a second tap: the card again")
            model.leave.choose(.signal)
            XCTAssertEqual(model.leave.payload, withSignal ? "https://signal.me/#eu/Zm9vYmFyYmF6"
                                                           : LeaveModel.vcard(contact: contact))
            // Off the record it is the same sheet: a code is not audio.
            model.toggleRecord()
            XCTAssertFalse(model.onRecord)
            XCTAssertEqual(model.leave.state, .card, "going off the record closed the sheet")
            model.leave.close()
            model.openLeave()
            XCTAssertEqual(model.leave.payload, LeaveModel.vcard(contact: contact), "every open starts on the card")
            model.leave.close()
            XCTAssertEqual(model.leave.state, .closed)
            RunLoop.current.run(until: Date().addingTimeInterval(0.1))
            XCTAssertEqual(asked.count, 0, "MY CARD asked the network")
        }
    }

    /// The sheet drawn at the size it has on a 402 x 874 phone (below the status bar, above the home bar), as an image;
    /// kept under /tmp/familiar-shots when named.
    private func draw(_ view: some View, name: String) throws -> UIImage {
        let size = CGSize(width: 402, height: 874 - 62 - 34)
        let controller = UIHostingController(rootView: AnyView(view.environment(\.still, true)
            .preferredColorScheme(.dark)))
        controller.safeAreaRegions = []
        let window = UIWindow(frame: CGRect(origin: .zero, size: size))
        window.overrideUserInterfaceStyle = .dark
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        RunLoop.current.run(until: Date().addingTimeInterval(0.3))
        controller.view.layoutIfNeeded()
        let format = UIGraphicsImageRendererFormat()
        format.scale = 3
        let image = UIGraphicsImageRenderer(bounds: window.bounds, format: format).image { context in
            UIColor(Theme.surface).setFill()
            context.fill(window.bounds)
            controller.view.layer.render(in: context.cgContext)
        }
        window.isHidden = true
        if !name.isEmpty {
            let out = URL(fileURLWithPath: "/tmp/familiar-shots")
            try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
            try XCTUnwrap(image.pngData()).write(to: out.appendingPathComponent("\(name).png"))
        }
        return image
    }
}

/// How many times the probes' stand-in for the network was asked.
private final class Counter: @unchecked Sendable {
    private let lock = NSLock()
    private var n = 0

    func add() {
        lock.withLock { n += 1 }
    }

    var count: Int {
        lock.withLock { n }
    }
}
