import XCTest

/// Ad placements, with Google's demo ads (debug builds). Needs a network; skipped without one.
final class AdsUITests: XCTestCase {
    private let deny = XCUIApplication(bundleIdentifier: "com.apple.springboard").buttons["Ask App Not to Track"]

    private func answerPrompts(_ app: XCUIApplication) {
        let cont = app.webViews.buttons["Continue"].firstMatch       // demo App ID's own message, if any
        if !deny.waitForExistence(timeout: 6), cont.exists { cont.tap() }
        if deny.waitForExistence(timeout: 4) { deny.tap() }
    }

    private func snap(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name; shot.lifetime = .keepAlways; add(shot)
    }

    /// The tracking prompt comes at launch, before any ad; then a banner sits under the home,
    /// packs and levels screens, covers no button, and leaves when a puzzle opens.
    func testPromptThenBannerOutsidePuzzles() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.resetAuthorizationStatus(for: .userTracking)
        app.launchArguments = ["-reset"]
        app.launch()
        let cont = app.webViews.buttons["Continue"].firstMatch
        if !deny.waitForExistence(timeout: 8), cont.exists { cont.tap() }
        XCTAssertTrue(deny.waitForExistence(timeout: 15), "tracking prompt did not appear at launch")
        XCTAssertFalse(app.webViews.firstMatch.exists, "an ad loaded before the prompt was answered")
        snap("prompt")
        deny.tap()

        let banner = app.webViews.firstMatch
        XCTAssertTrue(banner.waitForExistence(timeout: 30), "banner did not load")
        sleep(1); snap("home")
        let packs = app.buttons["home.packs"]
        XCTAssertTrue(packs.isHittable)
        XCTAssertLessThanOrEqual(packs.frame.maxY, banner.frame.minY, "a home button is behind the banner")
        packs.tap()
        XCTAssertTrue(app.buttons["pack.p01"].waitForExistence(timeout: 5))
        sleep(1); snap("packs")
        app.buttons["pack.p01"].tap()
        let level = app.buttons["level.p01-001"]
        XCTAssertTrue(level.waitForExistence(timeout: 5))
        XCTAssertTrue(banner.exists, "no banner on the levels screen")
        snap("levels")
        level.tap()
        XCTAssertTrue(app.buttons["hint.reveal"].waitForExistence(timeout: 5))
        sleep(1); snap("board")
        XCTAssertFalse(app.webViews.firstMatch.exists, "banner on a puzzle")
    }

    /// Solving a new level offers a rewarded ad on the level-complete card, above "next".
    func testLevelCompleteOffersRewardedBonus() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["-reset", "-screen", "level", "-level", "p01-001"]   // no -uitest: ads on
        app.launch()
        answerPrompts(app)

        let bundle = Bundle(for: Self.self)
        let url = bundle.url(forResource: "p01", withExtension: "json", subdirectory: "Packs")!
        let pack = try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [String: Any]
        let level = (pack["levels"] as! [[String: Any]]).first { $0["id"] as! String == "p01-001" }!
        let entries = level["entries"] as! [[String: Any]]

        XCTAssertTrue(app.buttons["coins.button"].waitForExistence(timeout: 10))
        app.buttons["coins.button"].tap()
        let watch = app.buttons["coins.watch"]
        guard watch.waitForExistence(timeout: 15) else { throw XCTSkip("ads not allowed (consent or network)") }
        let ready = expectation(for: NSPredicate(format: "isEnabled == true"), evaluatedWith: watch)
        guard XCTWaiter().wait(for: [ready], timeout: 25) == .completed else { throw XCTSkip("no demo ad loaded") }
        app.buttons["coins.close"].tap()

        for _ in entries {
            if app.buttons["complete.next"].exists { break }
            guard let e = entries.first(where: { app.staticTexts[$0["clue_ar"] as! String].exists }) else { break }
            for (i, letter) in (e["answer"] as! String).map(String.init).enumerated() {
                let slot = app.descendants(matching: .any)["slot.\(i)"]
                guard slot.waitForExistence(timeout: 2), slot.label == "فارغ" else { continue }
                app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH 'key.' AND label == %@ AND isEnabled == true", letter)).firstMatch.tap()
            }
            sleep(1)
        }
        let next = app.buttons["complete.next"], bonus = app.buttons["complete.bonus"]
        XCTAssertTrue(next.waitForExistence(timeout: 5))
        XCTAssertTrue(bonus.exists, "no rewarded offer on the level-complete card")
        XCTAssertTrue(next.isHittable && bonus.isHittable)
        XCTAssertGreaterThanOrEqual(next.frame.minY - bonus.frame.maxY, 8, "buttons too close: accidental taps")
        sleep(1)
        let shot = XCTAttachment(screenshot: app.screenshot()); shot.name = "level-complete"; shot.lifetime = .keepAlways
        add(shot)
    }
}
