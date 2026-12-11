import CoreImage
import XCTest

/// W14 Pages on the phone (docs/research/w14-pagesbuild.md, seat W14 Pages Build): a talk page's card, READ and
/// SHARE CODE.
final class W14Pages: FamiliarCheck {
    /// A personal session; the server has made one page (FAMILIAR_PAGES on, the fake model, so one name is unsure) for
    /// a talk that ended before the run, and cards it as the session starts. In order:
    /// 1. the page card in the feed (`card`: its id, head and text), opened in full (`full`: the kind, the text, and
    ///    the frames of READ and SHARE CODE).
    /// 2. SHARE CODE with one name unsure and his copy unread: the review (`review`: its web view, the page it shows,
    ///    SHARE ANYWAY); SHARE ANYWAY: the code (`code`: read from a screenshot with Core Image's QR detector, the code's
    ///    Debug value, the title and status); CLOSE (`closed`).
    /// 3. SHARE CODE again: the code at once, never the review (`again`: as `code`, and whether the review showed).
    /// 4. READ: Safari's view over the card (`read`: shown, gone, back, and the page the app handed it).
    /// Ends with `end`.
    func testTalkPageKeys() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")
        let title = param("TITLE", "")

        // 1. The page card, then the card in full with its two keys.
        var cardId = ""
        let arrived = waitUntil(number("CARD_TIMEOUT", 60)) {
            let seen = self.look()
            for id in self.ids("card", in: seen) where (self.label("card.\(id).text", in: seen) ?? "").contains(title) {
                cardId = id
                return true
            }
            return false
        }
        report("card", ["arrived": arrived, "id": cardId, "head": label("card.\(cardId).head") ?? "",
                        "text": label("card.\(cardId).text") ?? ""])
        XCTAssertTrue(arrived, "no card in the feed holds \(title.debugDescription)")
        guard arrived else { return }
        tap("card.\(cardId).text", key: "open")
        let opened = waitUntil(10) { self.element("full.card").exists && self.element("full.page.share").exists }
        var seen = look()
        report("full", ["opened": opened, "kind": label("full.kind", in: seen) ?? "",
                        "text": label("full.text", in: seen) ?? "", "read": box("full.page.read"),
                        "share": box("full.page.share"), "screen": [Double(app.frame.width)]])
        XCTAssertTrue(opened, "the page card opened in full without SHARE CODE")
        guard opened else { return }

        // 2. SHARE CODE: the review first (a name unsure, his copy unread), then SHARE ANYWAY and the code.
        tap("full.page.share", key: "share")
        let reviewed = waitUntil(10) { self.element("page.share_anyway").exists }
        seen = look()
        report("review", ["shown": reviewed, "web": element("page.review.web").exists,
                          "url": value("page.review.url", in: seen) ?? "", "code": element("page.code").exists])
        XCTAssertTrue(reviewed, "SHARE CODE showed no review while a name is unsure and his copy unread")
        guard reviewed else { return }
        tap("page.share_anyway", key: "anyway")
        report("code", shown())
        tap("page.close", key: "close")
        let closed = waitUntil(8) { !self.element("page.code").exists && self.element("full.page.share").exists }
        report("closed", ["closed": closed])

        // 3. SHARE CODE again: the address it keeps, at once; never the review again.
        tap("full.page.share", key: "share_again")
        let review = waitUntil(1.5) { self.element("page.share_anyway").exists }
        var again = shown()
        again["review"] = review
        report("again", again)
        if review { tapIfPresent("page.review.close", key: "review_close") } else { tapIfPresent("page.close", key: "close_again") }
        _ = waitUntil(8) { self.element("full.page.read").exists }

        // 4. READ: his copy in Safari's view over the card.
        tap("full.page.read", key: "read_tap")
        let service = XCUIApplication(bundleIdentifier: "com.apple.SafariViewService")
        let keys = [app.buttons["Done"], service.buttons["Done"], service.buttons["Close"]]
        var done: XCUIElement?
        let safari = waitUntil(20) {
            done = keys.first { $0.exists }
            return done != nil
        }
        done?.tap()
        let gone = waitUntil(8) { !(done?.exists ?? false) }
        let back = waitUntil(8) { self.element("full.card").exists }
        seen = look()
        report("read", ["safari": safari, "gone": gone, "back": back, "web": value("full.web", in: seen) ?? ""])
        XCTAssertTrue(safari, "READ showed no Safari view")
        report("end")
    }

    /// The code screen once it shows a code: read back from a screenshot, the code's Debug value, title and status.
    func shown() -> [String: Any] {
        let showing = waitUntil(20) { self.element("page.code").exists && self.label("page.status") == "TALK PAGE" }
        var decoded: String?
        for attempt in 0..<5 where showing && decoded == nil {
            pause(attempt == 0 ? 0.5 : 0.4)
            decoded = Self.read(element("page.code").screenshot().image)
        }
        let seen = look()
        return ["showing": showing, "decoded": decoded ?? "", "value": value("page.code", in: seen) ?? "",
                "title": label("page.title", in: seen) ?? "", "status": label("page.status", in: seen) ?? ""]
    }

    static func read(_ image: UIImage) -> String? {
        guard let cg = image.cgImage else { return nil }
        let detector = CIDetector(ofType: CIDetectorTypeQRCode, context: nil,
                                  options: [CIDetectorAccuracy: CIDetectorAccuracyHigh])
        return (detector?.features(in: CIImage(cgImage: cg)) ?? []).compactMap { ($0 as? CIQRCodeFeature)?.messageString }
            .first
    }

    /// An element's frame as [x, y, width, height] in points (empty when it is not there).
    func box(_ id: String) -> [Double] {
        let found = element(id)
        guard found.exists else { return [] }
        let frame = found.frame
        return [Double(frame.minX), Double(frame.minY), Double(frame.width), Double(frame.height)]
    }
}
