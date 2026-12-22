// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "LYA",
    platforms: [.iOS(.v17)],
    products: [.library(name: "LYA", type: .dynamic, targets: ["LYA"])],
    targets: [.target(name: "LYA")]
)
