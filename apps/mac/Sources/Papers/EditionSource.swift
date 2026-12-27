import Foundation

struct MagazineError: LocalizedError, CustomStringConvertible {
    let description: String
    var errorDescription: String? { description }

    init(_ message: String) { description = message }
}

struct EditionSource: Decodable, Sendable {
    struct Figure: Decodable, Equatable {
        let width, height: Int
    }

    struct Paper: Decodable {
        let id, originalTitle, authors, tier, title: String
        let version: Int
        let directions: [String]
        let summary, body, revision: String?
        let contexts: [String: String?]
        let figures: [String: Figure]

        var reference: String { "\(id)v\(version)" }

    }

    struct Term: Decodable, Sendable, Equatable {
        let name, english, definition: String
        var aliases: [String]?
    }

    let schema: Int
    let date: String
    let terms: [String: Term]
    let relations: [[String]]?
    let guides: [String: String?]
    let papers: [Paper]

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
