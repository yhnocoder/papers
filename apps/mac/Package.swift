// swift-tools-version: 6.4
import PackageDescription

let package = Package(
    name: "Papers",
    platforms: [.macOS(.v27)],
    dependencies: [
        .package(url: "https://github.com/yhnocoder/better-swift-markdown.git",
                 revision: "ae45325ea78d86830b0c8acaef01e597deb2f859")
    ],
    targets: [
        .executableTarget(name: "Papers", dependencies:
            ["MarkdownUI", "MarkdownCore", "CodeUI"].map { .product(name: $0, package: "better-swift-markdown") })
    ]
)
