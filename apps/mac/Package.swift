// swift-tools-version: 6.4
import PackageDescription
import Foundation

func searchLibrary(_ profile: String) -> String {
    URL(filePath: #filePath).deletingLastPathComponent()
        .appending(path: "../../packages/glossary-search/target/\(profile)/libglossary_search.a")
        .standardizedFileURL.path
}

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
            linkerSettings: [
                .unsafeFlags([searchLibrary("debug")], .when(configuration: .debug)),
                .unsafeFlags([searchLibrary("release")], .when(configuration: .release))
            ])
    ]
)
