// Read the same sentences as the laptop's reminders. Leaving a time empty is allowed. A different time is not.
// Usage: phrases SENTENCES.txt...
import Foundation

var calendar = Calendar(identifier: .gregorian)
calendar.locale = Locale(identifier: "en_US")
calendar.timeZone = TimeZone(identifier: "Asia/Kolkata")!
var now = calendar.date(from: DateComponents(year: 2026, month: 12, day: 23, hour: 14))!
if let other = ProcessInfo.processInfo.environment["NOW"].flatMap(Double.init) { now = Date(timeIntervalSince1970: other) }
var right = 0, empty = 0, wrong = 0

for path in CommandLine.arguments.dropFirst() {
    for line in try String(contentsOfFile: path, encoding: .utf8).split(separator: "\n") where !line.hasPrefix("#") {
        let sides = line.components(separatedBy: " => ")
        guard sides.count == 2, sides[1] != "chat" else { continue }  // The app has no chat. Everything typed is a reminder.
        let phrase = Phrase(sides[0], now: now, calendar: calendar)
        let time = phrase.due.map { phrase.repeats.say($0, now: now, calendar: calendar) } ?? "ask"
        let got = "\(time) | \(phrase.text)"
        if got == sides[1] {
            right += 1
        } else if time == "ask" {
            empty += 1
            print("? \(sides[0])\n    wanted \(sides[1])\n    got    \(got)")
        } else {
            wrong += 1
            print("X \(sides[0])\n    wanted \(sides[1])\n    got    \(got)")
        }
    }
}

// Repeating alerts, checked from 23 December 2026 at 2 PM.
func rings(_ repeats: Repeats, _ month: Int, _ day: Int, from start: (Int, Int, Int) = (2026, 12, 23), count: Int = 3) -> String {
    let due = calendar.date(from: DateComponents(year: 2027, month: month, day: day, hour: 9, minute: 30))!
    var last = calendar.date(from: DateComponents(year: start.0, month: start.1, day: start.2, hour: 14))!
    return (0..<count).map { _ in
        last = repeats.next(due, after: last, calendar: calendar)!
        let part = calendar.dateComponents([.day, .month, .hour, .minute], from: last)
        return "\(part.day!)/\(part.month!)\(part.hour == 9 && part.minute == 30 ? "" : " at the wrong time")"
    }.joined(separator: " ")
}
for (got, wanted) in [
    (rings(.daily, 1, 1), "24/12 25/12 26/12"), (rings(.weekdays, 1, 1), "24/12 25/12 28/12"),
    (rings(.weekends, 1, 1), "26/12 27/12 2/1"), (rings(.weekly, 1, 4), "28/12 4/1 11/1"),
    (rings(.monthly, 1, 5), "5/1 5/2 5/3"), (rings(.monthly, 1, 31, count: 5), "31/12 31/1 28/2 31/3 30/4"),
    (rings(.monthly, 1, 30, from: (2028, 1, 31)), "28/2 30/3 30/4"), (rings(.yearly, 3, 14), "14/3 14/3 14/3")
] where got != wanted {
    wrong += 1
    print("X repeats: wanted \(wanted), got \(got)")
}
for (text, secret) in [("call the bank", false), ("my pin is 4821", true), ("password hunter2", true), ("pay 4111 1111 1111 1111", true),
                       ("buy a pin board", false), ("change my password", false)] where Phrase(text).secret != secret {
    wrong += 1
    print("X secret: \(text)")
}
print("\(right) right, \(empty) left for the owner to choose, \(wrong) wrong")
exit(wrong == 0 && right > 0 ? 0 : 1)
