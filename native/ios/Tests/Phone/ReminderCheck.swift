// Use the reminders page like the owner: type, allow notifications, leave LYA and wait for the ring.
// check-simulator.sh installs LYA on a new virtual iPhone first.
import XCTest

final class ReminderCheck: XCTestCase {
    private let app = XCUIApplication(bundleIdentifier: "app.lya.laptop")
    private let phone = XCUIApplication(bundleIdentifier: "com.apple.springboard")

    private static var warm = false
    // GitHub's virtual iPhone can freeze for a minute when a message appears, and the wait includes that minute.
    private let ringing: TimeInterval = 180

    override func setUp() {
        continueAfterFailure = false
        guard !Self.warm else { return }
        Self.warm = true
        let options = XCTExpectedFailure.Options()
        options.isStrict = false
        XCTExpectFailure("The first opening on a new virtual iPhone can take longer than the test tool waits.", options: options) { app.launch() }
    }

    private func find(_ words: String, in place: XCUIApplication) -> XCUIElement {
        place.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS[c] %@", words)).firstMatch
    }

    private func expect(_ element: XCUIElement, _ what: String, within seconds: TimeInterval = 10, on place: XCUIApplication? = nil) {
        if element.waitForExistence(timeout: seconds) { return print("CHECK \(what): \(element.label)") }
        picture("failed")
        print((place ?? app).debugDescription)
        XCTFail("Missing: \(what)")
    }

    private func picture(_ name: String) {
        guard let folder = ProcessInfo.processInfo.environment["PICTURES"] else { return }
        try? XCUIScreen.main.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: "\(folder)/\(name).png"))
    }

    private func openReminders() {
        app.launch()
        let page = app.tabBars.buttons["Reminders"]
        expect(page, "reminders page button", within: 30)
        page.tap()
        let left = app.buttons.matching(identifier: "Done").firstMatch  // A failed test can leave its reminder behind.
        while left.waitForExistence(timeout: 2) {
            print("CHECK cleared a reminder from an earlier test")
            left.tap()
        }
    }

    /// iPhone asks once, after the first reminder.
    private func allow() {
        let allow = phone.buttons["Allow"]
        if allow.waitForExistence(timeout: 5) {
            print("CHECK iPhone asked to allow notifications")
            allow.tap()
        }
    }

    private func finish(_ words: String) {
        XCTAssertFalse(app.keyboards.firstMatch.exists, "The keyboard covers the list")
        app.buttons["Done"].tap()
        XCTAssertTrue(find(words, in: app).waitForNonExistence(timeout: 5), "Done removes it")
        XCTAssertFalse(find("Waiting for you", in: app).exists, "Done removes it")
    }

    private func write(_ sentence: String) {
        let box = app.textFields["new-reminder"]
        expect(box, "new reminder box")
        box.tap()
        box.typeText(sentence)
    }

    func test1RingsWhileLYAIsInTheBackground() {
        app.launch()
        expect(app.buttons["Connect with passkey"], "laptop page opens first", within: 30)
        openReminders()
        write("remind me in 30 seconds to drink water")
        expect(find("drink water, Today at", in: app), "time shown before adding")
        picture("1-typing")
        app.buttons["Add"].tap()
        allow()
        expect(find("Coming up", in: app), "list")
        XCUIDevice.shared.press(.home)
        let ring = find("drink water", in: phone)
        expect(ring, "rings in the background", within: ringing, on: phone)
        picture("2-ringing")
        ring.tap()
        expect(find("Waiting for you", in: app), "tap opens the reminder")
        picture("3-waiting")
        finish("drink water")
    }

    func test2RingsWhenLYAIsClosedAndSnoozes() {
        let snooze = phone.buttons["Snooze 10 minutes"]
        for _ in 1...3 {
            openReminders()
            write("remind me in 25 seconds to stretch\n")
            allow()
            expect(find("stretch, Today at", in: app), "saved with the return key")
            app.terminate()
            let ring = find("stretch", in: phone)
            expect(ring, "rings when LYA is closed", within: ringing, on: phone)
            ring.press(forDuration: 3)
            // On a slow virtual iPhone the press can count as a tap, which opens LYA. Only then try again.
            if snooze.waitForExistence(timeout: 20) || app.state != .runningForeground { break }
            print("CHECK the press counted as a tap and opened LYA")
        }
        expect(snooze, "snooze button", on: phone)
        picture("4-snooze")
        snooze.tap()
        // iPhone starts LYA without showing it. Opening LYA must not cut that short, so do not use launch() here.
        print("CHECK LYA runs in the background after Snooze: \(app.wait(for: .runningBackground, timeout: 30))")
        sleep(5)
        app.activate()
        let row = find("stretch, To", in: app)
        expect(row, "snoozed")
        picture("5-snoozed")
        let clock = DateFormatter()
        clock.locale = Locale(identifier: "en_US_POSIX")
        clock.dateFormat = "h:mm a"
        let times = [-2, -1, 0].map { clock.string(from: .now.addingTimeInterval(600 + $0 * 60)).replacingOccurrences(of: ":00", with: "") }  // It was pressed a moment ago.
        XCTAssertTrue(times.contains { row.label.contains($0) }, "\(row.label) should be about \(times)")
        XCTAssertFalse(find("Waiting for you", in: app).exists, "Snoozed reminders wait for their new time")
    }

    func test3KeepsPrivateWordsOffTheLockScreen() {
        openReminders()
        write("remind me privately in 25 seconds to see the doctor\n")
        allow()
        expect(find("see the doctor, Today at", in: app), "words are shown inside LYA")
        XCUIDevice.shared.press(.home)
        expect(find("Private reminder", in: phone), "rings without the words", within: ringing, on: phone)
        XCTAssertFalse(find("doctor", in: phone).exists, "The private words were shown")
        app.activate()
        expect(find("Waiting for you", in: app), "waits inside LYA")
        finish("see the doctor")
    }

    func test4KeepsRemindersAndAsksForAMissingTime() {
        openReminders()
        write("remind me tomorrow at 6 pm to call the bank\n")
        allow()
        expect(find("call the bank, Tomorrow at 6 PM", in: app), "tomorrow")
        write("remind me every Monday at 9 am to send the report\n")
        expect(find("send the report, Every Monday at 9 AM", in: app), "every week")
        write("remind me to buy milk\n")
        expect(app.buttons["Save"], "asks for the time")
        picture("6-choose-time")
        app.buttons["Save"].tap()
        XCTAssertTrue(app.buttons["Save"].waitForNonExistence(timeout: 5), "The editor closes")
        write("remind me tomorrow that my pin is 4821\n")
        expect(find("Bitwarden", in: app), "secrets are refused")
        XCTAssertFalse(app.buttons["Save"].isEnabled, "A secret can't be saved")
        app.buttons["Cancel"].tap()
        app.terminate()
        app.launch()  // LYA opens on the page used last.
        for words in ["call the bank, Tomorrow at 6 PM", "send the report, Every Monday at 9 AM", "buy milk, To"] {
            expect(find(words, in: app), "kept after closing")
        }
        picture("7-list")
        find("call the bank", in: app).swipeLeft()
        app.buttons["Delete"].tap()
        XCTAssertTrue(find("call the bank", in: app).waitForNonExistence(timeout: 5), "Delete removes it")
    }
}
