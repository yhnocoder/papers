import CoreGraphics
import Foundation
import Metal

struct TurnRaster: Equatable, Sendable {
    let scale: CGFloat
    let left: CGPoint
    let right: CGPoint
    let pixels: CGSize

    init(_ geometry: SpreadGeometry, backing: CGFloat) {
        let zoom = min(2.5, geometry.zoom * backing)
        scale = zoom
        let size = SpreadGeometry.page.size
        let spine = geometry.size.width * backing / 2
        let y = geometry.origin.y * backing
        let x = spine - size.width * zoom
        left = CGPoint(x: x - floor(x), y: y - floor(y))
        right = CGPoint(x: spine - floor(spine), y: left.y)
        pixels = CGSize(width: ceil(size.width * zoom + max(left.x, right.x)), height: ceil(size.height * zoom + left.y))
    }

    func canvas(left side: Bool, paper: CGImage? = nil) -> CGContext {
        let ctx = CGContext.canvas(pixels, scale: 1)
        if let paper { ctx.paint(paper, at: CGRect(origin: .zero, size: pixels)) }
        let origin = side ? left : right
        ctx.translateBy(x: origin.x, y: origin.y)
        ctx.scaleBy(x: scale, y: scale)
        return ctx
    }

    var sampling: SIMD4<Float> {
        let size = SpreadGeometry.page.size
        return SIMD4(Float(size.width * scale / pixels.width), Float(size.height * scale / pixels.height),
                     Float(right.x / pixels.width), Float(left.y / pixels.height))
    }
}

actor TurnLoader {
    private struct Blank: PageContent {
        func draw(_ page: Int, in context: CGContext) {}
    }

    private let queue: MTLCommandQueue
    private var current: TurnRaster?
    private var stock = [Bool: CGImage]()

    init(queue: MTLCommandQueue) { self.queue = queue }

    @concurrent private static func ink(_ page: Int, issue: Magazine, paper: CGImage, raster: TurnRaster,
                                       concealed: Bool, ribbons: [CGPoint]) async throws -> CGImage {
        let ctx = raster.canvas(left: !page.isMultiple(of: 2), paper: paper)
        if concealed {
            var header = SpreadGeometry.page
            header.size.height = PrintedSpread.Exposure.left.minY
            ctx.clip(to: header)
        }
        try PrintedPages(issue).draw(page, in: ctx)
        for point in ribbons {
            ctx.saveGState()
            ctx.translateBy(x: point.x, y: point.y)
            TitleMark.ribbon(in: ctx)
            ctx.restoreGState()
        }
        return ctx.makeImage()!
    }

    func load(_ page: Int, issue: Magazine, raster: TurnRaster, concealed: Bool = false, ribbons: [CGPoint] = []) async throws -> sending MTLTexture {
        let left = !page.isMultiple(of: 2)
        if current != raster {
            stock.removeAll()
            current = raster
        }
        if stock[left] == nil {
            let paper = try Press(pages: Blank(), count: 2)
            let ctx = raster.canvas(left: left)
            try paper.face(left ? 1 : 2, left: left, in: ctx)
            stock[left] = ctx.makeImage()
        }
        let image = try await Self.ink(page, issue: issue, paper: stock[left]!, raster: raster, concealed: concealed, ribbons: ribbons)
        let desc = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .bgra8Unorm, width: image.width,
                                                            height: image.height, mipmapped: true)
        desc.usage = .shaderRead
        desc.storageMode = .shared
        guard let texture = queue.device.makeTexture(descriptor: desc), let pixels = image.dataProvider?.data,
              let ptr = CFDataGetBytePtr(pixels), let command = queue.makeCommandBuffer(),
              let blit = command.makeBlitCommandEncoder() else { throw TurnRenderer.Failure.allocation }
        texture.replace(region: MTLRegionMake2D(0, 0, image.width, image.height), mipmapLevel: 0,
                        withBytes: ptr, bytesPerRow: image.bytesPerRow)
        blit.generateMipmaps(for: texture)
        blit.endEncoding()
        command.commit()
        return texture
    }
}
