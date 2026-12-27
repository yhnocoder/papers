// swift-tools-version: 6.4
import PackageDescription
import Foundation

let search = URL(filePath: #filePath).deletingLastPathComponent()
    .appending(path: "../../packages/glossary-search/target/release/libglossary_search.a")

let package = Package(
    name: "Papers",
    platforms: [.macOS(.v27)],
    dependencies: [
        .package(url: "https://github.com/yhnocoder/better-swift-markdown.git",
                 revision: "ae45325ea78d86830b0c8acaef01e597deb2f859")
    ],
    targets: [
        .systemLibrary(name: "CGlossary"),
        .executableTarget(name: "Papers", dependencies: [.target(name: "CGlossary")] +
            ["MarkdownUI", "MarkdownCore", "CodeUI"].map { .product(name: $0, package: "better-swift-markdown") },
            linkerSettings: [.unsafeFlags([search.standardizedFileURL.path])])
    ]
)
