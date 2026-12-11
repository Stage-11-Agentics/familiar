import XCTest

/// W13 Chat Link (the merge review of 05deec8, item 1): a question typed on a page gets one answer, or a notice he can
/// ask again from, whatever the link does: it drops between SEND and the answer, the line is refused, the phone is
/// offline and the app is killed, the session was never named. The app reaches the server through the check's relay
/// (`checks/w13_chat_link.py`), which swallows the answer to CHECK_DROP and cuts the link, refuses CHECK_REFUSE itself
/// with an `error` carrying its ref, and goes down when this test reports `relay_down` (every link cut, every new one
/// refused) until it reports `relay_up`. The server runs the fake listener with FAMILIAR_FAKE_ANSWER=1: every line it
/// is asked is answered at once (`fake answer: <its first 8 words>`) with the line's `ref`. The Python side makes the
/// verdict.
final class W13ChatLink: FamiliarCheck {
    private var drop: String { param("DROP", "Where is the tide table from") }
    private var refuse: String { param("REFUSE", "Who wrote the tables") }
    private var offline: String { param("OFFLINE", "When were they wrong") }
    private var never: String { param("NEVER", "What was the first card about") }

    /// The page's conversation as drawn: each message's value (`you`, `listener`, `notice`) and words, in order.
    private func conversation(_ seen: Seen) -> [[String]] {
        var out: [[String]] = []
        while let value = value("chat.message.\(out.count)", in: seen) {
            out.append([value, label("chat.message.\(out.count)", in: seen) ?? ""])
        }
        return out
    }

    /// What the page shows of its question: the conversation, the line under a question on its way
    /// (`chat.status`), whether ASK AGAIN shows, and which page it is.
    private func page(_ key: String, _ fields: [String: Any] = [:]) {
        let seen = look()
        var row = fields
        row["messages"] = conversation(seen)
        row["status"] = label("chat.status", in: seen) ?? ""
        row["again"] = seen.contains { $0.id == "chat.again" }
        row["page"] = value("full.card", in: seen) ?? ""
        report(key, row)
    }

    /// Types `text` in the open page's box and sends it.
    private func send(_ text: String, key: String) {
        let field = element("chat.field")
        guard field.waitForExistence(timeout: 5) else {
            report("missing", ["id": "chat.field"])
            return XCTFail("`chat.field` did not appear")
        }
        dismissKeyboardTip()
        if !(field.value(forKey: "hasKeyboardFocus") as? Bool ?? false) { field.tap() }
        field.typeText(text)
        tap("chat.send", key: key, fields: ["text": text])
    }

    /// Waits until message `n` reads `value`; true when it does.
    private func waitMessage(_ n: Int, _ value: String, _ timeout: Double) -> Bool {
        waitUntil(timeout) { self.value("chat.message.\(n)") == value }
    }

    /// Asks the relay to go down or come back, and waits until the app's link says so (the page closed: the link's
    /// state is under it).
    private func relay(down: Bool) {
        report(down ? "relay_down" : "relay_up")
        guard down else { return }
        closePage(key: "close_for_link")
        let off = waitUntil(15) { (self.value("status.connection") ?? "live") != "live" }
        report("link_down", ["down": off, "connection": value("status.connection") ?? "<none>"])
    }

    /// The page of the card with this id in the feed (his own card `y1`): brought into view, opened with CHAT.
    private func openCard(_ id: String) {
        _ = element("card.\(id)").waitForExistence(timeout: 10)
        bringIntoView("card.\(id)", key: id)
        tap("chat.open", key: "open_\(id)")
        _ = element("full.card").waitForExistence(timeout: 5)
        pause(0.5)
        keyboardDown()
    }

    func testOneAnswerOrANoticeWhateverTheLinkDoes() {
        launch()
        guard waitLive(60) else { return XCTFail("the link never came up") }

        // 1. The link drops between SEND and the answer: the relay swallows the answer and cuts the link. The same
        //    question goes again on the next link and its answer lands here, once.
        tap("chat.open", key: "chat_new")
        guard element("full.card").waitForExistence(timeout: 5) else { return XCTFail("CHAT opened no page") }
        send(drop, key: "drop_send")
        let dropped = waitMessage(1, "listener", 25)
        pause(2)
        page("drop", ["answered": dropped])

        // 2. A refused question: the notice says why, with ASK AGAIN; ASK AGAIN asks it again and it is answered.
        send(refuse, key: "refuse_send")
        let refused = waitMessage(3, "notice", 10)
        keyboardDown()
        page("refused", ["notice": refused])
        tap("chat.again", key: "again_tap")
        let again = waitMessage(5, "listener", 15)
        pause(1)
        page("asked_again", ["answered": again])

        // 3. Offline: the question waits for the link (never sent, never thinking); the app is killed; after the
        //    relaunch it is still there, waiting, and once the link is back it goes and is answered, once.
        relay(down: true)
        openCard("y1")
        send(offline, key: "offline_send")
        pause(1)
        keyboardDown()
        page("offline_sent")
        kill()
        launch(dropping: ["FAMILIAR_AUTOSTART", "FAMILIAR_RESET"])
        guard resumeLeftOpen("left_open") else { return }
        guard element("record.toggle").waitForExistence(timeout: 15) else {
            return XCTFail("after the kill the session did not come back")
        }
        pause(1)
        report("relaunched", ["connection": value("status.connection") ?? "<none>",
                              "thread": label("card.y1.thread") ?? "", "feed": value("feed") ?? ""])
        openCard("y1")
        page("offline_restored")
        relay(down: false)
        let back = waitMessage(7, "listener", 30)
        pause(2)
        page("offline_answered", ["answered": back])

        // 4. A session never named: END, a launch that starts clean, the relay down, START and a question on a page
        //    of its own; the app is killed; after the relaunch his card and its question are there, waiting; once
        //    the link is back the session starts on the server and the question is answered, once.
        closePage()
        endSession()
        kill()
        launch(dropping: ["FAMILIAR_AUTOSTART"])
        guard element("session.start").waitForExistence(timeout: 15) else {
            return XCTFail("a clean launch did not show the start screen")
        }
        report("relay_down")
        pause(1)
        tap("session.start", key: "start_never")
        guard element("record.toggle").waitForExistence(timeout: 15) else { return XCTFail("Start showed no live screen") }
        pause(1)
        report("never_started", ["connection": value("status.connection") ?? "<none>", "feed": value("feed") ?? ""])
        tap("chat.open", key: "chat_never")
        guard element("full.card").waitForExistence(timeout: 5) else { return XCTFail("CHAT opened no page") }
        send(never, key: "never_send")
        pause(1)
        keyboardDown()
        page("never_sent")
        kill()
        launch(dropping: ["FAMILIAR_AUTOSTART", "FAMILIAR_RESET"])
        guard resumeLeftOpen("never_left_open") else { return }
        guard element("record.toggle").waitForExistence(timeout: 15) else {
            return XCTFail("after the kill the session never named did not come back")
        }
        pause(1)
        report("never_relaunched", ["connection": value("status.connection") ?? "<none>",
                                    "thread": label("card.y1.thread") ?? "", "feed": value("feed") ?? ""])
        openCard("y1")
        page("never_restored")
        relay(down: false)
        let named = waitMessage(1, "listener", 40)
        pause(2)
        page("never_answered", ["answered": named])

        closePage()
        endSession()
    }

    /// *(w12)* A relaunch shows the session left open and hears nothing until RESUME (W12 One session): RESUME.
    private func resumeLeftOpen(_ key: String) -> Bool {
        let shown = element("session.resume").waitForExistence(timeout: 15)
        report(key, ["shown": shown])
        guard shown else {
            XCTFail("after the kill the relaunch did not show the session left open (`session.resume`)")
            return false
        }
        return tap("session.resume", key: "\(key)_resume") != nil
    }
}
