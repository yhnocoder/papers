import AppKit
import CoreGraphics
import Foundation

struct Frame: Equatable {
    let size: CGSize
    let scale: CGFloat
    let page: Int
    let presentation: Presentation

    var geometry: SpreadGeometry { SpreadGeometry(size, presentation: presentation) }
}

struct PrintedSpread: Sendable {
    let backdrop: CGImage
    let image: CGImage
    var exposure: Exposure?
    var paper: CGImage?

    struct Bands: Sendable {
        let english: CGFloat
        let byline: CGFloat
        let illustration: CGFloat
        let columns: CGFloat
        let continuationBottom: CGFloat
    }

    struct Exposure: Sendable {
        static let left = CGRect(x: 30, y: 55, width: 640, height: 848)
        static let right = left.offsetBy(dx: 2 * (SpreadGeometry.page.width - left.midX), dy: 0)
        let paper: CGImage
        let pixels: CGRect
        let bands: PrintedSpread.Bands
    }
}

final class Press {
    private let oil: CGImage
    private lazy var desk = Desk(oil: oil)
    private lazy var canopy = Canopy(oil: oil)
    private let paper: CGImage
    private let crease: CGImage
    private lazy var stack = PaperStack()
    private var pages: any PageContent
    private var count: Int
    private var background: CGImage?
    private var previous: Frame?
    private var ghosts: [Int: CGImage] = [:]

    init(pages: any PageContent, count: Int) throws {
        self.pages = pages
        self.count = count
        oil = try image("oil.webp")
        paper = try image("paper.webp")
        crease = try image("crease.webp")
    }

    func changeIssue(_ issue: Magazine) {
        pages = PrintedPages(issue)
        count = issue.pages
        ghosts.removeAll()
    }

    private func backdrop(_ frame: Frame) -> CGImage {
        if let previous, let background, previous.size == frame.size, previous.scale == frame.scale,
           previous.presentation == frame.presentation { return background }
        previous = frame
        let wood = desk.render(size: frame.size, scale: frame.scale)
        if frame.presentation.isFullScreen {
            let ctx = CGContext.canvas(frame.size, scale: frame.scale)
            ctx.paint(wood, at: CGRect(origin: .zero, size: frame.size))
            let sunlight = canopy.light(wood, scale: frame.scale, fadeToBlack: frame.presentation == .fullScreen)
            ctx.paint(sunlight, at: CGRect(x: 0, y: 0, width: frame.size.width, height: CGFloat(sunlight.height) / frame.scale))
            shadeDesk(in: ctx, geometry: SpreadGeometry(frame.size, presentation: frame.presentation))
            background = ctx.makeImage()
        } else {
            background = wood
        }
        return background!
    }

    func stock(_ frame: Frame) throws -> PrintedSpread {
        let background = backdrop(frame)
        let ctx = CGContext.canvas(frame.size, scale: frame.scale)
        try book(frame, in: ctx, mode: .stock)
        return PrintedSpread(backdrop: background, image: ctx.makeImage()!)
    }

    func overprint(_ frame: Frame, on stock: PrintedSpread) throws -> PrintedSpread {
        let ctx = CGContext.canvas(frame.size, scale: frame.scale)
        ctx.paint(stock.image, at: CGRect(origin: .zero, size: frame.size))
        try book(frame, in: ctx, mode: .ink)
        return PrintedSpread(backdrop: stock.backdrop, image: ctx.makeImage()!)
    }

    func spread(_ frame: Frame, paperReady: ((PrintedSpread) throws -> Void)? = nil) throws -> PrintedSpread {
        let background = backdrop(frame)
        let ctx = CGContext.canvas(frame.size, scale: frame.scale)
        if let paperReady {
            ctx.saveGState()
            try book(frame, in: ctx, mode: .stock)
            ctx.restoreGState()
            try paperReady(PrintedSpread(backdrop: background, image: ctx.makeImage()!))
            try book(frame, in: ctx, mode: .ink)
        } else {
            try book(frame, in: ctx)
        }
        return PrintedSpread(backdrop: background, image: ctx.makeImage()!)
    }

    func draw(_ frame: Frame) throws -> CGImage {
        let ctx = CGContext.canvas(frame.size, scale: frame.scale)
        ctx.paint(backdrop(frame), at: CGRect(origin: .zero, size: frame.size))
        try book(frame, in: ctx)
        return ctx.makeImage()!
    }

    enum Face { case printed, proof, stock, ink }

    private func book(_ frame: Frame, in ctx: CGContext, mode: Face = .printed) throws {
        let geometry = frame.geometry
        ctx.translateBy(x: geometry.origin.x, y: geometry.origin.y)
        ctx.scaleBy(x: geometry.zoom, y: geometry.zoom)
        if mode != .ink { stack.draw(in: ctx, progress: CGFloat(frame.page - 1) / CGFloat(max(1, count - 2))) }
        try faces(frame.page, in: ctx, mode: mode)
    }


    private func faces(_ page: Int, in ctx: CGContext, mode: Face) throws {
        try Task.checkCancellation()
        try face(page, left: true, in: ctx, mode: mode)
        try Task.checkCancellation()
        ctx.translateBy(x: SpreadGeometry.page.width, y: 0)
        try face(page + 1, left: false, in: ctx, mode: mode)
    }

    private func shadeDesk(in ctx: CGContext, geometry: SpreadGeometry) {
        let width = geometry.size.width
        let space = CGColorSpaceCreateDeviceGray()
        let side = CGGradient(colorSpace: space, colorComponents: [
            0, 0.35,  0, 0.12,  0, 0
        ], locations: [0, 0.43, 1], count: 3)!
        let reach = min(width * 0.25, max(76, geometry.origin.x * 1.25))
        ctx.drawLinearGradient(side, start: .zero, end: CGPoint(x: reach, y: 0), options: [])
        ctx.drawLinearGradient(side, start: CGPoint(x: width, y: 0), end: CGPoint(x: width - reach, y: 0), options: [])
    }

    private func ghost(_ page: Int) throws -> CGImage {
        if let ghost = ghosts[page] { return ghost }
        let ctx = CGContext.canvas(SpreadGeometry.page.size, scale: 0.5)
        try pages.draw(page, in: ctx)
        let ghost = ctx.makeImage()!
        ghosts = ghosts.filter { abs($0.key - page) <= 6 }
        ghosts[page] = ghost
        return ghost
    }

    func paper(for frame: Frame, bands: PrintedSpread.Bands) throws -> PrintedSpread.Exposure {
        let geometry = frame.geometry
        let scale = CGAffineTransform(scaleX: frame.scale, y: frame.scale)
        let bodies = [PrintedSpread.Exposure.left, PrintedSpread.Exposure.right].map {
            geometry.rect($0, side: 0).applying(scale).integral
        }
        let pixels = bodies[0].union(bodies[1])
        let ctx = CGContext.canvas(pixels.size, scale: 1)
        // Keep both pages on one timeline without painting over the binding.
        ctx.translateBy(x: -pixels.minX, y: -pixels.minY)
        ctx.clip(to: bodies)
        ctx.translateBy(x: geometry.origin.x * frame.scale, y: geometry.origin.y * frame.scale)
        ctx.scaleBy(x: geometry.zoom * frame.scale, y: geometry.zoom * frame.scale)
        try faces(frame.page, in: ctx, mode: .proof)
        return .init(paper: ctx.makeImage()!, pixels: pixels, bands: bands)
    }

    func face(_ page: Int, left: Bool, in ctx: CGContext, mode: Face = .printed) throws {
        guard page <= count else { return }
        ctx.saveGState()
        defer { ctx.restoreGState() }
        let rect = SpreadGeometry.page
        if left {
            ctx.translateBy(x: 728, y: 0)
            ctx.scaleBy(x: -1, y: 1)
        }
        ctx.move(to: CGPoint(x: 0, y: 4))
        ctx.addCurve(to: CGPoint(x: 22, y: 0), control1: CGPoint(x: 0, y: 1.8), control2: CGPoint(x: 10, y: 0))
        ctx.addArc(tangent1End: CGPoint(x: 728, y: 0), tangent2End: CGPoint(x: 728, y: 920), radius: 9)
        ctx.addArc(tangent1End: CGPoint(x: 728, y: 920), tangent2End: CGPoint(x: 0, y: 920), radius: 9)
        ctx.addLine(to: CGPoint(x: 22, y: 920))
        ctx.addCurve(to: CGPoint(x: 0, y: 915), control1: CGPoint(x: 10, y: 920), control2: CGPoint(x: 0, y: 918))
        ctx.closePath()
        ctx.clip()
        if left {
            ctx.translateBy(x: 728, y: 0)
            ctx.scaleBy(x: -1, y: 1)
        }
        if mode != .ink {
            ctx.setFillColor(CGColor(srgbRed: 244/255, green: 240/255, blue: 230/255, alpha: 1))
            ctx.fill(rect)
            for y in stride(from: 0, to: 920, by: 418) {
                for x in [0, 418] {
                    ctx.paint(paper, at: CGRect(x: x, y: y, width: 418, height: 418))
                }
            }
            ctx.paint(crease, at: CGRect(x: left ? 692 : -36, y: 0, width: 48, height: 920))
        }
        if mode == .stock { return }
        if mode == .printed || mode == .ink { try pages.draw(page, in: ctx) }
        let reverse = page + (left ? -1 : 1)
        if reverse > 0 && reverse <= count {
            ctx.saveGState()
            ctx.translateBy(x: 728, y: 0)
            ctx.scaleBy(x: -1, y: 1)
            ctx.setBlendMode(.multiply)
            ctx.setAlpha(0.045)
            ctx.paint(try ghost(reverse), at: rect)
            ctx.restoreGState()
        }
        let stops: [CGFloat] = left ? [0,120,260,400,510,590,650,685,708,728] : [0,80,110,330,510,728]
        let strengths: [CGFloat] = left ? [0.075,0.062,0.045,0.026,0.016,0.026,0.04,0.058,0.085,0.105] : [0,0.004,0.012,0.03,0.052,0.072]
        let colors = strengths.map { CGColor(srgbRed: 46/255, green: 34/255, blue: 18/255, alpha: $0) }
        let gradient = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: colors as CFArray,
                                  locations: stops.map { $0/728 })!
        ctx.drawLinearGradient(gradient, start: .zero, end: CGPoint(x: 728, y: 0), options: [])
    }
}

actor Studio {
    private var press: Press?
    private var date: String?
    private var publication: (any NativePublication)?

    private struct OpeningPages: PageContent {
        let date: String
        func draw(_ page: Int, in ctx: CGContext) throws {
            guard page == 1 else { return }
            NSGraphicsContext.saveGraphicsState()
            NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: true)
            defer { NSGraphicsContext.restoreGraphicsState() }
            let fonts = try TypesetFonts.shared.get()
            let font = CTFontCreateWithFontDescriptor(fonts.roman, 27.5, nil)
            IssueCover(date: date).draw(in: SpreadGeometry.page, reading: false, context: ctx, font: font, fullPage: true)
        }
    }

    func preview(_ frame: Frame, date: String, cover: Bool,
                 show: @MainActor @Sendable (PrintedSpread) -> Void) async throws {
        try Task.checkCancellation()
        let press = try Press(pages: OpeningPages(date: date), count: 2)
        self.press = press
        let paper = try press.stock(frame)
        await show(paper)
        guard cover else { return }
        try Task.checkCancellation()
        let printed = try press.overprint(frame, on: paper)
        await show(printed)
    }

    func preview(_ frame: Frame, issue: Magazine, stock: PrintedSpread) throws -> PrintedSpread? {
        try Task.checkCancellation()
        guard let press, date == nil else { return nil }
        press.changeIssue(issue)
        return try press.overprint(frame, on: stock)
    }

    func render(_ frame: Frame, issue: Magazine, reveal: Bool, developing: Bool = false,
                paperReady: (@MainActor @Sendable (PrintedSpread) -> Void)? = nil) throws -> PrintedSpread {
        try Task.checkCancellation()
        if press == nil { press = try Press(pages: PrintedPages(issue), count: issue.pages) }
        else if date != issue.date || publication !== issue.publication { press?.changeIssue(issue) }
        publication = issue.publication
        date = issue.date
        var spread: PrintedSpread
        if let paperReady {
            spread = try press!.spread(frame) { paper in
                try Task.checkCancellation()
                Task { @MainActor in paperReady(paper) }
            }
        } else if developing {
            var paper: CGImage?
            spread = try press!.spread(frame) { paper = $0.image }
            spread.paper = paper
        } else {
            spread = try press!.spread(frame)
        }
        if reveal, let bands = try (issue.publication as? TypesetPages)?.inkBands(on: frame.page) {
            try Task.checkCancellation()
            spread.exposure = try press!.paper(for: frame, bands: bands)
        }
        return spread
    }
}
