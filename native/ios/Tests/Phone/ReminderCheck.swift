// Use the reminders page like the owner: type, allow notifications, leave LYA and wait for the ring.
// check-simulator.sh installs LYA on a new virtual iPhone first. The steps run in order.
import XCTest

final class ReminderCheck: XCTestCase {
    private let app = XCUIApplication(bundleIdentifier: "app.lya.laptop")
    private let phone = XCUIApplication(bundleIdentifier: "com.apple.springboard")

    override func setUp() { continueAfterFailure = false }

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

    private func write(_ sentence: String) {
        let box = app.textFields["new-reminder"]
        expect(box, "new reminder box")
        box.tap()
        box.typeText(sentence)
    }

    func test1RingsWhileLYAIsInTheBackground() {
        app.launch()
        expect(app.buttons["Connect with passkey"], "laptop page still opens first")
        app.tabBars.buttons["Reminders"].tap()
        write("remind me in 30 seconds to drink water")
        expect(find("drink water, Today at", in: app), "time shown before adding")
        picture("1-typing")
        app.buttons["Add"].tap()
        let allow = phone.buttons["Allow"]
        expect(allow, "iPhone asks to allow notifications", on: phone)
        allow.tap()
        expect(find("Coming up", in: app), "list")
        XCUIDevice.shared.press(.home)
        let ring = find("drink water", in: phone)
        expect(ring, "rings in the background", within: 60, on: phone)
        picture("2-ringing")
        ring.tap()
        expect(find("Waiting for you", in: app), "tap opens the reminder")
        picture("3-waiting")
        app.buttons["Done"].tap()
        XCTAssertTrue(find("Waiting for you", in: app).waitForNonExistence(timeout: 5), "Done removes it")
        XCTAssertFalse(find("drink water", in: app).exists, "Done removes it")
    }

    func test2RingsWhenLYAIsClosedAndSnoozes() {
        app.launch()
        write("remind me in 20 seconds to stretch\n")
        expect(find("stretch, Today at", in: app), "saved with the return key")
        app.terminate()
        let ring = find("stretch", in: phone)
        expect(ring, "rings when LYA is closed", within: 50, on: phone)
        ring.press(forDuration: 1.5)
        let snooze = phone.buttons["Snooze 10 minutes"]
        expect(snooze, "snooze button", on: phone)
        picture("4-snooze")
        snooze.tap()
        sleep(3)
        app.launch()
        expect(find("stretch, To", in: app), "snoozed")
        XCTAssertFalse(find("Waiting for you", in: app).exists, "Snoozed reminders wait for their new time")
    }

    func test3KeepsPrivateWordsOffTheLockScreen() {
        app.launch()
        write("remind me privately in 20 seconds to see the doctor\n")
        expect(find("see the doctor, Today at", in: app), "words are shown inside LYA")
        XCUIDevice.shared.press(.home)
        expect(find("Private reminder", in: phone), "rings without the words", within: 50, on: phone)
        XCTAssertFalse(find("doctor", in: phone).exists, "The private words were shown")
    }

    func test4KeepsRemindersAndAsksForAMissingTime() {
        app.launch()
        write("remind me tomorrow at 6 pm to call the bank\n")
        expect(find("call the bank, Tomorrow at 6 PM", in: app), "tomorrow")
        write("remind me every Monday at 9 am to send the report\n")
        expect(find("send the report, Every Monday at 9 AM", in: app), "every week")
        write("remind me to buy milk\n")
        expect(app.buttons["Save"], "asks for the time")
        picture("5-choose-time")
        app.buttons["Save"].tap()
        XCTAssertTrue(app.buttons["Save"].waitForNonExistence(timeout: 5), "The editor closes")
        write("remind me tomorrow that my pin is 4821\n")
        expect(find("Bitwarden", in: app), "secrets are refused")
        XCTAssertFalse(app.buttons["Save"].isEnabled, "A secret can't be saved")
        app.buttons["Cancel"].tap()
        app.terminate()
        app.launch()
        for words in ["call the bank, Tomorrow at 6 PM", "send the report, Every Monday at 9 AM", "buy milk, To"] {
            expect(find(words, in: app), "kept after closing")
        }
        picture("6-list")
        find("call the bank", in: app).swipeLeft()
        app.buttons["Delete"].tap()
        XCTAssertTrue(find("call the bank", in: app).waitForNonExistence(timeout: 5), "Delete removes it")
    }
}
