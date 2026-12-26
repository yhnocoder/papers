import CoreGraphics
import Foundation

nonisolated final class PaperStack: Sendable {
    private let left: [Sheet]
    private let right: [Sheet]

    private static let edges: [[Int8]] = {
        guard let url = Bundle.main.url(forResource: "Edges", withExtension: "bin"),
              let samples = try? Data(contentsOf: url), samples.count == 4 * 1774 else {
            preconditionFailure("Missing or invalid Edges.bin")
        }
        return stride(from: 0, to: samples.count, by: 1774).map { start in
            samples[start..<(start + 1774)].map { Int8(bitPattern: $0) }
        }
    }()

    init() {
        left = Self.sheets(seed: 23, edges: Self.edges)
        right = Self.sheets(seed: 7, edges: Self.edges)
    }

    static func outline(_ bounds: CGRect) -> CGPath {
        let paper = bounds.insetBy(dx: 3, dy: 3)
        let path = CGMutablePath()
        path.move(to: paper.origin)
        for (side, strip) in edges.enumerated() {
            let length = side.isMultiple(of: 2) ? paper.width : paper.height
            for i in 0..<Int(length) {
                let q = (i * 4 + side * 997) % (2 * strip.count)
                let raw = CGFloat(strip[q < strip.count ? q : 2 * strip.count - 1 - q])
                let v = (raw > 2 ? 2 + (raw - 2) * 0.35 : raw) / 4
                let at = CGFloat(i)
                switch side {
                case 0: path.addLine(to: CGPoint(x: paper.minX + at, y: paper.minY - v))
                case 1: path.addLine(to: CGPoint(x: paper.maxX + v, y: paper.minY + at))
                case 2: path.addLine(to: CGPoint(x: paper.maxX - at, y: paper.maxY + v))
                default: path.addLine(to: CGPoint(x: paper.minX - v, y: paper.maxY - at))
                }
            }
        }
        path.closeSubpath()
        return path
    }

    func draw(in context: CGContext, progress: CGFloat) {
        let margins = [
            CGRect(x: -100, y: -100, width: 1656, height: 120),
            CGRect(x: -100, y: 20, width: 120, height: 880),
            CGRect(x: 1436, y: 20, width: 120, height: 880),
            CGRect(x: -100, y: 900, width: 1656, height: 120)
        ]
        for margin in margins where margin.intersects(context.boundingBoxOfClipPath) {
            context.saveGState()
            context.setShouldAntialias(false)
            context.clip(to: margin)
            context.setShouldAntialias(true)
            drawShadow(in: context)
            if margin.contains(CGPoint(x: 728, y: 919)) { drawSpineShadow(in: context) }
            if margin.minX < 728 { draw(left, in: context, direction: -1, thickness: progress) }
            if margin.maxX > 728 { draw(right, in: context, direction: 1, thickness: 1 - progress) }
            context.restoreGState()
        }
    }

    private func drawShadow(in context: CGContext) {
        let frame = CGRect(x: -10, y: 6, width: 1476, height: 919)
        let scale = abs(context.ctm.a)
        context.saveGState()
        context.addRect(context.boundingBoxOfClipPath)
        context.addPath(CGPath(roundedRect: frame, cornerWidth: 10, cornerHeight: 10, transform: nil))
        context.clip(using: .evenOdd)
        context.setFillColor(gray: 0, alpha: 1)
        func shadow(y: CGFloat, radius: CGFloat, inset: CGFloat, alpha: CGFloat) {
            let rect = frame.insetBy(dx: inset, dy: inset)
            context.setShadow(offset: CGSize(width: 0, height: -y * scale), blur: radius * scale,
                              color: CGColor(gray: 0, alpha: alpha))
            context.addPath(CGPath(roundedRect: rect, cornerWidth: 10 - inset, cornerHeight: 10 - inset, transform: nil))
            context.fillPath()
        }
        shadow(y: 4, radius: 7, inset: 0, alpha: 0.4)
        shadow(y: 24, radius: 34, inset: 6, alpha: 0.5)
        context.restoreGState()
    }

    private func drawSpineShadow(in context: CGContext) {
        let colors = [0.92, 0.6, 0.0].map { CGColor(srgbRed: 20/255, green: 14/255, blue: 6/255, alpha: $0) }
        let gradient = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: colors as CFArray,
                                  locations: [0, 0.5, 1])!
        context.saveGState()
        context.translateBy(x: 728, y: 919)
        context.scaleBy(x: 30, y: 13)
        context.drawRadialGradient(gradient, startCenter: .zero, startRadius: 0, endCenter: .zero, endRadius: 1, options: [])
        context.restoreGState()
    }

    private func draw(_ sheets: [Sheet], in context: CGContext, direction: CGFloat, thickness: CGFloat) {
        let scale = abs(context.ctm.a)
        context.saveGState()
        context.translateBy(x: 728, y: 0)
        context.scaleBy(x: direction, y: 1)
        context.clip(to: CGRect(x: 0, y: -40, width: 788, height: 1000))
        for sheet in sheets {
            context.saveGState()
            context.translateBy(x: sheet.shift * (0.62 + 0.38 * thickness), y: 0)
            let offset = CGSize(width: sheet.offset.width * direction * scale, height: -sheet.offset.height * scale)
            context.setShadow(offset: offset, blur: sheet.blur * scale, color: sheet.shade)
            context.setFillColor(sheet.fill)
            context.addPath(sheet.path)
            context.fillPath()
            context.restoreGState()
        }
        context.restoreGState()
    }

    private struct Sheet: @unchecked Sendable {
        let path: CGPath
        let shift: CGFloat
        let fill: CGColor
        let offset: CGSize
        let blur: CGFloat
        let shade: CGColor
    }

    private static func sheets(seed: UInt32, edges: [[Int8]]) -> [Sheet] {
        var state = seed
        func random() -> CGFloat {
            state &+= 0x6d2b79f5
            var t = (state ^ (state >> 15)) &* (1 | state)
            t ^= t &+ ((t ^ (t >> 7)) &* (61 | t))
            return CGFloat(t ^ (t >> 14)) / 4294967296
        }

        let colors = [0xe9e3d6, 0xe3dccf, 0xdad2c3, 0xdfd8c9, 0xd5ccbc, 0xdbd2c2, 0xd2c8b7]
        let steps = colors.dropFirst().map { _ in 1.3 + random() * random() * 4.2 }
        let total = steps.reduce(0, +)
        var shifts: [CGFloat] = [0]
        for step in steps {
            shifts.append(shifts.last! + step * 14.5 / total)
        }
        func rounded(_ n: CGFloat) -> CGFloat { (n * 100).rounded() / 100 }
        func jitter(_ n: CGFloat) -> CGFloat { (random() * 2 - 1) * n }

        return colors.indices.reversed().map { i in
            let shift = shifts[i]
            let radius = i == 0 ? 9.6 : 8 + 0.8 * CGFloat(i) + jitter(1.6)
            let top = i == 0 ? -0.6 : 1.15 * CGFloat(i) + jitter(0.5)
            let bottom = i == 0 ? 920.6 : 920 + 1.05 * CGFloat(i) + jitter(0.5)
            let edge = edges[Int(random() * CGFloat(edges.count))]
            let path = outline(shift: shift, radius: radius, top: top, bottom: bottom, edge: edge, random: random)
            let roughness = rounded(0.08 * (i == 0 ? 0.7 : 0.8 + random() * 0.5))
            let width = i == steps.count ? 0 : shifts[i + 1] - shift
            let x = width == 0 ? 0.5 + random() * 0.6 : min(1, max(0.3, 0.3 * width))
            let y = width == 0 ? 0.2 + random() * 0.3 : 0.15 + random() * 0.25
            let sigma = width == 0 ? 1.6 : min(1.5, max(0.45, 0.4 * width))
            let alpha = width == 0 ? 0.55 : 0.14 + random() * 0.2
            let rgb = colors[i]
            let fill = CGColor(srgbRed: CGFloat(rgb >> 16) / 255, green: CGFloat((rgb >> 8) & 255) / 255,
                               blue: CGFloat(rgb & 255) / 255, alpha: 1)
            let shade = CGColor(srgbRed: 52/255, green: 40/255, blue: 22/255, alpha: rounded(alpha) * 0.6)
            return Sheet(path: path, shift: rounded(shift), fill: fill, offset: CGSize(width: rounded(x), height: rounded(y)),
                         blur: 2 * hypot(rounded(sigma), roughness), shade: shade)
        }
    }

    private static func outline(shift: CGFloat, radius: CGFloat, top: CGFloat, bottom: CGFloat,
                                edge: [Int8], random: () -> CGFloat) -> CGPath {
        let left = shift == 0 ? 0 : -1 - shift
        let right: CGFloat = shift == 0 ? 728.6 : 728
        let start = Int(random() * CGFloat(edge.count))
        let mirrored = random() < 0.5
        let amplitude = (0.5 + random() * 0.6) * (shift == 0 ? 0 : 1)
        let wavelength = 110 + random() * 160
        let phase = random() * 6.28
        let path = CGMutablePath()
        var sample = 0

        func gutter(at x: CGFloat, variation: CGFloat, foot: Bool) -> CGFloat {
            let q = 1 - min(1, max(0, (x + shift * 0.81) / 22))
            let join = 1 - q * q
            let dip = 1 - sqrt(join)
            if foot { return 920 + (bottom - 920 + variation) * (0.3 + 0.7 * join) - 5 * dip }
            return (top - variation) * join + 4 * dip
        }

        func trace(length: CGFloat, curved: (CGFloat) -> Bool, point: (CGFloat, CGFloat) -> CGPoint) {
            var previous: Int8?
            var last: CGPoint?
            for distance in stride(from: CGFloat.zero, to: length, by: 0.25) {
                var index = (start + sample) % (2 * edge.count)
                if index >= edge.count { index = 2 * edge.count - 1 - index }
                let raw = edge[mirrored ? edge.count - 1 - index : index]
                let bite = raw > 2 ? 2 + CGFloat(raw - 2) * 0.35 : CGFloat(raw)
                let variation = bite / 4 + amplitude * sin(CGFloat(sample) / (4 * wavelength) + phase)
                sample += 1
                let p = point(distance, variation)
                if !curved(distance) && previous == raw {
                    last = p
                } else {
                    if let last { path.addLine(to: last) }
                    path.addLine(to: p)
                    last = nil
                    previous = curved(distance) ? nil : raw
                }
            }
            if let last { path.addLine(to: last) }
        }

        let across = right - radius - left
        let arc = radius * .pi / 2
        path.move(to: CGPoint(x: left, y: gutter(at: left, variation: 0, foot: false)))
        trace(length: across, curved: { left + $0 < 22 }) { distance, v in
            let x = left + distance
            return CGPoint(x: x, y: gutter(at: x, variation: v, foot: false))
        }
        trace(length: arc, curved: { _ in true }) { distance, v in
            let angle = distance / radius - .pi / 2
            return CGPoint(x: right - radius + (radius + v) * cos(angle), y: top + radius + (radius + v) * sin(angle))
        }
        trace(length: bottom - top - 2 * radius, curved: { _ in false }) { distance, v in
            CGPoint(x: right + v, y: top + radius + distance)
        }
        trace(length: arc, curved: { _ in true }) { distance, v in
            let angle = distance / radius
            return CGPoint(x: right - radius + (radius + v) * cos(angle), y: bottom - radius + (radius + v) * sin(angle))
        }
        trace(length: across, curved: { right - radius - $0 < 22 }) { distance, v in
            let x = right - radius - distance
            return CGPoint(x: x, y: gutter(at: x, variation: v, foot: true))
        }
        path.addLine(to: CGPoint(x: left, y: gutter(at: left, variation: 0, foot: true)))
        path.closeSubpath()
        return path.copy()!
    }
}
