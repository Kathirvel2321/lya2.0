import SwiftUI

struct RemindersView: View {
    @ObservedObject private var store = ReminderStore.shared
    @Environment(\.openURL) private var openURL
    @State private var draft = ""
    @State private var editing: Reminder?
    @State private var adding = false  // The editor was opened from the new-reminder box.
    @State private var now = Date.now
    @FocusState private var typing: Bool

    private var rung: [Reminder] { store.reminders.filter { $0.next(after: now) == nil }.sorted { $0.due < $1.due } }
    private var coming: [(reminder: Reminder, next: Date)] {
        store.reminders.compactMap { item in item.next(after: now).map { (item, $0) } }.sorted { $0.next < $1.next }
    }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    TextField("Remind me tomorrow at 6 PM to…", text: $draft)
                        .focused($typing)
                        .submitLabel(.done)
                        .onSubmit(add)
                        .accessibilityIdentifier("new-reminder")
                    if !draft.trimmingCharacters(in: .whitespaces).isEmpty {
                        let phrase = Phrase(draft, now: now)
                        VStack(alignment: .leading) {
                            Text(phrase.text.isEmpty ? "What should LYA remind you about?" : phrase.text)
                            Text(phrase.due.map { sentence(phrase.repeats, $0) } ?? "Tap Add to choose the time")
                                .font(.subheadline).foregroundStyle(.secondary)
                        }
                        .accessibilityElement(children: .combine)
                        .accessibilityIdentifier("preview")
                    }
                    Button("Add", action: add)
                } footer: {
                    Text("Tap the microphone on the keyboard to speak it. Reminders stay on this iPhone and ring even when your laptop is off.")
                }
                if store.silenced {
                    Section {
                        Text("Notifications are off, so LYA can't ring.").foregroundStyle(.red)
                        Button("Turn on in Settings") {
                            if let url = URL(string: UIApplication.openNotificationSettingsURLString) { openURL(url) }
                        }
                    }
                }
                if !store.problem.isEmpty { Text(store.problem).foregroundStyle(.red) }
                if !rung.isEmpty {
                    Section("Waiting for you") {
                        ForEach(rung) { item in
                            row(item, sentence(.never, item.due))
                            HStack {
                                Button("Done") { store.remove(item.id) }
                                Spacer()
                                Button("Snooze 10 minutes") { store.snooze(item.id); now = .now }
                            }
                            .buttonStyle(.borderless)
                        }
                    }
                }
                Section("Coming up") {
                    if coming.isEmpty { Text("Nothing yet").foregroundStyle(.secondary) }
                    ForEach(coming, id: \.reminder.id) { item, next in
                        // A snoozed repeating reminder shows its next ring, which is not its usual time.
                        row(item, next == item.snoozed ? sentence(.never, next) : sentence(item.repeats, item.due))
                    }
                }
            }
            .scrollDismissesKeyboard(.interactively)
            .navigationTitle("Reminders")
            .navigationBarTitleDisplayMode(.inline)
        }
        .sheet(item: $editing) { ReminderEditor(reminder: $0) { if adding { draft = "" } } }
        .task {
            while !Task.isCancelled {
                now = .now
                try? await Task.sleep(for: .seconds(2))
            }
        }
    }

    private func row(_ item: Reminder, _ time: String) -> some View {
        Button { (adding, editing) = (false, item) } label: {
            VStack(alignment: .leading) {
                Text(item.text).foregroundStyle(Color.primary)
                Label(time, systemImage: item.hidden ? "eye.slash" : item.repeats == .never ? "bell" : "repeat")
                    .font(.subheadline).foregroundStyle(.secondary)
            }
        }
        .accessibilityElement(children: .combine)
        .swipeActions { Button("Delete", role: .destructive) { store.remove(item.id) } }
    }

    private func sentence(_ repeats: Repeats, _ due: Date) -> String {
        let words = repeats.say(due, now: now)
        return words.prefix(1).uppercased() + words.dropFirst()
    }

    private func add() {
        guard !draft.trimmingCharacters(in: .whitespaces).isEmpty else { return }
        typing = false  // The keyboard would cover the list.
        let entry = draft, phrase = Phrase(draft)
        // The next full hour is only a first suggestion for the owner to change.
        let hour = Calendar.current.nextDate(after: .now, matching: DateComponents(minute: 0), matchingPolicy: .nextTime) ?? .now
        let reminder = Reminder(text: phrase.text, due: phrase.due ?? hour, repeats: phrase.repeats, hidden: phrase.hidden)
        guard phrase.due != nil, !phrase.text.isEmpty, !phrase.secret else { (adding, editing) = (true, reminder); return }
        Task { if await store.save(reminder), draft == entry { draft = "" } }
    }
}

private struct ReminderEditor: View {
    @ObservedObject private var store = ReminderStore.shared
    @Environment(\.dismiss) private var dismiss
    @State var reminder: Reminder
    let saved: () -> Void

    private var secret: Bool {
        var phrase = Phrase("")
        phrase.text = reminder.text
        return phrase.secret
    }

    var body: some View {
        NavigationStack {
            Form {
                TextField("What", text: $reminder.text, axis: .vertical)
                DatePicker("When", selection: $reminder.due)
                Picker("Repeat", selection: $reminder.repeats) {
                    ForEach(Repeats.allCases) { Text($0.name).tag($0) }
                }
                Section {
                    Toggle("Hide the words on the lock screen", isOn: $reminder.hidden)
                }
                if secret {
                    Text("This looks like a password or a card number. Keep it in Bitwarden and write only what to do here.")
                        .foregroundStyle(.red)
                }
                if !store.problem.isEmpty { Text(store.problem).foregroundStyle(.red) }
            }
            .navigationTitle("Reminder")
            .navigationBarTitleDisplayMode(.inline)
            .onAppear { store.forgetProblem() }
            .onDisappear { store.forgetProblem() }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save") {
                        reminder.text = reminder.text.trimmingCharacters(in: .whitespacesAndNewlines)
                        reminder.snoozed = nil
                        Task { if await store.save(reminder) { saved(); dismiss() } }
                    }
                    .disabled(secret)
                }
            }
        }
    }
}

private extension Repeats {
    var name: String {
        switch self {
        case .never: "Never"
        case .daily: "Every day"
        case .weekdays: "Monday to Friday"
        case .weekends: "Saturday and Sunday"
        case .weekly: "Every week"
        case .monthly: "Every month"
        case .yearly: "Every year"
        }
    }
}
