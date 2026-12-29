import CryptoKit
import Foundation

struct PaginationCache {
    enum Part: Codable {
        case opener(String)
        case guide(String)
        case index(String)
        case stories([String], featured: Bool)
        case digest(String, [String])
        case contents(summary: Bool)
        case end

        func subset(_ ids: [String]) -> Self {
            switch self {
            case .stories(_, let featured): .stories(ids, featured: featured)
            case .digest(let name, _): .digest(name, ids)
            default: self
            }
        }
    }

    struct Group: Codable {
        let first: Int
        let last: Int
        let part: Part
    }

    struct Layout: Codable {
        let groups: [Group]
        let sections: [String: Int]
        let articles: [Magazine.Article]
        let plates: [Int: [Magazine.Plate]]
        let links: [Int: [Magazine.Link]]
        let paperPages: [String: Int]
        let featuredPages: [String: ClosedRange<Int>]
        let anchors: [Int: [ReadingAnchor]]
        let relatedLast: Int

        init(_ book: Magazine, groups: [Group]) {
            self.groups = groups
            sections = book.sections
            articles = book.articles
            plates = book.plates
            links = book.links
            paperPages = book.paperPages ?? [:]
            featuredPages = book.featuredPages
            anchors = book.readingAnchors
            relatedLast = book.relatedLast ?? book.pages
        }

        func restore(into book: inout Magazine) {
            book.pages = groups.last?.last ?? 0
            book.sections = sections
            book.articles = articles
            book.plates = plates
            book.links = links
            book.paperPages = paperPages
            book.featuredPages = featuredPages
            book.featuredCount = featuredPages.count
            book.skimCount = book.source?.papers.filter { $0.tier == "skim" }.count ?? 0
            book.readingAnchors = anchors
            book.relatedLast = relatedLast
        }
    }

    private struct Inputs: Encodable {
        let source: EditionSource
        let originals: [String: String]
        let picks: [String]
        let spaced: Bool
        let environment: [String]
    }

    private static let environment: [String] = {
        let build = Bundle.main.executableURL.flatMap { try? Data(contentsOf: $0, options: .mappedIfSafe) }
            .map { Data(SHA256.hash(data: $0)).base64EncodedString() }
        let resources = Bundle.main.bundleURL.appending(path: "Contents/_CodeSignature/CodeResources")
        let assets = (try? Data(contentsOf: resources)).map { Data(SHA256.hash(data: $0)).base64EncodedString() }
        return ["1", build ?? "", assets ?? "",
                ProcessInfo.processInfo.operatingSystemVersionString, Locale.current.identifier] + Locale.preferredLanguages
    }()

    private let file: URL
    private let key: Data

    init?(folder: URL?, book: Magazine, originals: [String: String]) {
        guard let folder, let source = book.source else { return nil }
        let picks = book.insert?.proofs.compactMap(\.article.id) ?? []
        let inputs = Inputs(source: source, originals: originals, picks: picks,
                            spaced: book.spacedParagraphs, environment: Self.environment)
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        guard let data = try? encoder.encode(inputs) else { return nil }
        key = Data(SHA256.hash(data: data))
        let name = book.date + (picks.isEmpty ? "" : "-featured") + (book.spacedParagraphs ? "-spaced" : "")
        file = folder.appending(path: name + ".layout")
    }

    func load() -> Layout? {
        guard let data = try? Data(contentsOf: file), data.count > SHA256.byteCount else { return nil }
        let payload = data.dropFirst(SHA256.byteCount)
        guard data.prefix(SHA256.byteCount) == Data(SHA256.hash(data: key + payload)),
              let result = try? JSONDecoder().decode(Layout.self, from: payload),
              let last = result.groups.last, last.last > 0, last.last.isMultiple(of: 2) else { return nil }
        return result
    }

    func save(_ layout: Layout) {
        do {
            let data = try JSONEncoder().encode(layout)
            let checksum = Data(SHA256.hash(data: key + data))
            try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
            try (checksum + data).write(to: file, options: .atomic)
        } catch {
            NSLog("无法缓存排版：%@", error.localizedDescription)
        }
    }
}
