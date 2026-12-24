// Read the words in a screenshot and fail if an expected phrase is missing.
// Usage: swift read-screen.swift SCREENSHOT.png PHRASE...
import Foundation
import Vision

let request = VNRecognizeTextRequest()
try VNImageRequestHandler(url: URL(fileURLWithPath: CommandLine.arguments[1])).perform([request])
let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }
print("On screen: " + lines.joined(separator: " | "))
let missing = CommandLine.arguments.dropFirst(2).filter { phrase in
    !lines.contains { $0.localizedCaseInsensitiveContains(phrase) }
}
if !missing.isEmpty {
    print("Missing: " + missing.joined(separator: " | "))
    exit(1)
}
