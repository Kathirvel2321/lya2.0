import AuthenticationServices
import SwiftUI
import UIKit

@main
struct LYAApp: App {
    init() { ReminderStore.shared.start() }

    var body: some Scene {
        WindowGroup { PagesView() }
    }
}

enum Page: String {
    static let key = "page"
    case laptop, reminders
}

/// The laptop screen and the reminders. LYA opens on the page used last.
struct PagesView: View {
    @Environment(\.scenePhase) private var scenePhase
    @AppStorage(Page.key) private var page = Page.laptop

    var body: some View {
        TabView(selection: $page) {
            LaptopView().tabItem { Label("Laptop", systemImage: "desktopcomputer") }.tag(Page.laptop)
            RemindersView().tabItem { Label("Reminders", systemImage: "bell") }.tag(Page.reminders)
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { ReminderStore.shared.refresh() }
        }
    }
}

@MainActor
final class LaptopController: ObservableObject {
    @Published private(set) var status = "Connect to your laptop"
    @Published private(set) var image: UIImage?
    @Published private(set) var working = false
    @Published private(set) var sending = false
    @Published private(set) var connected = false

    private var revision = 0
    private var session: ScreenSession?
    private var polling: Task<Void, Never>?
    private var active = true
    private var generation = UUID()

    func setForeground(_ foreground: Bool) {
        active = foreground
        if !foreground && connected { stop("Sharing stopped in the background.") }
    }

    func connect(_ address: LaptopAddress, authenticate: (URL) async throws -> URL) async {
        guard !working, session == nil else { return }
        working = true
        defer { working = false }
        status = "Connecting to the LYA service…"
        do {
            let client = RemoteClient(origin: address.origin)
            let handoff = try Handoff()
            let flow = try await client.start(handoff)
            status = "Verify your passkey"
            let callback = try await authenticate(client.authorizationURL(flow: flow))
            guard let parts = URLComponents(url: callback, resolvingAgainstBaseURL: false),
                  parts.scheme == "lya-laptop", parts.host == "verified", parts.path.isEmpty,
                  parts.queryItems == [URLQueryItem(name: "flow", value: flow)] else {
                throw RemoteError.protocolError
            }
            let screen = try await client.exchange(flow: flow, handoff: handoff)
            guard active, !Task.isCancelled else {
                await screen.close()
                status = "Return to LYA to connect."
                return
            }
            session = screen
            connected = true
            status = "Approve sharing at the Windows laptop"
            let current = generation
            polling = Task { await poll(screen, generation: current) }
        } catch let error as ASWebAuthenticationSessionError where error.code == .canceledLogin {
            status = "Passkey sign-in cancelled"
        } catch {
            status = message(error)
        }
    }

    func stop(_ reason: String = "Sharing stopped") {
        let old = session
        generation = UUID()
        session = nil
        connected = false
        image = nil
        revision = 0
        sending = false
        polling?.cancel()
        polling = nil
        status = reason
        if let old { Task { await old.close() } }
    }

    func click(_ point: CGPoint, in size: CGSize, open: Bool) async {
        guard size.width > 0, size.height > 0, revision > 0 else { return }
        let x = min(9999, max(0, Int(point.x / size.width * 10000)))
        let y = min(9999, max(0, Int(point.y / size.height * 10000)))
        _ = await send(["x": x, "y": y, "gesture": open ? "open" : "click", "revision": revision])
    }

    func send(_ fields: [String: Any]) async -> Bool {
        guard let session, image != nil, active, !sending else { return false }
        let current = generation
        sending = true
        defer { if current == generation { sending = false } }
        do {
            let result = try await session.input(fields)
            guard current == generation else { return false }
            if result.phase == "ended" {
                stop(endMessage(result.reason))
            } else if result.applied == true {
                status = "Live"
                return true
            } else {
                status = result.stale == true ? "The screen changed. Tap again on the current picture."
                    : RemoteError.uncertain.localizedDescription
            }
        } catch RemoteError.denied {
            if current == generation { stop("Access ended. Connect again to continue.") }
        } catch {
            if current == generation { status = RemoteError.uncertain.localizedDescription }
        }
        return false
    }

    private func poll(_ screen: ScreenSession, generation current: UUID) async {
        do {
            while !Task.isCancelled && current == generation {
                let update = try await screen.frame(after: revision)
                guard !Task.isCancelled, current == generation else { return }
                switch update {
                case let .frame(data, number):
                    guard let picture = UIImage(data: data) else { throw RemoteError.protocolError }
                    if image == nil { status = "Live" }
                    image = picture
                    revision = number
                case let .phase(value):
                    switch value.phase {
                    case "pending": status = "Approve sharing at the Windows laptop"
                    case "active", "starting": status = "Waiting for the first picture"
                    case "live": break
                    case "ended":
                        stop(endMessage(value.reason))
                        return
                    default: throw RemoteError.protocolError
                    }
                }
                try await Task.sleep(for: .milliseconds(350))
            }
        } catch {
            if current == generation && !Task.isCancelled { stop(message(error)) }
        }
    }

    private func endMessage(_ reason: String?) -> String {
        switch reason {
        case "declined": "Sharing was declined on Windows."
        case "approval-timeout": "Approval expired. Connect again to retry."
        case "connection-lost": "Connection lost. Sharing ended."
        case "timeout", "signed-out": "Sharing expired. Connect again to continue."
        default: "Sharing ended on the laptop."
        }
    }

    private func message(_ error: Error) -> String {
        (error as? RemoteError)?.localizedDescription ?? RemoteError.unavailable.localizedDescription
    }
}

@MainActor
struct LaptopView: View {
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.webAuthenticationSession) private var webAuthentication
    @AppStorage("laptopOrigin") private var savedAddress = ""
    @StateObject private var laptop = LaptopController()
    @State private var address = ""
    @State private var addressError = ""
    @State private var typing = ""
    @State private var doubleClick = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    Label(laptop.status, systemImage: laptop.image == nil ? "desktopcomputer" : "dot.radiowaves.left.and.right")
                        .font(.subheadline)
                        .accessibilityAddTraits(.updatesFrequently)
                    if laptop.connected {
                        screenControls
                    } else {
                        connectionControls
                    }
                }
                .padding()
                .frame(maxWidth: 900)
                .frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.interactively)
            .navigationTitle("LYA Laptop")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                if laptop.connected {
                    Button("Stop", role: .destructive) { laptop.stop() }
                        .accessibilityLabel("Stop laptop sharing")
                }
            }
        }
        .onAppear { address = savedAddress }
        .onChange(of: scenePhase) { _, phase in
            if phase == .background { laptop.setForeground(false) }
            if phase == .active { laptop.setForeground(true) }
        }
        .onChange(of: laptop.connected) { _, sharing in
            if !sharing { typing = ""; doubleClick = false }
        }
    }

    private var connectionControls: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Laptop address").font(.headline)
            TextField("https://…ts.net:8443", text: $address)
                .keyboardType(.URL)
                .textContentType(.URL)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .textFieldStyle(.roundedBorder)
            Button("Connect with passkey") {
                do {
                    let entry = try LaptopAddress(address)
                    savedAddress = entry.origin.absoluteString
                    address = savedAddress
                    addressError = ""
                    Task {
                        await laptop.connect(entry) { url in
                            try await webAuthentication.authenticate(using: url,
                                callbackURLScheme: "lya-laptop", preferredBrowserSession: .ephemeral)
                        }
                    }
                } catch {
                    addressError = error.localizedDescription
                }
            }
            .buttonStyle(.borderedProminent)
            if !addressError.isEmpty { Text(addressError).foregroundStyle(.red) }
            if let url = try? LaptopAddress(savedAddress).origin {
                Link("Open web backup", destination: url)
            }
        }
        .disabled(laptop.working)
    }

    @ViewBuilder
    private var screenControls: some View {
        if let image = laptop.image {
            Image(uiImage: image)
                .resizable()
                .aspectRatio(image.size.width / max(1, image.size.height), contentMode: .fit)
                .overlay {
                    GeometryReader { geometry in
                        Color.clear.contentShape(Rectangle())
                            .gesture(SpatialTapGesture().onEnded { tap in
                                Task { await laptop.click(tap.location, in: geometry.size, open: doubleClick) }
                            })
                    }
                }
                .accessibilityLabel("Live Windows screen")
            Picker("Screen tap", selection: $doubleClick) {
                Text("Click").tag(false)
                Text("Double-click").tag(true)
            }
            .pickerStyle(.segmented)
            HStack {
                TextField("Type on laptop", text: $typing)
                    .textFieldStyle(.roundedBorder)
                Button("Type") {
                    let draft = typing
                    Task {
                        if await laptop.send(["text": draft]), typing == draft { typing = "" }
                    }
                }
                .disabled(typing.isEmpty || typing.unicodeScalars.count > 120 || laptop.sending)
            }
            ScrollView(.horizontal) {
                HStack {
                    control("Enter", ["key": "enter"])
                    control("Esc", ["key": "escape"])
                    control("Backspace", ["key": "backspace"])
                    control("Notepad", ["app": "notepad"])
                    control("Calculator", ["app": "calculator"])
                }
            }
        } else {
            ProgressView("Waiting for the laptop")
        }
    }

    private func control(_ title: String, _ input: [String: Any]) -> some View {
        Button(title) { Task { _ = await laptop.send(input) } }
            .buttonStyle(.bordered)
            .disabled(laptop.sending)
    }
}
