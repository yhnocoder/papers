import CoreGraphics
import Foundation
import ImageIO

struct Magazine: Decodable, Sendable {
    struct Note: Codable {
        let heading: CGRect
        let english: String
        let authors: String
        let category: String
        let body: [String]
        var version: Int?
    }
    struct Article: Codable {
        let id: String?
        let title: String
        var page: Int
        let summary: String
        let figure: String?
        let note: Note?
    }
    struct Paper: Decodable {
        let id: String
        let title: String
    }
    struct Plate: Codable {
        let file: String
        let frame: CGRect
        let label: String
        let caption: String
    }
    struct Link: Codable {
        let frame: CGRect
        let target: Int
    }
    struct Reference: Decodable {
        let frame: CGRect
        let target: Int
        let section: String?
    }

    let date: String
    var pages: Int
    var paperPages: [String: Int]?
    var sections: [String: Int]
    var articles: [Article]
    var featuredCount: Int
    let relatedCount: Int
    var relatedLast: Int?
    var plates: [Int: [Plate]]
    var links: [Int: [Link]]
    let references: [Int: [Reference]]?
    let dropped: [Paper]

    var revision: String?
    var source: EditionSource?
    var folder: URL = asset("Pages")
    var skimCount: Int = 0
    var interestedCount: Int { articles.count - featuredCount - skimCount }
    var featuredPages = [String: ClosedRange<Int>]()
    var insert: FeaturedInsert?
    var publication: (any NativePublication)?
    var readingAnchors = [Int: [ReadingAnchor]]()
    var spacedParagraphs = false

    func featuredID(on page: Int) -> String? {
        featuredPages.first { $0.value.contains(page) }?.key
    }

    private enum CodingKeys: String, CodingKey {
        case date, pages, paperPages, sections, articles, featuredCount, relatedCount, relatedLast
        case plates, links, references, dropped
    }

    static func open(_ source: EditionSource, in folder: URL) -> Self {
        let dropped = source.papers.filter { $0.tier == "out" }.map { Paper(id: $0.id, title: $0.originalTitle) }
        return Magazine(date: source.date, pages: 0, sections: [:], articles: [], featuredCount: 0,
                        relatedCount: source.papers.filter { $0.tier == "related" }.count, plates: [:], links: [:],
                        references: nil, dropped: dropped, source: source, folder: folder)
    }

    static func load() throws -> Self {
        let data = try Data(contentsOf: asset("Pages/issue.json"))
        var issue = try JSONDecoder().decode(Self.self, from: data)
        issue.source = try EditionSource.decode(Data(contentsOf: issue.resource("magazine.json")))
        return issue
    }

    func resource(_ file: String) -> URL { folder.appending(path: file) }

    func library() throws -> [Magazine] {
        let folders = try? FileManager.default.contentsOfDirectory(at: asset("Issues"),
            includingPropertiesForKeys: nil, options: .skipsHiddenFiles)
        var issues = [self]
        for folder in folders ?? [] where folder.lastPathComponent != date {
            let url = folder.appending(path: "magazine.json")
            guard FileManager.default.fileExists(atPath: url.path) else { continue }
            let source = try EditionSource.decode(Data(contentsOf: url))
            guard source.date == folder.lastPathComponent else { throw CocoaError(.fileReadCorruptFile) }
            issues.append(.open(source, in: folder))
        }
        return issues.sorted { $0.date > $1.date }
    }

    func spread(_ page: Int) -> Int {
        (min(max(page, 1), pages) - 1) / 2 * 2 + 1
    }

    var weekday: String {
        let parts = date.split(separator: "-").compactMap { Int($0) }
        let calendar = Calendar(identifier: .gregorian)
        guard parts.count == 3,
              let day = calendar.date(from: DateComponents(year: parts[0], month: parts[1], day: parts[2])) else { return "" }
        return ["周日", "周一", "周二", "周三", "周四", "周五", "周六"][calendar.component(.weekday, from: day) - 1]
    }

    func topic(after earlier: Magazine?) -> String {
        let seen = Set(earlier?.articles.map(\.title) ?? [])
        guard let story = articles.first(where: { !seen.contains($0.title) }) ?? articles.first else {
            return "Related · \(relatedCount) 篇"
        }
        let phrase = story.title.prefix { !"：，。".contains($0) }
        let subject = phrase.prefix { $0 != "的" }.trimmingCharacters(in: .whitespaces)
        if (3...12).contains(subject.count) { return subject }
        return phrase.count >= 3 ? String(phrase) : story.title
    }
}

func asset(_ name: String) -> URL {
    Bundle.main.resourceURL!.appending(path: name)
}

func image(_ name: String, limit: Int? = nil) throws -> CGImage {
    try image(asset(name), limit: limit)
}

func image(_ url: URL, limit: Int? = nil) throws -> CGImage {
    guard let source = CGImageSourceCreateWithURL(url as CFURL, nil) else { throw CocoaError(.fileReadNoSuchFile) }
    var options: [CFString: Any] = [kCGImageSourceShouldCacheImmediately: true]
    if let limit {
        options[kCGImageSourceCreateThumbnailFromImageAlways] = true
        options[kCGImageSourceThumbnailMaxPixelSize] = limit
        if let small = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) { return small }
    }
    guard let picture = CGImageSourceCreateImageAtIndex(source, 0, options as CFDictionary) else {
        throw CocoaError(.fileReadCorruptFile)
    }
    return picture
}

enum Presentation: Equatable {
    case window(buttonBottom: CGFloat)
    case fullScreen
    case immersive(safeTop: CGFloat)
    case reference

    var isFullScreen: Bool {
        switch self {
        case .fullScreen, .immersive: true
        case .window, .reference: false
        }
    }

    var topMargin: CGFloat {
        switch self {
        case .window(let bottom): max(40, bottom + 12)
        case .fullScreen: 36
        case .immersive(let safeTop): max(36, safeTop + 16)
        case .reference: 19
        }
    }
}

struct SpreadGeometry {
    static let page = CGRect(x: 0, y: 0, width: 728, height: 920)
    static let footerHeight: CGFloat = 36
    static let stackDepth: CGFloat = 9
    let size: CGSize
    let zoom: CGFloat
    let origin: CGPoint

    init(_ size: CGSize, presentation: Presentation) {
        self.size = size
        let top = presentation.topMargin
        let available = size.height - top
        let fit = min((size.width - 34) / 1456, (available - Self.footerHeight) / (920 + Self.stackDepth))
        let footer = presentation == .reference ? 43 : max(43, Self.footerHeight + Self.stackDepth * fit)
        let height = available - footer
        zoom = max(0.01, min((size.width - 34) / 1456, height / 920))
        origin = CGPoint(x: size.width / 2 - zoom * 728, y: top + (height - zoom * 920) / 2)
    }

    func position(_ point: CGPoint) -> CGPoint {
        CGPoint(x: (point.x - origin.x) / zoom, y: (point.y - origin.y) / zoom)
    }

    func rect(_ box: CGRect, side: Int) -> CGRect {
        CGRect(x: origin.x + (CGFloat(side * 728) + box.minX) * zoom,
               y: origin.y + box.minY * zoom, width: box.width * zoom, height: box.height * zoom)
    }
}

extension CGContext {
    func paint(_ image: CGImage, at rect: CGRect) {
        saveGState()
        translateBy(x: rect.minX, y: rect.maxY)
        scaleBy(x: 1, y: -1)
        draw(image, in: CGRect(origin: .zero, size: rect.size))
        restoreGState()
    }

    static func canvas(_ size: CGSize, scale: CGFloat) -> CGContext {
        let w = max(1, Int((size.width * scale).rounded()))
        let h = max(1, Int((size.height * scale).rounded()))
        let context = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
            space: CGColorSpace(name: CGColorSpace.sRGB)!,
            bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
        context.translateBy(x: 0, y: CGFloat(h))
        context.scaleBy(x: scale, y: -scale)
        context.interpolationQuality = .high
        return context
    }
}

protocol NativePublication: AnyObject, PageContent, Sendable {
    func publishing(_ insert: FeaturedInsert) throws -> Magazine
}

protocol PageContent {
    func draw(_ page: Int, in context: CGContext) throws
}

final class PrintedPages: PageContent {
    private let issue: Magazine
    private let cache = NSCache<NSString, CGImage>()

    init(_ issue: Magazine) {
        self.issue = issue
        cache.totalCostLimit = 72 * 1024 * 1024
    }

    func bitmap(_ name: String) throws -> CGImage {
        if let hit = cache.object(forKey: name as NSString) { return hit }
        let picture = try image(issue.resource(name), limit: 1840)
        cache.setObject(picture, forKey: name as NSString, cost: picture.height * picture.bytesPerRow)
        return picture
    }

    func draw(_ page: Int, in context: CGContext) throws {
        if let publication = issue.publication {
            try publication.draw(page, in: context)
            return
        }
        if let insert = issue.insert {
            try insert.draw(page, in: context) { try self.bitmap("\($0).png") }
        } else {
            context.paint(try bitmap("\(page).png"), at: SpreadGeometry.page)
        }
        context.saveGState()
        defer { context.restoreGState() }
        context.setBlendMode(.multiply)
        for plate in issue.plates[page] ?? [] {
            context.paint(try bitmap(plate.file), at: plate.frame)
        }
    }
}
