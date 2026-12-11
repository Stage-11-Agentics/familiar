import CoreImage
import XCTest

/// W14 Leave, his contact card as a code; *(w13 My Card)* since Thu Dec 3 (Atin, 9:55 AM: "shouldn't my card be Just a
/// QR code and an easy way to connect with me on signal and X and email"): the code and Signal, X and Email under it,
/// at once, from the card the phone keeps.
final class W14Leave: FamiliarCheck {
    static let kinds = ["signal", "x", "email"]

    /// A personal session; the check's proxy cuts the network once the app has fetched the card. In order:
    /// 1. live (`live`), the CHAT band (`bar`); the link drops (`cut`: `status.connection` no longer `live`).
    /// 2. SHARE MY CONTACT on the record (`open`), and the sheet as soon as it shows (`sheet`: its state, title, the
    ///    seconds from the tap, the code read from a screenshot of `leave.code` with Core Image's QR detector and its
    ///    Debug value and label, the name and the line under it, each row's label, value and frame, the frames of the
    ///    code, CLOSE and DONE, and how many `record.toggle` there are).
    /// 3. Each row tapped (`chosen_<kind>`: the code read, its value, the line, the row's value), the chosen row tapped
    ///    again (`back`: the code read, the row's value). DONE (`closed`: the records waiting, `leave.open`'s value).
    /// 4. The network back (`relive`), and the card left answered on the link (`sent`: `leave.open`'s value back to 0).
    /// 5. Off the record from the live screen (`off_tap`), SHARE MY CONTACT again (`open_off`): the sheet on the card
    ///    (`off_sheet`), the striped frame over it (`stripes`: at 3 pt from the left edge, the share of light and dark
    ///    pixels beside the sheet's top line and beside the code); the sheet's own recording key back on the record
    ///    (`on`: `record.toggle`'s value, the sheet still open); DONE (`closed_on`: `record.state`, records waiting).
    /// Ends with `end`.
    func testMyCard() {
        launch()
        XCTAssertTrue(waitLive(number("LIVE_TIMEOUT", 45)), "status.connection never read `live`")
        report("live")
        // (w13) 0.8: the key at the right of the CHAT band, 8 pt after CHAT; END is only in the Menu, so a one-handed
        // tap at a goodbye never ends the session (W12 Settings' spec ca404a8). Since Dec 3 it is 176 x 42 and its
        // label says what it does (Atin: MY CARD did not; W12 Settings, row 57).
        report("bar", ["leave": box("leave.open"), "chat": box("chat.open"), "end": box("session.end"),
                       "label": label("leave.open") ?? ""])
        let cut = waitUntil(number("CUT_TIMEOUT", 30)) { self.value("status.connection") != "live" }
        report("cut", ["cut": cut, "connection": value("status.connection") ?? ""])
        XCTAssertTrue(cut, "the link never dropped when the check cut the network")

        // 2. The sheet, at once, with no network.
        guard let tapped = tap("leave.open", key: "open") else { return }
        let shown = waitUntil(5, every: 0.05) {
            self.value("leave.sheet") == "card" && self.element("leave.code").exists
        }
        let seconds = Date().timeIntervalSince(tapped)
        let code = readCode()
        let seen = look()
        var rows: [String: Any] = [:]
        for kind in Self.kinds {
            let id = "leave.kind.\(kind)"
            rows[kind] = seen.contains { $0.id == id }
                ? ["label": label(id, in: seen) ?? "", "value": value(id, in: seen) ?? "", "box": box(id)] : [:]
        }
        report("sheet", ["shown": shown, "seconds": seconds, "state": value("leave.sheet", in: seen) ?? "",
                         "title": label("leave.sheet", in: seen) ?? "", "decoded": code.decoded ?? "",
                         "value": code.value, "label": label("leave.code", in: seen) ?? "",
                         "name": label("leave.name", in: seen) ?? "", "note": label("leave.note", in: seen) ?? "",
                         "rows": rows, "code": box("leave.code"), "close": box("leave.close"), "done": box("leave.done"),
                         "sheet_box": box("leave.sheet"),
                         "toggles": seen.filter { $0.id == "record.toggle" }.count])
        XCTAssertTrue(shown, "the sheet did not show the code (`leave.sheet` \(value("leave.sheet") ?? "<none>"))")
        XCTAssertEqual(code.decoded, code.value, "the code read from the screen is not the vCard the app says it holds")
        shot("card")

        // 3. A row's tap: its link in the code; the chosen row's tap: the card again.
        for kind in ["x", "signal", "email"] where !(rows[kind] as? [String: Any] ?? [:]).isEmpty {
            let id = "leave.kind.\(kind)"
            tap(id, key: "tap_\(kind)")
            XCTAssertTrue(waitUntil(3, every: 0.05) { self.value(id) == "on" }, "`\(id)` never read `on`")
            let chosen = readCode()
            report("chosen_\(kind)", ["decoded": chosen.decoded ?? "", "value": chosen.value,
                                       "note": label("leave.note") ?? "", "row": value(id) ?? "",
                                       "label": label("leave.code") ?? ""])
            if kind == "x" { shot("x") }
            tap(id, key: "untap_\(kind)")
            XCTAssertTrue(waitUntil(3, every: 0.05) { self.value(id) == "off" }, "`\(id)` never read `off` again")
            let back = readCode()
            report("back_\(kind)", ["decoded": back.decoded ?? "", "value": back.value, "row": value(id) ?? "",
                                    "note": label("leave.note") ?? ""])
        }

        tap("leave.done", key: "done")
        XCTAssertTrue(waitUntil(5) { !self.element("leave.sheet").exists }, "DONE did not close the sheet")
        report("closed", ["waiting": value("leave.open") ?? ""])

        // 4. The network back: the card he left goes to the server.
        let relive = waitLive(number("LIVE_TIMEOUT", 45))
        report("relive", ["live": relive])
        XCTAssertTrue(relive, "the link never came back after the check restored the network")
        let sent = waitUntil(15) { self.value("leave.open") == "0" }
        report("sent", ["sent": sent, "waiting": value("leave.open") ?? ""])

        // 5. Off the record: the same sheet at once, under the striped frame, and nothing recorded; its own recording
        // key goes back on the record and the sheet stays.
        tap("record.toggle", key: "off_tap")
        XCTAssertTrue(waitUntil(5) { self.value("record.toggle") == "off" }, "`record.toggle` never read `off`")
        tap("leave.open", key: "open_off")
        let offShown = waitUntil(5, every: 0.05) {
            self.value("leave.sheet") == "card" && self.element("leave.code").exists
        }
        report("off_sheet", ["shown": offShown, "state": value("leave.sheet") ?? "", "code": readCode().decoded ?? "",
                             "toggles": look().filter { $0.id == "record.toggle" }.count])
        report("stripes", stripes())
        shot("off")
        tap("record.toggle", key: "on_tap")
        let on = waitUntil(5) { self.value("record.toggle") == "on" }
        report("on", ["on": on, "open": element("leave.sheet").exists, "state": value("leave.sheet") ?? ""])
        tap("leave.done", key: "done_on")
        XCTAssertTrue(waitUntil(5) { !self.element("leave.sheet").exists }, "DONE did not close the sheet")
        report("closed_on", ["record": value("record.state") ?? "", "waiting": value("leave.open") ?? ""])
        pause(1)
        endSession()
    }

    // MARK: helpers

    /// A still moment for a picture of the screen (`--shots`), when CHECK_SHOT_PAUSE is set.
    func shot(_ name: String) {
        let wait = number("SHOT_PAUSE", 0)
        guard wait > 0 else { return }
        report("shot", ["name": name])
        pause(wait)
    }

    /// An element's frame as [x, y, width, height] in points (empty when it is not there).
    func box(_ id: String) -> [Double] {
        let found = element(id)
        guard found.exists else { return [] }
        let frame = found.frame
        return [Double(frame.minX), Double(frame.minY), Double(frame.width), Double(frame.height)]
    }

    /// The code as a camera reads it (a screenshot of `leave.code`, up to five tries as it settles) and its Debug value.
    func readCode() -> (decoded: String?, value: String) {
        var decoded: String?
        for attempt in 0..<5 where decoded == nil {
            pause(attempt == 0 ? 0.2 : 0.4)
            decoded = Self.read(element("leave.code").screenshot().image)
        }
        return (decoded, value("leave.code") ?? "")
    }

    static func read(_ image: UIImage) -> String? {
        guard let cg = image.cgImage else { return nil }
        let detector = CIDetector(ofType: CIDetectorTypeQRCode, context: nil,
                                  options: [CIDetectorAccuracy: CIDetectorAccuracyHigh])
        return (detector?.features(in: CIImage(cgImage: cg)) ?? []).compactMap { ($0 as? CIQRCodeFeature)?.messageString }
            .first
    }

    /// The screen's left edge over the sheet, at 3 pt (inside the paused state's striped frame): along the sheet's top
    /// line (dark under no stripes) and beside the code (white under no stripes), the share of light pixels (above
    /// 170 of 255) and of dark ones (below 60), and how many were read.
    func stripes() -> [String: Any] {
        guard let cg = XCUIScreen.main.screenshot().image.cgImage else { return ["error": "no screenshot"] }
        let scale = CGFloat(cg.width) / max(1, app.frame.width)
        let sheet = element("leave.sheet").frame, code = element("leave.code").frame
        func band(_ top: CGFloat, _ bottom: CGFloat) -> [String: Any] {
            let values = column(cg, x: Int(3 * scale), from: Int(top * scale), to: Int(bottom * scale))
            let n = Double(max(1, values.count))
            let light: Double = Double(values.filter { $0 > 170 }.count) / n
            let dark: Double = Double(values.filter { $0 < 60 }.count) / n
            return ["light": light, "dark": dark, "n": values.count]
        }
        let bar: [String: Any] = band(sheet.minY + 4, sheet.minY + 52)
        let beside: [String: Any] = band(code.minY, code.maxY)
        return ["bar": bar, "code": beside]
    }

    /// The brightness (0 to 255, the mean of red, green and blue) of the pixels of column `x`, rows `from` to `to`.
    func column(_ cg: CGImage, x: Int, from: Int, to: Int) -> [Double] {
        let top = max(0, from), bottom = min(cg.height, to)
        let rows = bottom - top
        guard rows > 0, x >= 0, x < cg.width else { return [] }
        var pixels = [UInt8](repeating: 0, count: rows * 4)
        let drawn = pixels.withUnsafeMutableBytes { buffer -> Bool in
            guard let context = CGContext(data: buffer.baseAddress, width: 1, height: rows, bitsPerComponent: 8,
                                          bytesPerRow: 4, space: CGColorSpaceCreateDeviceRGB(),
                                          bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return false }
            // The context's first row is its top: the image is placed so that its row `top` lands there.
            context.draw(cg, in: CGRect(x: -x, y: bottom - cg.height, width: cg.width, height: cg.height))
            return true
        }
        guard drawn else { return [] }
        var out: [Double] = []
        out.reserveCapacity(rows)
        for row in 0..<rows {
            let red = Int(pixels[row * 4]), green = Int(pixels[row * 4 + 1]), blue = Int(pixels[row * 4 + 2])
            let sum: Int = red + green + blue
            out.append(Double(sum) / 3)
        }
        return out
    }
}
