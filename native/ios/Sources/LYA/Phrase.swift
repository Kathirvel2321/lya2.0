import Foundation

enum Repeats: String, Codable, CaseIterable, Identifiable {
    case never, daily, weekdays, weekends, weekly, monthly, yearly
    var id: Self { self }
}

/// Reads "remind me tomorrow at 6 PM to call the bank" with fixed rules, like skills/when.py on the laptop.
/// A time is used only when every word of it is understood. Otherwise it stays empty and the owner picks one.
struct Phrase: Equatable {
    var text: String
    var due: Date?  // For a repeating reminder, the date and time it follows. Repeats.next gives the next ring.
    var repeats = Repeats.never
    var hidden = false

    /// Passwords, keys and card numbers belong in Bitwarden, not in a reminder. The laptop uses the same rule.
    var secret: Bool {
        text.contains(#/\b(?:sk-|nvapi-|gsk_|ghp_|github_pat_)\S+|(?:\d[ -]?){12,}|\b(?:pass ?word|pass ?code|passphrase|pin|otp|cvv|api key|code)(?: number)?(?: is|:| to)? \S*\d/#
            .ignoresCase())
    }

    init(_ input: String, now: Date = .now, calendar: Calendar = .current) {
        var said = input.replacing("’", with: "'").split(whereSeparator: \.isWhitespace).joined(separator: " ")
        // "Thanks LYA" and ", buddy" speak to LYA. The name in "back up LYA" belongs to the reminder.
        said = said.replacing(#/(?:[, ]+(?:please|thanks|thank you|okay|ok)(?:[, ]+(?:buddy|lya))?|, ?(?:buddy|lya))*[ .!?,]*$/#.ignoresCase(), with: "")
        let polite = #/^(?:(?:hey )?(?:lya|laya|leya|liya|buddy)[, ]+)?(?:please )?(?:(?:can|could|would) you )?(?:please )?(?:i (?:want|need) you to |don't forget to )?/#
        said.trimPrefix(polite.ignoresCase())
        var spare = "", morning = false, timer = false
        if let match = said.prefixMatch(of: #/remind me\b(?<privately>,? privately\b)?[,:]?/#.ignoresCase()) {
            hidden = match.output.privately != nil
            said.removeSubrange(match.range)
        } else if let match = said.prefixMatch(of: #/(?:(?:set|start|create|add|make)(?: up)?(?: me)?|i (?:want|need))(?: an?| the| my)?(?: new)?(?<early> [^,]{1,30}?)? (?<kind>reminder|alarm|timer)\b:?/#.ignoresCase()) {
            let kind = match.output.kind.lowercased(), early = match.output.early.map(String.init) ?? ""
            spare = kind == "reminder" ? "" : "your \(kind)"
            timer = kind == "timer" || early.contains(#/minute|hour|second/#.ignoresCase())
            said.removeSubrange(match.range)
            said = early + said
        } else if let match = said.prefixMatch(of: #/wake me(?: up)?\b/#.ignoresCase()) {
            (spare, morning) = ("wake up", true)
            said.removeSubrange(match.range)
        }
        said = said.trimmingCharacters(in: .whitespaces)
        let rest = said.replacing(#/^for /#.ignoresCase(), with: "")
        if timer, let words = TimeWords("in " + rest.replacing("-", with: " ")) {
            (text, due) = (spare, words.settle(now, calendar)?.due)
            return
        }
        let (when, what) = Self.split(rest)
        text = what.isEmpty ? spare : what
        guard var when else { return }
        if morning, when.clock?.half == nil, when.period == nil, when.length == nil { when.part = "morning" }
        guard let found = when.settle(now, calendar) else { return }
        (due, repeats) = found
    }

    /// Separate the time from the words. The time may come first, last or partly in both places.
    private static func split(_ said: String) -> (TimeWords?, String) {
        let words = said.split(separator: " ").map(String.init)
        func join(_ part: some Collection<String>) -> String { part.joined(separator: " ") }
        func body(_ part: some Collection<String>) -> String {
            join(part).trimmingCharacters(in: CharacterSet(charactersIn: " ,.:;-"))
                .replacing(#/^(?:to|that|about|for|of|saying|and)\b[ ,:]*/#.ignoresCase(), with: "", maxReplacements: 1)
        }
        func afterTo(_ part: some Collection<String>) -> String {
            let list = Array(part)
            return body(list.firstIndex { $0.lowercased() == "to" }.map { list[$0...] } ?? list[...])
        }
        let first = stride(from: min(10, words.count), to: 0, by: -1).first { TimeWords(join(words.prefix($0))) != nil } ?? 0
        let lead = join(words.prefix(first)), left = words.dropFirst(first)
        let start = first > 0 ? TimeWords(lead) : nil
        // "At 6 and 8" and "every Monday and Friday" are more than one time.
        if first > 0, let next = left.first?.lowercased(), ["and", "or", "till", "until"].contains(next) {
            let more = Array(left.dropFirst())
            let count = stride(from: min(10, more.count), to: 0, by: -1).first {
                TimeWords(join(more.prefix($0))) != nil || TimeWords("at " + join(more.prefix($0))) != nil
            }
            if let count { return (nil, body(more.dropFirst(count))) }
        }
        if let start, start.hasClock || start.length != nil { return (start, body(left)) }
        for count in stride(from: min(10, left.count), to: 0, by: -1) {
            let before = Array(left.dropLast(count))
            let ending = join(left.suffix(count))
            // The ending must be a time by itself, or "tonight to read chapter 5" would ring at 5.
            guard TimeWords(ending) != nil, let whole = TimeWords("\(lead) \(ending)"), start == nil || whole.hasClock else { continue }
            let previous = before.last?.lowercased().trimmingCharacters(in: .punctuationCharacters) ?? ""
            if joining.contains(previous) { continue }  // "Book a table for Friday" keeps its Friday.
            if !whole.hasDay, join(before).contains(otherDay) { break }  // "Tomorrow's meeting at 9" could mean another day.
            if event(join(before)) { break }
            return (whole, body(before))
        }
        // "Next month to renew the domain": the time is unknown, but it is not part of the words.
        if start == nil, event(join(left)) || ["next", "this", "every", "each", "at", "on", "in", "by", "later", "soon"]
            .contains(left.first?.lowercased() ?? "") { return (nil, afterTo(left)) }
        return (start, body(left))
    }

    private static func event(_ text: String) -> Bool {
        text.prefixMatch(of: #/(?:when|if|once|whenever|after|before|while|as soon as|until)\b/#.ignoresCase()) != nil
    }

    private static let joining: Set<String> = [
        "for", "the", "of", "on", "at", "by", "in", "to", "with", "from", "before", "after", "until", "till", "a", "an", "my", "our",
        "your", "and", "or", "about", "this", "next", "last", "every", "since", "than", "is", "are", "was", "be"
    ]
    private static var otherDay: Regex<Substring> {
        #/\b(?:today|tonight|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:next|this) (?:week|weekend|month|year)|every (?:day|week|month|year|morning|evening|night)|\d{1,2}\/\d{1,2})\b/#
            .ignoresCase().wordBoundaryKind(.simple)  // So "Friday's" contains "Friday".
    }
}

/// The parts of a phrase that is only about time, or nil when any word is not understood.
struct TimeWords {
    enum Day { case ahead(Int), weekday(Int, next: Bool), monthDay(Int), date(Int, month: Int, year: Int?) }

    private(set) var length: TimeInterval?
    private(set) var wholeDays = false
    private(set) var day: Day?
    private(set) var clock: (hour: Int, minute: Int, half: String?)?
    var part: String?                    // "In the evening".
    private var hint: String?            // The evening in "this evening" or "every evening".
    private(set) var repeats = Repeats.never
    private(set) var unsupported = false  // "Every 2 hours" is understood, but iPhone reminders cannot do it.

    var period: String? { hint == "tonight" ? "night" : part ?? hint }
    var hasClock: Bool { clock != nil }
    var hasDay: Bool { day != nil || repeats != .never || length != nil || unsupported }

    private static let rules: [(inout TimeWords) -> Bool] = [
        { $0.duration() }, { $0.repeating() }, { $0.namedDay() }, { $0.date() }, { $0.time() }, { $0.partOfDay() }
    ]
    private var words: [String]
    private var at = 0

    init?(_ text: String) {
        let plain = text.lowercased().replacing(#/(^|\d| )([ap])\.? ?m\b\.?/#.wordBoundaryKind(.simple)) { "\($0.output.1) \($0.output.2)m" }
            .replacing(#/o' ?clock/#, with: "oclock").replacing(#/\b(?:tmrw|tmr|tomorow|tommorow|tommorrow)\b/#, with: "tomorrow")
            .replacing("-", with: " ")
        words = plain.split(separator: " ").map { $0.trimmingCharacters(in: CharacterSet(charactersIn: ",.!?:;")) }.filter { !$0.isEmpty }
        guard !words.isEmpty else { return nil }
        while at < words.count {
            let start = at
            for rule in Self.rules {
                if rule(&self) { break }
                at = start
            }
            if at == start { return nil }
        }
    }

    private mutating func take(_ options: String...) -> String? {
        for option in options.sorted(by: { $0.count > $1.count }) {
            let wanted = option.split(separator: " ").map(String.init)
            if words[at...].starts(with: wanted) { at += wanted.count; return option }
        }
        return nil
    }

    private static let units = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
                                "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
    private static let tens = ["twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90]
    private static let ordinals = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh",
                                   "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth", "eighteenth", "nineteenth"]
    private static let days = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]
    private static let months = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
                                 "november", "december"]
    private static let parts = ["morning": 9, "afternoon": 14, "evening": 18, "night": 21]

    private mutating func number() -> Int? {
        guard at < words.count else { return nil }
        let word = words[at]
        if let value = Int(word), word.count < 4, value >= 0 { at += 1; return value }
        if let value = Self.units.firstIndex(of: word) { at += 1; return value }
        guard let ten = Self.tens[word] else { return nil }
        at += 1
        if at < words.count, let one = Self.units.firstIndex(of: words[at]), (1...9).contains(one) { at += 1; return ten + one }
        return ten
    }

    private mutating func unit() -> Double? {
        guard at < words.count else { return nil }
        let sizes = ["second": 1.0, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600, "day": 86400, "week": 604800]
        let word = words[at].hasSuffix("s") ? String(words[at].dropLast()) : words[at]
        guard let size = sizes[word] else { return nil }
        at += 1
        return size
    }

    private mutating func duration() -> Bool {
        let lead = take("in", "after") != nil
        var amount: Double
        if take("half an", "half a", "half") != nil { amount = 0.5 }
        else if take("a couple of") != nil { amount = 2 }
        else if take("a", "an") != nil { amount = 1 }
        else if at < words.count, words[at].contains("."), let value = Double(words[at]) { amount = value; at += 1 }
        else if let value = number() { amount = Double(value) }
        else { return false }
        if take("and a half") != nil { amount += 0.5 }
        guard let size = unit() else { return false }
        var total = amount * size
        let end = at
        if take("and a half") != nil { total += size / 2 }
        else if take("and") != nil {
            if let more = number(), unit() == 60 { total += Double(more) * 60 } else { at = end }
        }
        guard take("from now") != nil || lead, length == nil, total > 0 else { return false }
        (length, wholeDays) = (total, size >= 86400)
        return true
    }

    private mutating func repeating() -> Bool {
        guard repeats == .never, !unsupported else { return false }
        if take("daily", "every day", "everyday", "each day", "every single day") != nil { repeats = .daily; return true }
        if take("weekdays", "on weekdays", "every weekday", "each weekday") != nil { repeats = .weekdays; return true }
        if take("weekly", "every week") != nil { repeats = .weekly; return true }
        if take("monthly", "every month", "of every month", "each month", "of each month") != nil { repeats = .monthly; return true }
        if take("yearly", "every year", "each year") != nil { repeats = .yearly; return true }
        if take("weekends", "on weekends", "every weekend", "each weekend") != nil { repeats = .weekends; return true }
        if take("hourly", "fortnightly") != nil { unsupported = true; return true }
        let start = at
        if take("every", "each") != nil, at < words.count {
            if Self.parts[words[at]] != nil { (repeats, hint) = (.daily, words[at]); at += 1; return true }
            if day == nil, let index = Self.days.firstIndex(of: words[at]) {
                (repeats, day) = (.weekly, .weekday(index + 1, next: false)); at += 1; return true
            }
            if take("other", "few", "half an", "half", "second", "third") == nil { _ = number() }
            if unit() != nil || take("month", "months", "year", "years") != nil { unsupported = true; return true }
            if at < words.count, Self.days.contains(words[at]) { unsupported = true; at += 1; return true }
        }
        at = start
        if take("on") != nil, at < words.count, day == nil, words[at].hasSuffix("s"),
           let index = Self.days.firstIndex(of: String(words[at].dropLast())) {
            (repeats, day) = (.weekly, .weekday(index + 1, next: false)); at += 1; return true
        }
        return false
    }

    private mutating func namedDay() -> Bool {
        guard day == nil else { return false }
        if take("today") != nil { day = .ahead(0); return true }
        if take("tonight") != nil { (day, hint) = (.ahead(0), "tonight"); return true }
        if take("this") != nil {
            if at < words.count, Self.parts[words[at]] != nil { (day, hint) = (.ahead(0), words[at]); at += 1; return true }
            at -= 1
        }
        _ = take("on")
        if take("the day after tomorrow", "day after tomorrow") != nil { day = .ahead(2); return true }
        if take("tomorrow") != nil { day = .ahead(1); return true }
        _ = take("by", "this coming", "the coming", "coming", "this")
        let next = take("next") != nil
        guard at < words.count, let index = Self.days.firstIndex(of: words[at]) else { return false }
        day = .weekday(index + 1, next: next)
        at += 1
        return true
    }

    private mutating func dayNumber() -> (Int, ordinal: Bool)? {
        guard at < words.count else { return nil }
        let word = words[at]
        if let match = word.wholeMatch(of: #/(\d{1,2})(st|nd|rd|th)?/#), let value = Int(match.output.1), (1...31).contains(value) {
            at += 1
            return (value, match.output.2 != nil)
        }
        if let index = Self.ordinals.firstIndex(of: word) { at += 1; return (index + 1, true) }
        if word == "twentieth" || word == "thirtieth" { at += 1; return (word == "twentieth" ? 20 : 30, true) }
        if let ten = Self.tens[word], ten < 40, at + 1 < words.count, let one = Self.ordinals.firstIndex(of: words[at + 1]), one < 9,
           ten + one + 1 <= 31 { at += 2; return (ten + one + 1, true) }
        return nil
    }

    private mutating func month() -> Int? {
        guard at < words.count, words[at].count >= 3 else { return nil }
        let word = words[at] == "sept" ? "sep" : words[at]
        guard let index = Self.months.firstIndex(where: { $0 == word || $0.prefix(3) == word }) else { return nil }
        at += 1
        return index + 1
    }

    private mutating func year() -> Int? {
        guard at < words.count, words[at].wholeMatch(of: #/20\d\d/#) != nil, let value = Int(words[at]) else { return nil }
        at += 1
        return value
    }

    private mutating func date() -> Bool {
        guard day == nil else { return false }
        _ = take("on", "by")
        let the = take("the") != nil
        if at < words.count, let match = words[at].wholeMatch(of: #/(\d{1,2})\/(\d{1,2})(?:\/(20\d\d))?/#),
           let number = Int(match.output.1), let month = Int(match.output.2) {
            day = .date(number, month: month, year: match.output.3.flatMap { Int($0) })
            at += 1
            return true
        }
        if let month = month() {
            _ = take("the")
            guard let (number, _) = dayNumber() else { return false }
            day = .date(number, month: month, year: year())
            return true
        }
        guard let (number, ordinal) = dayNumber() else { return false }
        let end = at
        _ = take("of")
        if let month = month() { day = .date(number, month: month, year: year()); return true }
        at = end
        guard the, ordinal else { return false }
        day = .monthDay(number)
        return true
    }

    private mutating func half() -> String? { take("am", "pm") }

    private mutating func time() -> Bool {
        guard clock == nil else { return false }
        var said = false
        while take("at", "by", "around", "about", "exactly") != nil { said = true }
        let start = at
        _ = take("12", "twelve")
        if let name = take("noon", "midday", "midnight") {
            clock = name == "midnight" ? (0, 0, "am") : (12, 0, "pm")
            return true
        }
        at = start
        var minutes = take("half") != nil ? 30 : take("a quarter", "quarter") != nil ? 15 : nil
        if minutes == nil { minutes = number(); _ = take("minutes", "minute") }
        if let minutes, (1...59).contains(minutes), let side = take("past", "to"), let hour = number(), (1...12).contains(hour) {
            let later = side == "past", half = half()
            clock = later ? (hour, minutes, half) : (hour == 1 ? 12 : hour - 1, 60 - minutes, half)
            if !later, hour == 12, let half { clock?.half = half == "am" ? "pm" : "am" }  // "Quarter to 12 PM" is the morning.
            return true
        }
        at = start
        guard at < words.count else { return false }
        var hour: Int, minute = 0
        if let match = words[at].wholeMatch(of: #/(\d{1,2})[:.]([0-5]\d)/#), let first = Int(match.output.1), let second = Int(match.output.2) {
            (hour, minute, said) = (first, second, true)
            at += 1
        } else {
            guard let value = number() else { return false }
            hour = value
            let end = at
            if take("oh") != nil, let value = number(), value < 10 { (minute, said) = (value, true) }
            else {
                at = end
                if let value = number(), (10...59).contains(value) { (minute, said) = (value, true) } else { at = end }
            }
        }
        let half = half()
        if half != nil || take("oclock") != nil || period != nil { said = true }
        _ = take("sharp")
        guard said, hour <= 23, half == nil || (1...12).contains(hour) else { return false }
        clock = (hour, minute, half)
        return true
    }

    private mutating func partOfDay() -> Bool {
        guard part == nil else { return false }
        let lead = take("in the", "at", "early in the") != nil
        if !lead { _ = take("early") }
        guard at < words.count, Self.parts[words[at]] != nil else { return false }
        part = words[at]
        at += 1
        return lead || at > 1 && (hasDay || hasClock) || at < words.count && Int(words[at].prefix(1)) != nil
    }

    // MARK: Choosing the moment

    /// The hours a clock time may mean, the likely one first. A shift of one day is used for "tonight at 12".
    private func hours(_ clock: (hour: Int, minute: Int, half: String?)) -> [(shift: Int, hour: Int)] {
        let hour = clock.hour
        if let half = clock.half { return [(0, hour % 12 + (half == "pm" ? 12 : 0))] }
        if hour == 0 || hour > 12 { return [(0, hour)] }
        switch period {
        case "morning": return [(0, hour % 12)]
        case "night" where hour == 12 || hour < 5: return [(1, hour % 12)]
        case .some: return [(0, hour % 12 + 12)]
        case nil: return (7...11).contains(hour) ? [(0, hour), (0, hour + 12)] : [(0, hour % 12 + 12), (0, hour % 12)]
        }
    }

    private func named(_ today: Date, _ calendar: Calendar) -> Date? {
        switch day {
        case nil: return nil
        case .ahead(let days): return calendar.date(byAdding: .day, value: days, to: today)
        case .weekday(let wanted, let next):
            let mondayFirst = { (weekday: Int) in (weekday + 5) % 7 }
            let current = mondayFirst(calendar.component(.weekday, from: today))
            var ahead = (mondayFirst(wanted) - current + 7) % 7
            if next {  // The one in next week, but never tomorrow: people would say "tomorrow".
                ahead = 7 - current + mondayFirst(wanted)
                if ahead == 1 { ahead += 7 }
            }
            return calendar.date(byAdding: .day, value: ahead, to: today)
        case .monthDay(let number):
            return (0..<366).lazy.compactMap { calendar.date(byAdding: .day, value: $0, to: today) }
                .first { calendar.component(.day, from: $0) == number }
        case .date(let number, let month, let year):
            let current = calendar.component(.year, from: today)
            return (year.map { [$0] } ?? [current, current + 1]).lazy.compactMap { year in
                let found = calendar.date(from: DateComponents(year: year, month: month, day: number))
                return found.flatMap { calendar.component(.month, from: $0) == month && $0 >= today ? $0 : nil }
            }.first
        }
    }

    /// The next moment these words mean, or nil when they are incomplete, already past or not supported.
    func settle(_ now: Date, _ calendar: Calendar) -> (due: Date, repeats: Repeats)? {
        guard !unsupported else { return nil }
        let today = calendar.startOfDay(for: now)
        func moment(_ date: Date, _ choice: (shift: Int, hour: Int), _ minute: Int) -> Date? {
            calendar.date(byAdding: .day, value: choice.shift, to: date)
                .flatMap { calendar.date(bySettingHour: choice.hour, minute: minute, second: 0, of: $0) }
        }
        var day = named(today, calendar)
        if self.day != nil, day == nil { return nil }
        if let length {
            guard self.day == nil, repeats == .never else { return nil }
            guard hasClock || period != nil else { return (now.addingTimeInterval(length), .never) }
            guard wholeDays else { return nil }
            day = calendar.startOfDay(for: now.addingTimeInterval(length))
        }
        let start = period.flatMap { Self.parts[$0] }
        if repeats != .never {
            let monthly = repeats == .monthly || repeats == .yearly
            if clock == nil, start == nil, !monthly { return nil }
            if day == nil, monthly || repeats == .weekly { return nil }
            if day != nil, repeats == .daily || repeats == .weekdays || repeats == .weekends { return nil }
            let hour = clock.map { hours($0)[0].hour } ?? start ?? 9
            return moment(day ?? today, (0, hour), clock?.minute ?? 0).map { ($0, repeats) }
        }
        guard let clock else {
            guard start != nil || day != today else { return nil }
            guard start != nil || day != nil, let due = moment(day ?? today, (0, start ?? 9), 0) else { return nil }
            if due > now { return (due, .never) }
            if case .weekday = self.day { return moment(today, (7, start ?? 9), 0).map { ($0, .never) } }
            return self.day == nil ? moment(today, (1, start ?? 9), 0).map { ($0, .never) } : nil
        }
        let choices = hours(clock)
        if day == nil || day == today {
            let midnight = clock.minute == 0 && (clock.hour == 0 || clock.hour == 12 && clock.half == "am")
            let later = day == nil || midnight ? choices.map { (shift: 1, hour: $0.hour) } : []
            let sure = choices.count == 1
            // "At 2" in the evening means tomorrow afternoon, not the middle of the night.
            let due = (choices + later).compactMap { moment(today, $0, clock.minute) }.sorted()
                .first { $0 > now && (sure || calendar.component(.hour, from: $0) >= 5) }
            if let due { return (due, .never) }
            guard case .weekday = self.day else { return nil }
            day = calendar.date(byAdding: .day, value: 7, to: today)
        }
        guard let day, let due = moment(day, choices[0], clock.minute), due > now else { return nil }
        return (due, .never)
    }
}

extension Repeats {
    /// The dates an iPhone alert waits for. The 31st means the last day of a shorter month, as on the laptop.
    func dates(_ due: Date, _ calendar: Calendar = .current) -> [DateComponents] {
        let all = calendar.dateComponents([.year, .month, .day, .weekday, .hour, .minute, .second], from: due)
        let time = DateComponents(hour: all.hour, minute: all.minute)
        func on(_ weekdays: [Int]) -> [DateComponents] { weekdays.map { var date = time; date.weekday = $0; return date } }
        func on(_ day: Int, _ month: Int?) -> DateComponents {
            let last = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
            var date = time
            (date.month, date.day) = (month, month.map { min(day, last[$0 - 1]) } ?? day)
            return date
        }
        let day = all.day ?? 1
        switch self {
        case .never:
            return [DateComponents(year: all.year, month: all.month, day: day, hour: all.hour, minute: all.minute, second: all.second)]
        case .daily: return [time]
        case .weekdays: return on(Array(2...6))
        case .weekends: return on([7, 1])
        case .weekly: return on([all.weekday ?? 1])
        case .monthly: return day > 28 ? (1...12).map { on(day, $0) } : [on(day, nil)]
        case .yearly: return [on(day, all.month)]
        }
    }

    /// The next time it rings, or nil when it will not ring again.
    func next(_ due: Date, after now: Date = .now, calendar: Calendar = .current) -> Date? {
        if self == .never { return due > now ? due : nil }
        return dates(due, calendar).compactMap { calendar.nextDate(after: now, matching: $0, matchingPolicy: .nextTime) }.min()
    }

    /// The time in LYA's words, such as "tomorrow at 6 PM" or "every Monday at 9 AM".
    func say(_ due: Date, now: Date = .now, calendar: Calendar = .current) -> String {
        let part = calendar.dateComponents([.year, .month, .day, .weekday, .hour, .minute], from: due)
        let hour = part.hour ?? 0, minute = part.minute ?? 0
        let midnight = hour == 0 && minute == 0, noon = hour == 12 && minute == 0
        let clock = midnight ? "midnight" : noon ? "noon"
            : "\((hour + 11) % 12 + 1)\(minute == 0 ? "" : String(format: ":%02d", minute)) \(hour < 12 ? "AM" : "PM")"
        let weekday = calendar.weekdaySymbols[(part.weekday ?? 1) - 1], month = calendar.monthSymbols[(part.month ?? 1) - 1]
        switch self {
        case .daily: return "every day at \(clock)"
        case .weekdays: return "every weekday at \(clock)"
        case .weekends: return "every Saturday and Sunday at \(clock)"
        case .weekly: return "every \(weekday) at \(clock)"
        case .monthly: return "on day \(part.day ?? 1) of every month at \(clock)"
        case .yearly: return "every year on \(part.day ?? 1) \(month) at \(clock)"
        case .never:
            // Midnight closes the day before, as people say it.
            let shown = midnight ? due.addingTimeInterval(-60) : due
            let ahead = calendar.dateComponents([.day], from: calendar.startOfDay(for: now), to: calendar.startOfDay(for: shown)).day ?? 0
            switch ahead {
            case -1: return "yesterday at \(clock)"
            case 0: return "\(midnight ? "tonight" : "today") at \(clock)"
            case 1: return "tomorrow at \(clock)"
            default:
                let day = calendar.dateComponents([.year, .month, .day, .weekday], from: shown)
                let year = day.year == calendar.component(.year, from: now) ? "" : " \(day.year ?? 0)"
                return "on \(calendar.weekdaySymbols[(day.weekday ?? 1) - 1]), \(day.day ?? 1) \(calendar.monthSymbols[(day.month ?? 1) - 1])\(year) at \(clock)"
            }
        }
    }
}
