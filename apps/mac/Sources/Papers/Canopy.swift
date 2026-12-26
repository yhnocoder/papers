import CoreGraphics
import Foundation

struct Canopy {
    private let grain: [UInt8]
    private let tile = 1024

    init(oil: CGImage) {
        var pixels = [UInt8](repeating: 0, count: tile * tile)
        pixels.withUnsafeMutableBytes { [tile] storage in
            let ctx = CGContext(data: storage.baseAddress, width: tile, height: tile, bitsPerComponent: 8,
                                bytesPerRow: tile, space: CGColorSpaceCreateDeviceGray(), bitmapInfo: 0)!
            ctx.interpolationQuality = .high
            ctx.draw(oil, in: CGRect(x: 0, y: 0, width: tile, height: tile))
        }
        grain = pixels
    }

    func light(_ desk: CGImage, scale: CGFloat, fadeToBlack: Bool) -> CGImage {
        let width = desk.width
        let height = min(desk.height, Int(ceil(190 * scale)))
        let size = CGSize(width: CGFloat(width) / scale, height: CGFloat(height) / scale)
        let ctx = CGContext.canvas(size, scale: scale)
        ctx.paint(desk, at: CGRect(x: 0, y: 0, width: size.width, height: CGFloat(desk.height) / scale))
        let foliage = shadows(size: size, scale: scale)
        let data = ctx.data!.assumingMemoryBound(to: UInt8.self)
        let mask = foliage.data!.assumingMemoryBound(to: UInt8.self)
        let step = 1 / Float(scale)
        for row in 0..<height {
            let y = Float(row) * step
            let blend = 1 - smooth((y - 60) / 130)
            let gy = Int(y * 2) * tile
            for column in 0..<width {
                let x = Float(column) * step
                let i = row * ctx.bytesPerRow + column * 4
                let p = gy + Int(x * 2) % tile
                let pigment = (Float(grain[p]) - 128) / 32
                let relief = (Float(grain[p + tile + 1]) - Float(grain[p])) / 24
                let ridges = 0.48 * pigment + 0.74 * relief
                let u = (x + 1.38 * y + ridges * 6) / Float(size.width)
                let shaft = bell((u - 0.145) / 0.105) + 0.61 * bell((u - 0.37) / 0.044)
                          + 0.38 * bell((u - 0.70) / 0.09) + 0.74 * bell((u - 0.925) / 0.054)
                let occlusion = Float(mask[row * foliage.bytesPerRow + column * 4]) / 255
                let sun = shaft * (1 - 0.57 * occlusion)
                let edge = fadeToBlack ? smooth((y - 1) / max(7, 26 + 4 * occlusion - 7 * sun + 4 * ridges)) : 1
                let shine = sun * max(0, 1 + 0.46 * ridges)
                let tint = 0.90 - 0.085 * occlusion + 0.10 * sun + 0.085 * ridges
                let base = SIMD3<Float>(Float(data[i]), Float(data[i+1]), Float(data[i+2]))
                let shadow = SIMD3<Float>(5, 2, -2) * (1 - sun)
                let lit = base * tint + shadow + SIMD3<Float>(14, 30, 41) * shine
                let result = base + (lit * edge - base) * blend
                data[i] = UInt8(clamping: Int(result.x))
                data[i+1] = UInt8(clamping: Int(result.y))
                data[i+2] = UInt8(clamping: Int(result.z))
            }
        }
        return ctx.makeImage()!
    }

    private func bell(_ x: Float) -> Float {
        let d = max(0, 1 - x * x * 0.42)
        return d * d * d
    }

    private func smooth(_ x: Float) -> Float {
        let t = max(0, min(1, x))
        return t * t * (3 - 2 * t)
    }

    private func shadows(size: CGSize, scale: CGFloat) -> CGContext {
        let ctx = CGContext.canvas(size, scale: scale)
        ctx.setFillColor(gray: 1, alpha: 1)
        func twig(x: CGFloat, y: CGFloat, angle: CGFloat, length: CGFloat, blur: CGFloat) {
            ctx.saveGState()
            ctx.translateBy(x: x, y: y - 500)
            ctx.rotate(by: angle)
            ctx.scaleBy(x: length / 160, y: length / 160)
            ctx.setShadow(offset: CGSize(width: 0, height: -500 * scale), blur: blur * scale,
                          color: CGColor(gray: 1, alpha: 1))
            ctx.beginTransparencyLayer(auxiliaryInfo: nil)
            ctx.move(to: .zero)
            ctx.addCurve(to: CGPoint(x: 160, y: 0), control1: CGPoint(x: 42, y: -16), control2: CGPoint(x: 104, y: 9))
            ctx.addCurve(to: CGPoint(x: 0, y: 5), control1: CGPoint(x: 106, y: 10), control2: CGPoint(x: 45, y: -12))
            ctx.fillPath()
            func leaf(_ x: CGFloat, _ y: CGFloat, _ angle: CGFloat, _ w: CGFloat, _ h: CGFloat) {
                ctx.saveGState()
                ctx.translateBy(x: x, y: y)
                ctx.rotate(by: angle)
                ctx.scaleBy(x: w, y: h)
                ctx.move(to: .zero)
                ctx.addCurve(to: CGPoint(x: 1, y: -0.2), control1: CGPoint(x: 0.35, y: -0.89), control2: CGPoint(x: 0.64, y: -0.48))
                ctx.addCurve(to: .zero, control1: CGPoint(x: 0.77, y: -0.08), control2: CGPoint(x: 0.41, y: 1.14))
                ctx.fillPath()
                ctx.restoreGState()
            }
            leaf(25, -3, 1.28, 65, 25)
            leaf(53, -3, -0.63, 78, 23)
            leaf(70, -2, 0.98, 74, 21)
            leaf(94, 0, 0.51, 59, 17)
            leaf(112, 2, -0.48, 64, 17)
            leaf(141, 1, 0.24, 78, 20)
            ctx.endTransparencyLayer()
            ctx.restoreGState()
        }
        twig(x: -24, y: 18, angle: -0.04, length: 167, blur: 10)
        twig(x: size.width * 0.22, y: -58, angle: 2.42, length: 136, blur: 16)
        twig(x: size.width * 0.34, y: -86, angle: 0.85, length: 144, blur: 14)
        twig(x: size.width * 0.76, y: -24, angle: 2.94, length: 210, blur: 10)
        twig(x: size.width + 28, y: 83, angle: 3.59, length: 175, blur: 13)
        return ctx
    }
}
