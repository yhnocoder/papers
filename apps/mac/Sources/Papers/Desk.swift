import CoreGraphics
import Foundation
import MetalKit

nonisolated final class Desk {
    private let paint: Paint?
    private let colorSpace = CGColorSpace(name: CGColorSpace.sRGB)!
    private let alpha = CGImageAlphaInfo.premultipliedLast.rawValue

    init(oil: CGImage) {
        paint = Paint(oil: oil)
    }

    func render(size: CGSize, scale: CGFloat) -> CGImage {
        let width = max(1, Int((size.width * scale).rounded()))
        let height = max(1, Int((size.height * scale).rounded()))
        let viewport = SIMD3(Float(size.width), Float(size.height), Float(scale))
        if let pixels = paint?.render(width: width, height: height, viewport: viewport),
           let provider = CGDataProvider(data: pixels as CFData),
           let image = CGImage(
               width: width, height: height, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: width * 4,
               space: colorSpace, bitmapInfo: CGBitmapInfo(rawValue: alpha), provider: provider,
               decode: nil, shouldInterpolate: true, intent: .defaultIntent
           ) {
            return image
        }

        let context = CGContext(
            data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
            space: colorSpace, bitmapInfo: alpha
        )!
        let gradient = CGGradient(colorSpace: colorSpace, colorComponents: [
            84 / 255, 71 / 255, 58 / 255, 1,
            59 / 255, 50 / 255, 41 / 255, 1,
            35 / 255, 30 / 255, 24 / 255, 1,
        ], locations: [0, 0.44, 1], count: 3)!
        context.translateBy(x: 0.64 * CGFloat(width), y: 0.88 * CGFloat(height))
        context.scaleBy(x: 1.1 * CGFloat(width), y: 0.95 * CGFloat(height))
        context.drawRadialGradient(
            gradient, startCenter: .zero, startRadius: 0, endCenter: .zero, endRadius: 1,
            options: .drawsAfterEndLocation
        )
        return context.makeImage()!
    }
}

nonisolated private struct Paint {
    let queue: MTLCommandQueue
    let pipeline: MTLComputePipelineState
    let oil: MTLTexture

    init?(oil: CGImage) {
        guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue() else { return nil }
        self.queue = queue
        do {
            let library: MTLLibrary
            if let url = Bundle.main.url(forResource: "Desk", withExtension: "metallib") {
                library = try device.makeLibrary(URL: url)
            } else if let url = Bundle.main.url(forResource: "Desk", withExtension: "metal") {
                library = try device.makeLibrary(source: String(contentsOf: url, encoding: .utf8), options: nil)
            } else {
                return nil
            }
            guard let kernel = library.makeFunction(name: "desk") else { return nil }
            pipeline = try device.makeComputePipelineState(function: kernel)
            self.oil = try MTKTextureLoader(device: device).newTexture(
                cgImage: oil, options: [.SRGB: false, .generateMipmaps: true, .origin: MTKTextureLoader.Origin.topLeft]
            )
        } catch {
            NSLog("Desk: %@", error.localizedDescription)
            return nil
        }
    }

    func render(width: Int, height: Int, viewport: SIMD3<Float>) -> Data? {
        let length = width * height * 4
        guard length <= queue.device.maxBufferLength,
              let output = queue.device.makeBuffer(length: length, options: .storageModeShared),
              let command = queue.makeCommandBuffer(),
              let encoder = command.makeComputeCommandEncoder() else { return nil }
        encoder.setComputePipelineState(pipeline)
        encoder.setTexture(oil, index: 0)
        encoder.setBuffer(output, offset: 0, index: 0)
        var viewport = viewport
        encoder.setBytes(&viewport, length: MemoryLayout.size(ofValue: viewport), index: 1)
        encoder.dispatchThreads(
            MTLSize(width: width, height: height, depth: 1),
            threadsPerThreadgroup: MTLSize(width: pipeline.threadExecutionWidth, height: 8, depth: 1)
        )
        encoder.endEncoding()
        command.commit()
        command.waitUntilCompleted()
        guard command.status == .completed else { return nil }
        return Data(bytesNoCopy: output.contents(), count: length, deallocator: .custom { [output] _, _ in
            withExtendedLifetime(output) {}
        })
    }
}
