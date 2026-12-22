import CryptoKit
import Foundation
import Security

enum RemoteError: LocalizedError {
    case address, protocolError, denied, unavailable, random, uncertain

    var errorDescription: String? {
        switch self {
        case .address: "Enter the laptop’s private Tailscale HTTPS address."
        case .protocolError: "The laptop returned an unexpected response."
        case .denied: "The laptop denied or ended access. Check the owner passkey and connect again."
        case .unavailable: "The laptop is unavailable. Check Tailscale and the LYA phone service."
        case .random: "iPhone could not start a secure session."
        case .uncertain: "The laptop didn’t confirm the input. Check the screen before retrying."
        }
    }
}

struct LaptopAddress {
    let origin: URL

    init(_ input: String) throws {
        let value = input.trimmingCharacters(in: .whitespacesAndNewlines)
        let pattern = #"^https://[a-z0-9-]+\.[a-z0-9-]+\.ts\.net:8443/?$"#
        guard value.range(of: pattern, options: .regularExpression) != nil,
              var parts = URLComponents(string: value) else { throw RemoteError.address }
        parts.path = ""
        guard let url = parts.url else { throw RemoteError.address }
        origin = url
    }
}

struct Handoff {
    let verifier: String
    let challenge: String

    init() throws {
        var bytes = [UInt8](repeating: 0, count: 32)
        let result = bytes.withUnsafeMutableBytes { buffer in
            SecRandomCopyBytes(kSecRandomDefault, buffer.count, buffer.baseAddress!)
        }
        guard result == errSecSuccess else { throw RemoteError.random }
        verifier = Data(bytes).base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
        challenge = SHA256.hash(data: Data(verifier.utf8))
            .map { String(format: "%02x", $0) }.joined()
    }
}

struct ScreenPhase: Decodable {
    let phase: String
    let reason: String?
    let applied: Bool?
    let stale: Bool?
}

enum ScreenUpdate {
    case frame(Data, Int)
    case phase(ScreenPhase)
}

private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

final class RemoteClient {
    let origin: URL
    private let http: URLSession

    init(origin: URL) {
        self.origin = origin
        let config = URLSessionConfiguration.ephemeral
        config.httpShouldSetCookies = false
        config.httpCookieStorage = nil
        config.urlCache = nil
        config.timeoutIntervalForRequest = 8
        config.timeoutIntervalForResource = 10
        http = URLSession(configuration: config, delegate: NoRedirect(), delegateQueue: nil)
    }

    deinit { http.invalidateAndCancel() }

    func start(_ handoff: Handoff) async throws -> String {
        struct Result: Decodable { let flow: String }
        let (data, _) = try await post("native/start", ["challenge": handoff.challenge])
        let flow = try JSONDecoder().decode(Result.self, from: data).flow
        guard Self.isToken(flow) else { throw RemoteError.protocolError }
        return flow
    }

    func authorizationURL(flow: String) throws -> URL {
        guard var address = URLComponents(url: origin.appendingPathComponent("native/authorize"),
                                          resolvingAgainstBaseURL: false) else {
            throw RemoteError.protocolError
        }
        address.fragment = flow
        guard let url = address.url else { throw RemoteError.protocolError }
        return url
    }

    func exchange(flow: String, handoff: Handoff) async throws -> ScreenSession {
        struct Result: Decodable { let share: String }
        let (data, response) = try await post("native/exchange", ["flow": flow, "verifier": handoff.verifier])
        let share = try JSONDecoder().decode(Result.self, from: data).share
        let cookies = HTTPCookie.cookies(withResponseHeaderFields: [
            "Set-Cookie": response.value(forHTTPHeaderField: "Set-Cookie") ?? ""
        ], for: origin)
        guard share.range(of: #"^[A-Za-z0-9_-]{32}$"#, options: .regularExpression) != nil,
              let cookie = cookies.first(where: { $0.name == "__Host-lya" && $0.isSecure }),
              Self.isToken(cookie.value) else { throw RemoteError.protocolError }
        return ScreenSession(client: self, share: share, cookie: cookie.value)
    }

    fileprivate func post(_ path: String, _ data: [String: Any], cookie: String? = nil)
        async throws -> (Data, HTTPURLResponse) {
        var request = URLRequest(url: origin.appendingPathComponent(path))
        request.httpMethod = "POST"
        request.cachePolicy = .reloadIgnoringLocalCacheData
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue(origin.absoluteString, forHTTPHeaderField: "Origin")
        if let cookie { request.setValue("__Host-lya=\(cookie)", forHTTPHeaderField: "Cookie") }
        request.httpBody = try JSONSerialization.data(withJSONObject: data)
        let (body, incoming) = try await http.data(for: request)
        guard let response = incoming as? HTTPURLResponse else { throw RemoteError.protocolError }
        switch response.statusCode {
        case 200: return (body, response)
        case 403: throw RemoteError.denied
        case 409: throw RemoteError.uncertain
        default: throw RemoteError.unavailable
        }
    }

    private static func isToken(_ value: String) -> Bool {
        value.range(of: #"^[A-Za-z0-9_-]{43}$"#, options: .regularExpression) != nil
    }
}

struct ScreenSession {
    let client: RemoteClient
    let share: String
    fileprivate let cookie: String

    func frame(after revision: Int) async throws -> ScreenUpdate {
        let (data, response) = try await client.post("screen/frame", ["share": share, "after": revision],
                                                     cookie: cookie)
        if response.mimeType == "image/jpeg" {
            guard data.count <= 8 * 1024 * 1024,
                  let value = response.value(forHTTPHeaderField: "X-LYA-Frame").flatMap(Int.init),
                  (1...10000).contains(value) else { throw RemoteError.protocolError }
            return .frame(data, value)
        }
        return .phase(try JSONDecoder().decode(ScreenPhase.self, from: data))
    }

    func input(_ fields: [String: Any]) async throws -> ScreenPhase {
        var payload = fields
        payload["share"] = share
        let (data, _) = try await client.post("screen/input", payload, cookie: cookie)
        return try JSONDecoder().decode(ScreenPhase.self, from: data)
    }

    func close() async {
        _ = try? await client.post("screen/stop", ["share": share], cookie: cookie)
        _ = try? await client.post("logout", [:], cookie: cookie)
    }
}
