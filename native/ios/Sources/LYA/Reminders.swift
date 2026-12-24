import Foundation
import UserNotifications

struct Reminder: Codable, Identifiable, Equatable {
    var id = UUID()
    var text: String
    var due: Date  // For a repeating reminder, the date and time it follows.
    var repeats = Repeats.never
    var hidden = false  // Keep the words off the lock screen.
    var snoozed: Date?  // One more ring for a repeating reminder.

    /// The next ring, or nil when it has rung and waits for an answer.
    func next(after now: Date) -> Date? {
        [repeats.next(due, after: now), snoozed.flatMap { $0 > now ? $0 : nil }].compactMap { $0 }.min()
    }
}

/// Keeps reminders in one file on this iPhone and asks iPhone to ring them, so LYA need not be open.
@MainActor
final class ReminderStore: NSObject, ObservableObject {
    static let shared = ReminderStore()
    static let maximumText = 200
    private static let maximumAlerts = 60  // iPhone keeps 64 waiting alerts for each app and silently drops the rest.
    private static let snoozeTime: TimeInterval = 600

    @Published private(set) var reminders: [Reminder] = []
    @Published private(set) var problem = ""
    @Published private(set) var silenced = false  // The owner has turned LYA's notifications off.

    private let center = UNUserNotificationCenter.current()
    private let file = URL.applicationSupportDirectory.appending(path: "Reminders/reminders.json")
    private var loaded = false
    private var scheduling: Task<Void, Never>?

    /// Call before the app finishes opening, or a tap on a notification can be missed.
    func start() {
        center.delegate = self
        center.setNotificationCategories([UNNotificationCategory(identifier: "reminder", actions: [
            UNNotificationAction(identifier: "done", title: "Done"),
            UNNotificationAction(identifier: "snooze", title: "Snooze 10 minutes")
        ], intentIdentifiers: [])])
        refresh()
    }

    /// Read the list if that has not worked yet, and give iPhone any alert that is missing.
    func refresh() {
        load()
        schedule()
        Task { silenced = await center.notificationSettings().authorizationStatus == .denied }
    }

    // MARK: Changes

    /// Add a reminder or replace the one with the same id. Returns false, with a problem to show, when it was not saved.
    func save(_ reminder: Reminder) async -> Bool {
        if let refusal = refusal(reminder) { problem = refusal; return false }
        // iPhone shows its question only the first time.
        let allowed = (try? await center.requestAuthorization(options: [.alert, .sound])) ?? false
        silenced = !allowed
        var list = reminders.filter { $0.id != reminder.id }
        list.append(reminder)
        guard keep(list) else { return false }
        clearRung(reminder.id)  // "Done" on an older alert must not delete the new time.
        return true
    }

    func forgetProblem() { if loaded { problem = "" } }

    func remove(_ id: UUID) {
        if keep(reminders.filter { $0.id != id }) { clearRung(id) }
    }

    func snooze(_ id: UUID) {
        guard let index = reminders.firstIndex(where: { $0.id == id }) else { return }
        let later = Date.now.addingTimeInterval(Self.snoozeTime)
        var list = reminders
        if list[index].repeats == .never { list[index].due = later } else { list[index].snoozed = later }
        if keep(list) { clearRung(id) }
    }

    private func refusal(_ reminder: Reminder) -> String? {
        let others = reminders.filter { $0.id != reminder.id }
        if !loaded { return "LYA can't read your saved reminders, so it won't change them. Close LYA and open it again." }
        if reminder.text.isEmpty { return "Write what LYA should remind you about." }
        if reminder.text.count > Self.maximumText { return "Keep it under \(Self.maximumText) letters." }
        if reminder.next(after: .now) == nil { return "That time has passed. Choose a later time." }
        if (others + [reminder]).map({ alerts($0).count }).reduce(0, +) > Self.maximumAlerts {
            return "iPhone can't hold more LYA reminders. Delete one first."
        }
        return nil
    }

    // MARK: File

    private func load() {
        guard !loaded else { return }
        do {
            if FileManager.default.fileExists(atPath: file.path) {
                reminders = try JSONDecoder().decode([Reminder].self, from: Data(contentsOf: file))
            }
            (loaded, problem) = (true, "")
        } catch {
            problem = "LYA can't read your saved reminders. Alerts that were already set still ring."
        }
    }

    private func keep(_ list: [Reminder]) -> Bool {
        guard loaded else { return false }
        do {
            var folder = file.deletingLastPathComponent()
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            var values = URLResourceValues()
            values.isExcludedFromBackup = true  // Private words stay on this iPhone and out of iCloud backups.
            try folder.setResourceValues(values)
            try JSONEncoder().encode(list).write(to: file, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        } catch {
            problem = "LYA could not save that. Check that your iPhone has free space."
            return false
        }
        (reminders, problem) = (list, "")
        schedule()
        return true
    }

    // MARK: Alerts

    private func alerts(_ reminder: Reminder) -> [UNNotificationRequest] {
        let content = UNMutableNotificationContent()
        content.title = "LYA reminder"
        content.body = reminder.hidden ? "Private reminder. Open LYA to read it." : reminder.text
        content.sound = .default
        content.categoryIdentifier = "reminder"
        content.threadIdentifier = reminder.id.uuidString
        let now = Date.now
        var requests: [UNNotificationRequest] = []
        func add(_ name: String, _ date: DateComponents, repeats: Bool) {
            requests.append(UNNotificationRequest(identifier: "\(reminder.id.uuidString)/\(name)", content: content,
                                                  trigger: UNCalendarNotificationTrigger(dateMatching: date, repeats: repeats)))
        }
        if reminder.repeats != .never || reminder.due > now {
            for (number, date) in reminder.repeats.dates(reminder.due).enumerated() {
                add("\(number)", date, repeats: reminder.repeats != .never)
            }
        }
        if let snoozed = reminder.snoozed, snoozed > now { add("snooze", Repeats.never.dates(snoozed)[0], repeats: false) }
        return requests
    }

    /// Make iPhone's waiting alerts match the list. One run at a time, so an older list never wins.
    private func schedule() {
        guard loaded else { return }
        scheduling = Task { [previous = scheduling] in
            await previous?.value
            let wanted = reminders.flatMap(alerts)
            let names = Set(wanted.map(\.identifier))
            let old = await center.pendingNotificationRequests().map(\.identifier).filter { !names.contains($0) }
            center.removePendingNotificationRequests(withIdentifiers: old)
            for request in wanted {
                do { try await center.add(request) } catch where !silenced {
                    problem = "iPhone did not accept an alert. Open LYA again to retry."
                } catch {}
            }
        }
    }

    private func clearRung(_ id: UUID) {
        Task {
            let rung = await center.deliveredNotifications().map(\.request.identifier).filter { $0.hasPrefix(id.uuidString) }
            center.removeDeliveredNotifications(withIdentifiers: rung)
        }
    }

    private func answer(_ action: String, _ id: UUID) async {
        load()
        switch action {
        case "done": if reminders.first(where: { $0.id == id })?.repeats == .never { remove(id) }
        case "snooze": snooze(id)
        case UNNotificationDefaultActionIdentifier: UserDefaults.standard.set(Page.reminders.rawValue, forKey: Page.key)
        default: break
        }
        await scheduling?.value  // iPhone may pause LYA as soon as this returns.
    }
}

extension ReminderStore: UNUserNotificationCenterDelegate {
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                            withCompletionHandler show: @escaping (UNNotificationPresentationOptions) -> Void) {
        show([.banner, .list, .sound])
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                            withCompletionHandler finish: @escaping () -> Void) {
        let action = response.actionIdentifier
        let id = UUID(uuidString: String(response.notification.request.identifier.prefix(36)))
        Task { @MainActor in
            if let id { await answer(action, id) }
            finish()
        }
    }
}
