import CoreGraphics
import Foundation
import ImageIO

struct Magazine: Decodable, Sendable {
    struct Article: Decodable {
        let title: String
        let page: Int
        let summary: String
        let figure: String?
    }
    struct Paper: Decodable {
        let id: String
        let title: String
    }
    struct Plate: Decodable {
        let file: String
        let frame: CGRect
        let label: String
        let caption: String
    }
    struct Link: Decodable {
        let frame: CGRect
        let target: Int
    }

    let date: String
    let pages: Int
    let sections: [String: Int]
    let articles: [Article]
    let featuredCount: Int
    let relatedCount: Int
    let relatedLast: Int?
    let plates: [Int: [Plate]]
    let links: [Int: [Link]]
    let dropped: [Paper]

    static func load() throws -> Self {
        let data = try Data(contentsOf: asset("Pages/issue.json"))
        return try JSONDecoder().decode(Self.self, from: data)
    }

    func spread(_ page: Int) -> Int {
        (min(max(page, 1), pages) - 1) / 2 * 2 + 1
    }
}

func asset(_ name: String) -> URL {
    Bundle.main.resourceURL!.appending(path: name)
}

func image(_ name: String, limit: Int? = nil) throws -> CGImage {
    let url = asset(name)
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
    let size: CGSize
    let zoom: CGFloat
    let origin: CGPoint

    init(_ size: CGSize, presentation: Presentation) {
        self.size = size
        let top = presentation.topMargin
        let height = size.height - top - 43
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
        let picture = try image("Pages/\(name)", limit: 1840)
        cache.setObject(picture, forKey: name as NSString, cost: picture.height * picture.bytesPerRow)
        return picture
    }

    func draw(_ page: Int, in context: CGContext) throws {
        context.paint(try bitmap("\(page).png"), at: SpreadGeometry.page)
        context.saveGState()
        defer { context.restoreGState() }
        context.setBlendMode(.multiply)
        for plate in issue.plates[page] ?? [] {
            context.paint(try bitmap(plate.file), at: plate.frame)
        }
    }
}
