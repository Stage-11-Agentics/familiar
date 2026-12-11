import SwiftUI
import UIKit
import XCTest

/// Item 11: many long proposals at once stay bounded and every answer stays reachable.
@MainActor
final class ProposalProbes: XCTestCase {
    private let width: CGFloat = 390
    private let screenHeight: CGFloat = 844

    private func model(_ count: Int, words: Int) -> AppModel {
        let model = AppModel(config: LaunchConfig())
        let text = Array(repeating: "a long line the agent asks to say aloud", count: words).joined(separator: ", ")
        let now = Date()
        model.proposals = (0..<count).map {
            Proposal(id: "p\($0)", agent: "gregorovich", text: text, emittedAt: now,
                     expiresAt: now.addingTimeInterval(60), answer: nil)
        }
        return model
    }

    /// The stack's own laid-out height, as the live screen gives it (the whole screen offered, top-aligned).
    private final class Measured { var height: CGFloat = 0 }
    private let measured = Measured()

    private func host(_ model: AppModel) -> UIHostingController<AnyView> {
        let box = measured
        let stack = ProposalStack(model: model)
            .onGeometryChange(for: CGFloat.self, of: { $0.size.height }) { box.height = $0 }
            .frame(maxHeight: .infinity, alignment: .top)
        let controller = UIHostingController(rootView: AnyView(stack))
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: width, height: screenHeight))
        window.rootViewController = controller
        window.makeKeyAndVisible()
        controller.view.frame = window.bounds
        controller.view.layoutIfNeeded()
        return controller
    }

    private func scrollViews(in view: UIView) -> [UIScrollView] {
        (view as? UIScrollView).map { [$0] } ?? view.subviews.flatMap(scrollViews)
    }

    private func height(_ controller: UIHostingController<AnyView>) -> CGFloat {
        RunLoop.current.run(until: Date().addingTimeInterval(0.2))
        controller.view.layoutIfNeeded()
        return measured.height
    }

    /// SwiftUI builds its accessibility tree in a hostless bundle only with automation accessibility on.
    private func enableAccessibility() throws {
        guard let lib = dlopen("/usr/lib/libAccessibility.dylib", RTLD_NOW),
              let set = dlsym(lib, "_AXSSetAutomationEnabled") else { throw XCTSkip("no libAccessibility") }
        typealias Setter = @convention(c) (Int32) -> Void
        unsafeBitCast(set, to: Setter.self)(1)
    }

    private func element(_ id: String, in root: NSObject) -> NSObject? {
        if root.responds(to: Selector(("accessibilityIdentifier"))),
           root.value(forKey: "accessibilityIdentifier") as? String == id { return root }
        var kids = (root.accessibilityElements as? [NSObject]) ?? []
        if let view = root as? UIView { kids += view.subviews }
        for kid in kids { if let found = element(id, in: kid) { return found } }
        return nil
    }

    /// Many asks of different lengths overflow the stack. Every card is in its scrolled content (its height is the sum
    /// of the cards' own heights), the newest is fully in view without scrolling, a new ask scrolls into view on
    /// arrival, and each card's Say it and feedback keys, first and last included, answer that card's own proposal.
    func testAllOverflowProposalAnswersRemainReachable() throws {
        try enableAccessibility()
        let model = AppModel(config: LaunchConfig())
        let now = Date()
        func ask(_ i: Int) -> Proposal {
            // 7 to 35 words: the server's proposals are under 40 (PROTOCOL.md `proposal`).
            let text = Array(repeating: "a line the agent asks to say", count: 1 + i % 5).joined(separator: ", ")
            return Proposal(id: "p\(i)", agent: "gregorovich", text: text, emittedAt: now,
                            expiresAt: now.addingTimeInterval(120), answer: nil)
        }
        model.proposals = (0..<12).map(ask)
        func cardHeight(_ p: Proposal) -> CGFloat {
            UIHostingController(rootView: ProposalCard(proposal: p, model: model))
                .sizeThatFits(in: CGSize(width: width, height: .greatestFiniteMagnitude)).height
        }
        func expectedContent() -> CGFloat {
            model.proposals.map(cardHeight).reduce(0, +) + 8 * CGFloat(model.proposals.count - 1)
        }
        func assertNewestInView(_ scroll: UIScrollView, _ when: String) throws {
            let content = scroll.contentSize.height
            XCTAssertEqual(content, expectedContent(), accuracy: 2, "\(when): a card is missing from the stack")
            let newest = try XCTUnwrap(model.proposals.last)
            let top = content - cardHeight(newest)
            let shown = scroll.contentOffset.y...(scroll.contentOffset.y + scroll.bounds.height)
            XCTAssertTrue(shown.contains(top + 0.5) && shown.contains(content - 0.5),
                          "\(when): the newest ask \(newest.id) (\(top)...\(content)) is not in view (\(shown))")
        }

        let controller = host(model)
        _ = height(controller)
        let scroll = try XCTUnwrap(scrollViews(in: controller.view).first { $0.contentSize.height > $0.bounds.height + 1 },
                                   "the overflow must scroll")
        XCTAssertLessThanOrEqual(scroll.bounds.height, ProposalStack.maxHeight + 1)
        try assertNewestInView(scroll, "at first")

        scroll.setContentOffset(.zero, animated: false)                 // he scrolled back to the oldest
        model.proposals.append(ask(12))
        RunLoop.current.run(until: Date().addingTimeInterval(0.8))
        controller.view.layoutIfNeeded()
        try assertNewestInView(scroll, "after a new ask")

        // Each card's keys answer its own proposal, by identifier: the first and the last; Say it and a feedback item.
        for (id, button) in [("p0", "accept"), ("p12", "feedback.miss"), ("p11", "accept")] {
            let proposal = try XCTUnwrap(model.proposals.first { $0.id == id })
            let card = UIHostingController(rootView: ProposalCard(proposal: proposal, model: model))
            let window = UIWindow(frame: CGRect(x: 0, y: 0, width: width, height: screenHeight))
            window.rootViewController = card
            window.makeKeyAndVisible()
            card.view.layoutIfNeeded()
            RunLoop.current.run(until: Date().addingTimeInterval(0.3))
            let name = button == "accept" ? "proposal.\(id).accept" : "feedback.\(id).miss"
            if button != "accept" {
                // w6: a reason shows once its side is chosen.
                let side = try XCTUnwrap(element("feedback.\(id).dislike", in: card.view), "no feedback.\(id).dislike")
                XCTAssertTrue(side.accessibilityActivate(), "feedback.\(id).dislike did not activate")
                RunLoop.current.run(until: Date().addingTimeInterval(0.3))
                card.view.layoutIfNeeded()
            }
            let target = try XCTUnwrap(element(name, in: card.view), "no \(name)")
            XCTAssertTrue(target.accessibilityActivate(), "\(name) did not activate")
            RunLoop.current.run(until: Date().addingTimeInterval(0.1))
            if button == "accept" {
                XCTAssertEqual(model.proposals.first { $0.id == id }?.answer, true, "proposal.\(id).accept missed \(id)")
            } else {
                XCTAssertEqual(model.feedback[id], .miss, "feedback.\(id).miss missed \(id)")
            }
            window.isHidden = true
        }
        XCTAssertTrue(model.proposals.filter { !["p0", "p11"].contains($0.id) }.allSatisfy { $0.answer == nil },
                      "a Say it answered another proposal")
        XCTAssertEqual(Set(model.feedback.keys), ["p12"], "a feedback key answered another proposal")
    }

    func testManyLongProposalsStayBoundedAndScroll() {
        let controller = host(model(12, words: 12))
        controller.view.layoutIfNeeded()
        XCTAssertLessThanOrEqual(height(controller), ProposalStack.maxHeight + 40, "the stack must stay bounded")
        XCTAssertLessThan(height(controller), screenHeight / 2)
        let scrolls = scrollViews(in: controller.view).filter { $0.contentSize.height > $0.bounds.height + 1 }
        XCTAssertFalse(scrolls.isEmpty, "the overflow must be reachable by scrolling")
    }

    func testFewProposalsKeepTheirNaturalHeightWithoutScrolling() {
        let controller = host(model(1, words: 1))
        controller.view.layoutIfNeeded()
        XCTAssertLessThan(height(controller), 260)
        XCTAssertTrue(scrollViews(in: controller.view).allSatisfy { $0.contentSize.height <= $0.bounds.height + 1 })
    }
}
