import MetalKit

@MainActor
final class TurnRenderer {
    enum Failure: Error { case unavailable, allocation, render }
    let device: MTLDevice
    let loader: TurnLoader
    private let queue: MTLCommandQueue
    private let paper: MTLRenderPipelineState
    private let cast: MTLRenderPipelineState
    private let depth: MTLDepthStencilState
    private let indices: MTLBuffer
    private let shadow: MTLTexture
    private var depthBuffer: MTLTexture?
    private var textures = [Int: MTLTexture]()
    private var recent = [Int]()

    func clearPages() {
        textures.removeAll()
        recent.removeAll()
    }

    func discard(_ page: Int) {
        textures.removeValue(forKey: page)
        recent.removeAll { $0 == page }
    }

    func trim(around page: Int) {
        let spread = (page-1)/2
        for key in recent where abs((key-1)/2 - spread) > 3 {
            textures.removeValue(forKey: key)
        }
        recent.removeAll { textures[$0] == nil }
    }
    private let flat: [MTLBuffer]

    init() throws {
        guard let gpu = MTLCreateSystemDefaultDevice(), let queue = gpu.makeCommandQueue() else {
            throw Failure.unavailable
        }
        device = gpu
        self.queue = queue
        loader = TurnLoader(queue: queue)
        let library = try gpu.makeLibrary(source: String(contentsOf: asset("Turn.metal"), encoding: .utf8), options: nil)
        func pipeline(_ name: String, shadows: Bool) throws -> MTLRenderPipelineState {
            let desc = MTLRenderPipelineDescriptor()
            desc.vertexFunction = library.makeFunction(name: name + "Vertex")
            desc.fragmentFunction = library.makeFunction(name: name + "Fragment")
            let color = desc.colorAttachments[0]!
            color.pixelFormat = shadows ? .r8Unorm : .bgra8Unorm
            color.isBlendingEnabled = true
            if shadows {
                color.rgbBlendOperation = .max
                color.destinationRGBBlendFactor = .one
            } else {
                desc.depthAttachmentPixelFormat = .depth32Float
                color.destinationRGBBlendFactor = .oneMinusSourceAlpha
                color.destinationAlphaBlendFactor = .oneMinusSourceAlpha
            }
            return try gpu.makeRenderPipelineState(descriptor: desc)
        }
        paper = try pipeline("turn", shadows: false)
        cast = try pipeline("shadow", shadows: true)
        let test = MTLDepthStencilDescriptor()
        test.depthCompareFunction = .lessEqual
        test.isDepthWriteEnabled = true
        let map = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .r8Unorm, width: 728, height: 460, mipmapped: true)
        map.storageMode = .private
        map.usage = [.renderTarget, .shaderRead]
        guard let depth = gpu.makeDepthStencilState(descriptor: test), let shadow = gpu.makeTexture(descriptor: map),
              let indices = gpu.makeBuffer(bytes: TurnMesh.indices, length: TurnMesh.indices.count * 2) else {
            throw Failure.allocation
        }
        self.depth = depth
        self.indices = indices
        self.shadow = shadow
        flat = try [1.0, 0.0].map { t in
            let mesh = TurnMesh.vertices(SheetPose(low: 1, high: 3, progress: t), settings: TurnSettings(), bias: -0.15)
            guard let buffer = gpu.makeBuffer(bytes: mesh, length: mesh.count * MemoryLayout<TurnVertex>.stride) else {
                throw Failure.allocation
            }
            return buffer
        }
    }

    func has(_ page: Int) -> Bool { textures[page] != nil }

    func install(_ texture: MTLTexture, page: Int, keeping: Set<Int>) {
        textures[page] = texture
        recent.removeAll { $0 == page }
        recent.append(page)
        while recent.count > 14, let i = recent.firstIndex(where: { !keeping.contains($0) }) {
            textures.removeValue(forKey: recent.remove(at: i))
        }
    }

    func draw(_ sample: TurnSample, settings: TurnSettings, geometry: SpreadGeometry, raster: TurnRaster,
              into output: MTLTexture, drawable: CAMetalDrawable? = nil) throws {
        if depthBuffer?.width != output.width || depthBuffer?.height != output.height {
            let desc = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .depth32Float, width: output.width,
                                                                height: output.height, mipmapped: false)
            desc.storageMode = .private
            desc.usage = .renderTarget
            depthBuffer = device.makeTexture(descriptor: desc)
        }
        guard let depthBuffer, let command = queue.makeCommandBuffer(), sample.pages.allSatisfy({ has($0) }) else {
            throw Failure.allocation
        }
        let moving = try sample.sheets.enumerated().map { i, sheet in
            let order = sheet.progress < 0.5 ? sample.sheets.count-1-i : i
            let mesh = TurnMesh.vertices(sheet, settings: settings, bias: Float(order) * 0.4)
            guard let buf = device.makeBuffer(bytes: mesh, length: mesh.count * MemoryLayout<TurnVertex>.stride) else {
                throw Failure.allocation
            }
            return buf
        }
        func pass(_ texture: MTLTexture) -> MTLRenderPassDescriptor {
            let desc = MTLRenderPassDescriptor()
            let color = desc.colorAttachments[0]!
            color.texture = texture
            color.loadAction = .clear
            color.storeAction = .store
            color.clearColor = MTLClearColorMake(0,0,0,0)
            return desc
        }
        func triangles(_ encoder: MTLRenderCommandEncoder, _ buffer: MTLBuffer) {
            encoder.setVertexBuffer(buffer, offset: 0, index: 0)
            encoder.drawIndexedPrimitives(type: .triangle, indexCount: TurnMesh.indices.count, indexType: .uint16,
                                          indexBuffer: indices, indexBufferOffset: 0)
        }
        guard let caster = command.makeRenderCommandEncoder(descriptor: pass(shadow)) else { throw Failure.render }
        caster.setRenderPipelineState(cast)
        for (i, sheet) in sample.sheets.enumerated() {
            let rise = min(1, max(0, (Float(sheet.progress) - 0.12) / 0.44))
            let factor = min(rise, Float(sin(.pi * sheet.progress)) / 0.75)
            var opacity = factor * factor * (3 - 2 * factor)
            caster.setFragmentBytes(&opacity, length: 4, index: 0)
            triangles(caster, moving[i])
        }
        caster.endEncoding()
        guard let blit = command.makeBlitCommandEncoder() else { throw Failure.render }
        blit.generateMipmaps(for: shadow)
        blit.endEncoding()
        let desc = pass(output)
        desc.depthAttachment.texture = depthBuffer
        desc.depthAttachment.loadAction = .clear
        desc.depthAttachment.clearDepth = 1
        desc.depthAttachment.storeAction = .dontCare
        guard let encoder = command.makeRenderCommandEncoder(descriptor: desc) else { throw Failure.render }
        encoder.setRenderPipelineState(paper)
        encoder.setDepthStencilState(depth)
        encoder.setFrontFacing(.clockwise)
        let size = geometry.size
        let middle = geometry.origin.y + 460 * geometry.zoom
        var view = SIMD4<Float>(0, Float(1 - 2 * middle / size.height), Float(2 * geometry.zoom / size.width),
                                Float(-2 * geometry.zoom / size.height))
        encoder.setVertexBytes(&view, length: 16, index: 1)
        encoder.setFragmentTexture(shadow, index: 2)
        var sampling = raster.sampling
        var leftInset = Float(raster.left.x / raster.pixels.width)
        encoder.setFragmentBytes(&sampling, length: 16, index: 1)
        encoder.setFragmentBytes(&leftInset, length: 4, index: 2)
        func drawPage(_ mesh: MTLBuffer, _ front: Int, _ back: Int, _ lift: Float) {
            var params = SIMD4<Float>(lift, Float(settings.shadow), Float(settings.transmission), lift > 0 ? 1 : (front == back ? -1 : 0))
            encoder.setFragmentBytes(&params, length: 16, index: 0)
            encoder.setFragmentTexture(textures[front], index: 0)
            encoder.setFragmentTexture(textures[back], index: 1)
            triangles(encoder, mesh)
        }
        drawPage(flat[0], has(sample.left - 1) && sample.left > 1 ? sample.left - 1 : sample.left, sample.left, 0)
        drawPage(flat[1], sample.right, has(sample.right + 1) ? sample.right + 1 : sample.right, 0)
        for (i, sheet) in sample.sheets.enumerated() {
            drawPage(moving[i], sheet.front, sheet.back, Float(sin(.pi * sheet.progress)))
        }
        encoder.endEncoding()
        if let drawable { command.present(drawable) }
        command.commit()
        if drawable == nil {
            command.waitUntilCompleted()
            if command.status != .completed { throw command.error ?? Failure.render }
        }
    }
}
