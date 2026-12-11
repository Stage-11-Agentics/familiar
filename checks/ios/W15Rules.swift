import XCTest

/// W15 Rules (checks/w15_phone_rules.py): the conference's rules on the phone, driven through PROTOCOL.md's
/// identifiers only. The words come from the check's scripted relay (FAMILIAR_WORDS), which says a speaker's request
/// a few seconds into the first run. *(Atin, Dec 3, 9:16 AM: "I'd rather those sorts of state change actions require
/// user interface on a card")* The request puts one card in the feed, `rules.card.ask1`, with LEAVE and STAY; Familiar
/// never leaves on its own. With `CHECK_SHOT_PAUSE` the test reports `shot` and holds still for the Python side's
/// pictures (`--shots`).
final class W15Rules: FamiliarCheck {
    static let card = "rules.card.ask1"

    /// The day's first Start shows the badges' gate (FAMILIAR_BADGE=on); a tap sends `badge`. Then *(9:52 AM,
    /// FAMILIAR_NOTIFY=on)* the line of why about notifications, its key bringing the system's question (allowed). The
    /// request heard in the
    /// phone's own words puts the card up, still on the record; LEAVE takes it off with the notice and *(the Familiar
    /// Captain, Dec 3, 8:29 AM)* the one key back, BACK ON THE RECORD, and the card reads LEFT. Tapped while the talk is
    /// on, the key asks first, and STAY OFF keeps it off; the record key asks the same. *(w15 with W16 Words Tap)* The
    /// face's keys take their own taps and a tap on its notice opens no Transcript. A relaunch shows the session
    /// left open and *(w12)* its RESUME (a resume, not a Start: no gate) shows the notice again, still off, with the key
    /// and the card as answered; once the talk is over on the phone's clock (the relaunch sets FAMILIAR_CLOCK
    /// CHECK_OFFER_LEAD s before CHECK_TALK_UNTIL), one tap on the key goes back on with no question, the agent's line
    /// back. Then End.
    func testLeavesOnNoAIs() throws {
        let card = Self.card
        launch()
        guard element("badge.gate").waitForExistence(timeout: 15) else {
            report("missing", ["id": "badge.gate"])
            XCTFail("`badge.gate` did not show on the day's first Start")
            return
        }
        report("gate", ["label": label("badge.gate") ?? ""])
        tap("badge.shown", key: "badge")
        report("gate_after", ["present": element("badge.gate").exists])
        // (the Familiar Captain, Dec 3, 9:52 AM) Then, never asked about notifications (FAMILIAR_NOTIFY=on): one line
        // of why, and at its key the system's question, allowed here, so the card's notification goes out for real.
        let why = element("notify.gate").waitForExistence(timeout: 10)
        report("notify_gate", ["shown": why, "why": label("notify.why") ?? "", "record": value("record.state") ?? ""])
        if why {
            shot("0-notify-why")
            tap("notify.ask", key: "notify_ask")
            let allow = XCUIApplication(bundleIdentifier: "com.apple.springboard").alerts.buttons["Allow"]
            let asked = allow.waitForExistence(timeout: 10)
            if asked { allow.tap() }
            report("notify_asked", ["asked": asked, "gate": element("notify.gate").exists])
        }
        waitLive(20)
        let agent = look()
        report("agent", ["label": label("rules.agent", in: agent) ?? "", "value": value("rules.agent", in: agent) ?? "",
                         "record": value("record.state", in: agent) ?? ""])

        // The relay says the request: the card asks, and nothing else changes.
        guard waitUntil(30, every: 0.1, { self.element(card).exists }) else {
            report("missing", ["id": card])
            XCTFail("`\(card)` did not show after the relay said the request")
            return
        }
        let seenAt = Date()   // the moment the card was first seen; the look after it takes its own time
        report("asked", ask(look()), at: seenAt)
        shot("1-ask-open")
        pause(Self.guardWait)   // rule 8: the card came into view by itself

        // LEAVE: off the record with the reason; the card answered.
        tap("\(card).leave", key: "leave")
        guard element("rules.noais").waitForExistence(timeout: 5) else {
            report("missing", ["id": "rules.noais"])
            XCTFail("`rules.noais` did not show after LEAVE")
            return
        }
        var left = ask(look())
        left["left_at"] = label("rules.left_at") ?? ""
        left["back"] = label("rules.back") ?? ""
        left["notice_label"] = label("rules.noais") ?? ""
        report("left", left)
        shot("2-ask-left")

        // BACK ON THE RECORD while the talk is on asks first; STAY OFF keeps it off.
        tap("rules.back", key: "back_ask")
        guard element("rules.ask").waitForExistence(timeout: 5) else {
            report("missing", ["id": "rules.ask"])
            XCTFail("BACK ON THE RECORD while the talk is on did not ask (`rules.ask`)")
            return
        }
        report("ask", ["label": label("rules.ask") ?? "", "record": value("record.state") ?? ""])
        shot("3-back-ask")
        tap("rules.ask.stay", key: "stay")
        _ = element("rules.noais").waitForExistence(timeout: 5)
        let stayed = look()
        report("stayed", ["record": value("record.state", in: stayed) ?? "",
                          "notice": stayed.contains { $0.id == "rules.noais" },
                          "back": stayed.contains { $0.id == "rules.back" }, "transcript": transcriptOpens()])

        // The record key asks the same; STAY OFF again.
        tap("record.toggle", key: "key_tap")
        let keyAsked = element("rules.ask").waitForExistence(timeout: 5)
        report("key_ask", ["asked": keyAsked, "record": value("record.state") ?? ""])
        if keyAsked { tap("rules.ask.stay", key: "key_stay") }
        _ = element("rules.noais").waitForExistence(timeout: 5)

        // (w15 with W16 Words Tap) A tap on the band's no-AIs face away from its key (its notice) opens nothing: the
        // Transcript's tap layer is the words' only, never over this face.
        tap("rules.noais", key: "face_tap")
        report("face_tapped", ["transcript": transcriptOpens(), "notice": element("rules.noais").exists,
                               "back": element("rules.back").exists, "record": value("record.state") ?? ""])
        pause(2)

        // A relaunch: the notice, the key and the answered card as they were.
        kill()
        let until = try XCTUnwrap(ISO8601DateFormatter().date(from: param("TALK_UNTIL", "")), "CHECK_TALK_UNTIL")
        let lead = number("OFFER_LEAD", 20)
        launch(["FAMILIAR_CLOCK": Self.stamp(until.addingTimeInterval(-lead))],
               dropping: ["FAMILIAR_AUTOSTART", "FAMILIAR_RESET"])
        let launchedAt = Date()   // the app's clock read `until - lead` before this
        // (w12) A launch never opens the input: the session he left open goes on at RESUME.
        let leftOpen = tap("session.resume", key: "resume", timeout: 20) != nil
        let back = element("rules.noais").waitForExistence(timeout: 20)
        _ = element(card).waitForExistence(timeout: 5)
        let relaunched = look()
        report("relaunched", ["left_open": leftOpen, "notice": back, "record": value("record.state", in: relaunched) ?? "",
                              "back": relaunched.contains { $0.id == "rules.back" },
                              "gate": relaunched.contains { $0.id == "badge.gate" },
                              "card": value(card, in: relaunched) ?? "",
                              "answer": label("\(card).answer", in: relaunched) ?? ""])
        shot("4-noais")

        // Over on the phone's clock: one tap on the key goes back on, with no question.
        pause(until: launchedAt.addingTimeInterval(lead + 2))
        report("over")
        tap("rules.back", key: "back")
        let on = waitUntil(10) { self.value("record.state") == "on" }
        let after = look()
        report("back_on", ["on": on, "agent": label("rules.agent", in: after) ?? "",
                           "notice": after.contains { $0.id == "rules.noais" },
                           "asked": after.contains { $0.id == "rules.ask" }])
        pause(2)
        endSession()
        report("final")
    }

    /// Nothing before Start, one tap off, and only his open session resumes. Launched with no session and no
    /// FAMILIAR_AUTOSTART, the app waits on its start screen for CHECK_IDLE_S s; Start goes live. One tap on the record
    /// key goes off the record (no ask, no menu, no alert or sheet) and one more comes back. Killed with the session
    /// open, the relaunch shows it left open and *(w12)* RESUME resumes it on the record; then End, and a relaunch after
    /// the end opens on the start screen.
    func testCaptureOnlyAfterStart() throws {
        launch()
        _ = element("session.start").waitForExistence(timeout: 20)
        let idle = look()
        report("idle", ["ids": idle.map { $0.id }])
        pause(number("IDLE_S", 5))
        report("idle_end", ["start_shown": element("session.start").exists,
                            "record": value("record.state") ?? ""])
        tap("session.start", key: "start")
        report("live", ["live": waitLive(30), "record": value("record.state") ?? "",
                        "time": value("record.time") ?? ""])
        pause(3)

        let before = Set(look().map { $0.id })
        tap("record.toggle", key: "own_off")
        let off = waitUntil(3, every: 0.1) { self.value("record.state") == "off" }
        let seen = look()
        report("own_off_look", ["off": off, "record": value("record.state", in: seen) ?? "",
                                "new_ids": Set(seen.map { $0.id }).subtracting(before).sorted(),
                                "alerts": app.alerts.count, "sheets": app.sheets.count])
        pause(2)
        tap("record.toggle", key: "own_on")
        report("own_on_look", ["on": waitUntil(3, every: 0.1) { self.value("record.state") == "on" }])
        pause(3)

        kill()
        launch(dropping: ["FAMILIAR_AUTOSTART", "FAMILIAR_RESET"])
        // (w12) A launch never opens the input: his open session is left open until RESUME.
        let leftOpen = tap("session.resume", key: "resume", timeout: 20) != nil
        let resumed = waitLive(30)
        report("resumed", ["left_open": leftOpen, "live": resumed, "record": value("record.state") ?? "",
                           "start_shown": element("session.start").exists, "time": value("record.time") ?? ""])
        pause(number("RESUMED_S", 6))
        report("before_end", ["record": value("record.state") ?? "", "time": value("record.time") ?? ""])
        endSession()

        kill()
        launch(dropping: ["FAMILIAR_AUTOSTART", "FAMILIAR_RESET"])
        _ = element("session.start").waitForExistence(timeout: 20)
        pause(number("IDLE_S", 5))
        report("after_end", ["start_shown": element("session.start").exists, "record": value("record.state") ?? "",
                             "end_shown": element("session.end").exists])
        report("final")
    }

    /// (the review of a20681e, gate 1; *Atin, Dec 3, 9:16 AM*) Locked and offline, the request is still heard, and the
    /// card is waiting when he looks: the app starts with no server to reach (the check's proxy refuses every connection
    /// for its first outage), goes home and is locked while recording; the relay says the request while it is locked.
    /// CHECK_LOCKED_S s on, brought back: the card is open, still on the record, still offline. STAY answers it there;
    /// the link comes back (within CHECK_RELINK_S s) and the server has the STAY. Reports `recording`, `locked`,
    /// `unlocking`, `asked`, `stayed`, `relinked`.
    func testAsksLockedOffline() throws {
        let card = Self.card
        launch()
        let recording = waitUntil(15) { self.value("record.state") == "on" }
        report("recording", ["on": recording, "connection": value("status.connection") ?? ""])
        XCUIDevice.shared.press(.home)
        lockDevice()
        report("locked")
        pause(number("LOCKED_S", 14))
        report("unlocking")
        app.activate()
        // Briefly: the link comes back at the outage's end, and these looks must come before it.
        let front = waitUntil(4) { self.app.state == .runningForeground }
        let shown = element(card).waitForExistence(timeout: 5)
        var asked = ask(look())
        asked["front"] = front
        asked["shown"] = shown
        report("asked", asked)
        tap("\(card).stay", key: "stay")
        _ = waitUntil(3, every: 0.1) { self.value(card) == "stayed" }
        report("stayed", ask(look()))
        shot("5-ask-stayed")
        let relinked = waitLive(number("RELINK_S", 40))
        report("relinked", ["live": relinked, "record": value("record.state") ?? ""])
        pause(3)
        report("final")
    }

    /// *(the Merge Captain's review of 49b7993, R1)* Out for no AIs while the talk is on, the record key on a card's
    /// page asks where the question can be seen. On the record a line typed on CHAT's page makes a card of his own
    /// (`card.y1`); the page closed, the relay says the request and LEAVE answers the card. His own card, brought into
    /// view, opens its page off the record; its record key (`record.toggle`) asks: the page closes and `rules.ask.yes`
    /// is there to tap. YES goes back on the record, and *(w15 with W16 Words Tap)* the Transcript does not open.
    /// Reports `own`, `asked`, `left`, `page`, `key_on_page_look`, `yes_on`.
    func testTheRecordKeyOnAPageAsks() throws {
        let card = Self.card
        launch()   // before the offline test, which leaves its session open
        guard waitLive(20) else {
            report("missing", ["id": "status.connection live"])
            XCTFail("the session never went live")
            return
        }
        typeOnPage("What is tidal memory?", key: "typed")
        closePage()
        report("own", ["shown": element("card.y1").waitForExistence(timeout: 5), "feed": value("feed") ?? ""])
        // The relay says the request; the card comes into view (LATEST first, should it have come under the page).
        guard waitUntil(40, every: 0.2, { self.toLatest(key: "latest_to_ask") || self.element(card).exists }),
              element(card).waitForExistence(timeout: 5) else {
            report("missing", ["id": card])
            XCTFail("`\(card)` did not show after the relay said the request")
            return
        }
        report("asked", ask(look()))
        pause(Self.guardWait)
        tap("\(card).leave", key: "leave")
        guard element("rules.noais").waitForExistence(timeout: 5) else {
            report("missing", ["id": "rules.noais"])
            XCTFail("`rules.noais` did not show after LEAVE")
            return
        }
        report("left", ["record": value("record.state") ?? ""])

        // His own card's page, off the record, while the talk is on: its record key asks in sight.
        guard bringIntoView("card.y1", key: "y1") else {
            XCTFail("his own card `card.y1` could not be brought into view")
            return
        }
        tap("card.y1", key: "open_page")
        let page = element("full.card").waitForExistence(timeout: 5)
        report("page", ["open": page, "toggle": value("record.toggle") ?? ""])
        guard page else {
            XCTFail("a tap on `card.y1` off the record opened no page (`full.card`)")
            return
        }
        tap("record.toggle", key: "key_on_page")
        let yes = element("rules.ask.yes")
        let shown = yes.waitForExistence(timeout: 5)
        report("key_on_page_look", ["yes": shown, "hittable": shown && yes.isHittable,
                                    "page": element("full.card").exists, "label": label("rules.ask") ?? "",
                                    "toggle": value("record.toggle") ?? ""])
        shot("6-ask-from-page")
        guard shown else {
            XCTFail("the record key on a card's page asked nothing that can be seen (`rules.ask.yes`)")
            return
        }
        tap("rules.ask.yes", key: "yes")
        let on = waitUntil(10) { self.value("record.toggle") == "on" }
        report("yes_on", ["on": on, "toggle": value("record.toggle") ?? "", "record": value("record.state") ?? "",
                          "transcript": transcriptOpens()])
        pause(2)
        endSession()
        report("final")
    }

    /// The ask card and the state around it, from one look.
    private func ask(_ seen: Seen) -> [String: Any] {
        let card = Self.card
        return ["record": value("record.state", in: seen) ?? "", "connection": value("status.connection", in: seen) ?? "",
                "value": value(card, in: seen) ?? "", "head": label("\(card).head", in: seen) ?? "",
                "text": label("\(card).text", in: seen) ?? "", "line": label("\(card).line", in: seen) ?? "",
                "answer": label("\(card).answer", in: seen) ?? "",
                "keys": seen.filter { $0.id == "\(card).leave" || $0.id == "\(card).stay" }.map { $0.label },
                "notice": seen.contains { $0.id == "rules.noais" }]
    }

    /// *(w15 with W16 Words Tap)* True when the Transcript (`transcript.view`) is up within a second: a tap meant for
    /// the no-AIs face or its keys that the words' tap layer took instead.
    private func transcriptOpens() -> Bool {
        waitUntil(1.0, every: 0.1) { self.element("transcript.view").exists }
    }

    /// A picture of the screen for the Python side (`--shots`), taken while the test holds still.
    private func shot(_ name: String) {
        report("shot", ["name": name])
        pause(number("SHOT_PAUSE", 0))
    }
}
