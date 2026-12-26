import AppKit
import Metal

@MainActor
final class InkRenderer {
    let device: MTLDevice
    private let queue: MTLCommandQueue
    private let map: MTLComputePipelineState
    private let develop: MTLComputePipelineState

    struct Plate {
        let map: MTLTexture
        let blank: MTLTexture
        let printed: MTLTexture
    }

    init() throws {
        guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else {
            throw TurnRenderer.Failure.unavailable
        }
        self.device = device
        self.queue = queue
        let source = try String(contentsOf: asset("Ink.metal"), encoding: .utf8)
        let library = try device.makeLibrary(source: source, options: nil)
        guard let timing = library.makeFunction(name: "developMap"), let ink = library.makeFunction(name: "develop") else {
            throw TurnRenderer.Failure.render
        }
        map = try device.makeComputePipelineState(function: timing)
        develop = try device.makeComputePipelineState(function: ink)
    }

    private func encode(_ pipeline: MTLComputePipelineState, textures: [MTLTexture],
                        value: some BitwiseCopyable, drawable: CAMetalDrawable? = nil) throws -> MTLCommandBuffer {
        guard let command = queue.makeCommandBuffer(), let encoder = command.makeComputeCommandEncoder() else {
            throw TurnRenderer.Failure.render
        }
        encoder.setComputePipelineState(pipeline)
        for (index, texture) in textures.enumerated() { encoder.setTexture(texture, index: index) }
        withUnsafeBytes(of: value) { encoder.setBytes($0.baseAddress!, length: $0.count, index: 0) }
        encoder.dispatchThreads(MTLSize(width: textures[0].width, height: textures[0].height, depth: 1),
                                threadsPerThreadgroup: MTLSize(width: pipeline.threadExecutionWidth, height: 8, depth: 1))
        encoder.endEncoding()
        if let drawable { command.present(drawable) }
        command.commit()
        return command
    }

    func prepare(_ image: CGImage, exposure: PrintedSpread.Exposure) throws -> Plate {
        let area = exposure.pixels
        let width = Int(area.width)
        let height = Int(area.height)
        let desc = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .bgra8Unorm, width: width,
                                                            height: height, mipmapped: false)
        desc.storageMode = .shared
        desc.usage = .shaderRead
        func upload(_ source: CGImage, offset: CGPoint = .zero) throws -> MTLTexture {
            guard offset.x >= 0, offset.y >= 0, Int(offset.x) + width <= source.width, Int(offset.y) + height <= source.height,
                  let texture = device.makeTexture(descriptor: desc),
                  let data = source.dataProvider?.data, let bytes = CFDataGetBytePtr(data) else {
                throw TurnRenderer.Failure.allocation
            }
            let start = Int(offset.y) * source.bytesPerRow + Int(offset.x) * 4
            texture.replace(region: MTLRegionMake2D(0, 0, width, height), mipmapLevel: 0,
                            withBytes: bytes.advanced(by: start), bytesPerRow: source.bytesPerRow)
            return texture
        }
        let blank = try upload(exposure.paper)
        let printed = try upload(image, offset: area.origin)
        desc.pixelFormat = .r16Float
        desc.storageMode = .private
        desc.usage = [.shaderWrite, .shaderRead]
        guard let field = device.makeTexture(descriptor: desc) else { throw TurnRenderer.Failure.allocation }
        let bands = exposure.bands
        let body = PrintedSpread.Exposure.left
        let spread = body.union(PrintedSpread.Exposure.right)
        let layout = SIMD8<Float>(Float(bands.english), Float(bands.byline), Float(bands.illustration), Float(bands.columns),
                                  Float(spread.width / body.width), Float(body.minY), Float(body.height), Float(bands.continuationBottom))
        _ = try encode(map, textures: [field], value: layout)
        return Plate(map: field, blank: blank, printed: printed)
    }

    @discardableResult
    func draw(_ plate: Plate, progress: Float, into output: MTLTexture, drawable: CAMetalDrawable? = nil) throws -> MTLCommandBuffer {
        try encode(develop, textures: [plate.map, plate.blank, plate.printed, output], value: progress, drawable: drawable)
    }
}

@MainActor
final class InkReveal: NSObject {
    static let duration: TimeInterval = 1.5
    private let renderer: InkRenderer
    private var plate: InkRenderer.Plate?
    private var link: CADisplayLink?
    private var layer: CAMetalLayer?
    private var start: TimeInterval = 0
    var active: Bool { link != nil }

    init(renderer: InkRenderer) { self.renderer = renderer }

    func show(_ image: CGImage, exposure: PrintedSpread.Exposure, in reader: Reader, scale: CGFloat) {
        stop()
        guard let host = reader.layer, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return }
        do {
            plate = try renderer.prepare(image, exposure: exposure)
        } catch {
            NSLog("Featured: %@", String(describing: error))
            return
        }
        let paper = CALayer()
        paper.contents = exposure.paper
        paper.contentsScale = scale
        paper.frame = exposure.pixels.applying(CGAffineTransform(scaleX: 1/scale, y: 1/scale))
        let layer = CAMetalLayer()
        layer.device = renderer.device
        layer.colorspace = CGColorSpace(name: CGColorSpace.sRGB)
        layer.pixelFormat = .bgra8Unorm
        layer.framebufferOnly = false
        layer.isOpaque = false
        layer.frame = paper.bounds
        layer.contentsScale = scale
        layer.drawableSize = exposure.pixels.size
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        paper.addSublayer(layer)
        host.addSublayer(paper)
        CATransaction.commit()
        self.layer = layer
        start = CACurrentMediaTime()
        let display = reader.displayLink(target: self, selector: #selector(tick(_:)))
        display.add(to: .main, forMode: .common)
        link = display
    }

    @objc private func tick(_ sender: CADisplayLink) {
        let progress = (sender.targetTimestamp - start) / Self.duration
        guard progress < 1, let plate, let drawable = layer?.nextDrawable() else { stop(); return }
        do {
            try renderer.draw(plate, progress: Float(max(0, progress)), into: drawable.texture, drawable: drawable)
        } catch {
            stop()
        }
    }

    func stop() {
        link?.invalidate()
        link = nil
        layer?.superlayer?.removeFromSuperlayer()
        layer = nil
        plate = nil
    }
}
