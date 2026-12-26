import CoreGraphics
import Foundation
import Metal

actor TurnLoader {
    private struct Blank: PageContent {
        func draw(_ page: Int, in context: CGContext) {}
    }

    private let queue: MTLCommandQueue
    private var stock = [Bool: CGImage]()

    init(queue: MTLCommandQueue) { self.queue = queue }

    @concurrent private static func ink(_ page: Int, issue: Magazine, paper: CGImage,
                                       concealed: Bool, ribbons: [CGPoint]) async throws -> CGImage {
        let ctx = CGContext.canvas(SpreadGeometry.page.size, scale: 2)
        ctx.paint(paper, at: SpreadGeometry.page)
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

    func load(_ page: Int, issue: Magazine, concealed: Bool = false, ribbons: [CGPoint] = []) async throws -> sending MTLTexture {
        let left = !page.isMultiple(of: 2)
        if stock[left] == nil {
            let paper = try Press(pages: Blank(), count: 2)
            let ctx = CGContext.canvas(SpreadGeometry.page.size, scale: 2)
            try paper.face(left ? 1 : 2, left: left, in: ctx)
            stock[left] = ctx.makeImage()
        }
        let image = try await Self.ink(page, issue: issue, paper: stock[left]!, concealed: concealed, ribbons: ribbons)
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
