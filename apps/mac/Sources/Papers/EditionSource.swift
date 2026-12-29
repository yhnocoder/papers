import Foundation

struct MagazineError: LocalizedError, CustomStringConvertible {
    let description: String
    var errorDescription: String? { description }

    init(_ message: String) { description = message }
}

struct EditionSource: Codable, Sendable {
    struct Figure: Codable, Equatable {
        let width, height: Int
        var displayWidth: Int?

        var percent: Int {
            guard let value = displayWidth, [50, 60, 70, 80, 100].contains(value) else { return 100 }
            return value
        }
    }

    struct Paper: Codable {
        let id, originalTitle, authors, tier, title: String
        let version: Int
        let directions: [String]
        let summary, body, revision: String?
        let contexts: [String: String?]
        let figures: [String: Figure]

        var hasSingleColumnFigure: Bool { figures.values.contains { $0.percent == 50 } }
        var sourceBody: String?
        var reference: String { "\(id)v\(version)" }

    }

    struct Term: Codable, Sendable, Equatable {
        let name, english, definition: String
        var aliases: [String]?
    }

    let schema: Int
    let date: String
    var terms: [String: Term]
    let relations: [[String]]?
    let guides: [String: String?]
    var papers: [Paper]
    var hasCover: Bool { (guides["featured"] ?? nil)?.isEmpty ?? true }

    static func decode(_ data: Data) throws -> Self {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        let source = try decoder.decode(Self.self, from: data)
        guard source.schema == 1, source.date.wholeMatch(of: /[0-9]{4}-[0-9]{2}-[0-9]{2}/) != nil,
              !source.papers.isEmpty, Set(source.papers.map(\.id)).count == source.papers.count else {
            throw CocoaError(.fileReadCorruptFile)
        }
        return source
    }
}
