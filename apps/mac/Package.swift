// swift-tools-version: 6.4
import PackageDescription

let package = Package(
  name: "Papers",
  platforms: [.macOS(.v27)],
  dependencies: [
    .package(
      url: "https://github.com/yhnocoder/better-swift-markdown",
      revision: "d262484ce2a4fab76ff978bd22f15b8cf24f8e39")
  ],
  targets: [
    .executableTarget(
      name: "Papers",
      dependencies: [
        .product(name: "MarkdownUI", package: "better-swift-markdown"),
        .product(name: "MarkdownCore", package: "better-swift-markdown"),
        .product(name: "CodeUI", package: "better-swift-markdown"),
      ]),
    .testTarget(
      name: "PapersTests",
      dependencies: ["Papers", .product(name: "MarkdownUI", package: "better-swift-markdown")]),
  ])
