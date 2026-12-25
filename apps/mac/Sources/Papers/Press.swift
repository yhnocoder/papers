import CoreGraphics
import Foundation

struct Frame: Equatable {
    let size: CGSize
    let scale: CGFloat
    let page: Int
    let presentation: Presentation

    var geometry: SpreadGeometry { SpreadGeometry(size, presentation: presentation) }
}

final class Press {
    private let oil: CGImage
    private lazy var desk = Desk(oil: oil)
    private lazy var canopy = Canopy(oil: oil)
    private var sunlight: CGImage?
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

    func draw(_ frame: Frame) throws -> CGImage {
        let geometry = frame.geometry
        if frame.size != previous?.size || frame.scale != previous?.scale {
            background = desk.render(size: frame.size, scale: frame.scale)
            sunlight = nil
        }
        if previous?.presentation != frame.presentation { sunlight = nil }
        previous = frame
        let ctx = CGContext.canvas(frame.size, scale: frame.scale)
        ctx.paint(background!, at: CGRect(origin: .zero, size: frame.size))
        if frame.presentation.isFullScreen {
            if sunlight == nil {
                sunlight = canopy.light(background!, scale: frame.scale, fadeToBlack: frame.presentation == .fullScreen)
            }
            if let sunlight {
                ctx.paint(sunlight, at: CGRect(x: 0, y: 0, width: frame.size.width, height: CGFloat(sunlight.height) / frame.scale))
            }
            shadeDesk(in: ctx, geometry: geometry)
        }
        ctx.translateBy(x: geometry.origin.x, y: geometry.origin.y)
        ctx.scaleBy(x: geometry.zoom, y: geometry.zoom)
        stack.draw(in: ctx, progress: CGFloat(frame.page - 1) / CGFloat(max(1, count - 2)))
        try Task.checkCancellation()
        try face(frame.page, left: true, in: ctx)
        try Task.checkCancellation()
        ctx.translateBy(x: 728, y: 0)
        try face(frame.page + 1, left: false, in: ctx)
        return ctx.makeImage()!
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

    func face(_ page: Int, left: Bool, in ctx: CGContext) throws {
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
        ctx.setFillColor(CGColor(srgbRed: 244/255, green: 240/255, blue: 230/255, alpha: 1))
        ctx.fill(rect)
        for y in stride(from: 0, to: 920, by: 418) {
            for x in [0, 418] {
                ctx.paint(paper, at: CGRect(x: x, y: y, width: 418, height: 418))
            }
        }
        ctx.paint(crease, at: CGRect(x: left ? 692 : -36, y: 0, width: 48, height: 920))
        try pages.draw(page, in: ctx)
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
    func render(_ frame: Frame, issue: Magazine) throws -> CGImage {
        try Task.checkCancellation()
        if press == nil { press = try Press(pages: PrintedPages(issue), count: issue.pages) }
        else if date != issue.date { press?.changeIssue(issue) }
        date = issue.date
        return try press!.draw(frame)
    }
}
