import AppKit

struct IssueCover {
    let date: String

    private func color(_ rgb: Int) -> NSColor {
        NSColor(srgbRed: CGFloat(rgb >> 16)/255, green: CGFloat(rgb >> 8 & 255)/255,
                blue: CGFloat(rgb & 255)/255, alpha: 1)
    }

    @MainActor func draw(in rect: CGRect, reading: Bool, context ctx: CGContext) {
        draw(in: rect, reading: reading, context: ctx, font: Stationery.serif("Medium", size: 27.5, fallback: "Baskerville"))
    }

    func draw(in rect: CGRect, reading: Bool, context ctx: CGContext, font: NSFont, fullPage: Bool = false) {
        let seed = Int(date.filter(\.isNumber)) ?? 0
        let palette = [(0xe7c8ab, 0x4d382e, 0xb5331c), (0xd5dacc, 0x254e49, 0xc94725),
                       (0xcddbe0, 0x213e55, 0xcb5630), (0xe2d7ac, 0x4a492a, 0xad3e22),
                       (0xd6d7df, 0x373e65, 0xb84f34)]
        let pattern = seed % palette.count
        let (stock, print, spot) = palette[pattern]
        let ink = color(print)
        ctx.saveGState()
        defer { ctx.restoreGState() }
        ctx.translateBy(x: rect.minX, y: rect.minY)
        ctx.scaleBy(x: rect.width / 100, y: rect.height / 136)
        ctx.saveGState()
        if !fullPage {
            let page = CGRect(x: 0, y: 0, width: 100, height: 134)
            let edge = CGPath(roundedRect: page, cornerWidth: 1.8, cornerHeight: 1.8, transform: nil)
            ctx.saveGState()
            ctx.setShadow(offset: CGSize(width: 0, height: -4), blur: 7, color: CGColor(gray: 0, alpha: 0.32))
            ctx.setFillColor(color(0xae9f88).cgColor)
            ctx.translateBy(x: 0, y: 2)
            ctx.addPath(edge)
            ctx.fillPath()
            ctx.restoreGState()
            ctx.addPath(edge)
            ctx.clip()
            Stationery.fill(page, in: ctx)
        }
        ctx.setShouldSmoothFonts(false)
        let masthead = NSAttributedString(string: "Papers", attributes: [
            .font: font,
            .foregroundColor: ink, .kern: -1.3
        ])
        masthead.draw(at: CGPoint(x: 10, y: 9))
        ctx.setFillColor(ink.cgColor)
        ctx.fill(CGRect(x: 10, y: 36, width: 82, height: 0.95))
        let stamp = String(date.suffix(5)).replacingOccurrences(of: "-", with: " / ")
        NSAttributedString(string: stamp, attributes: [
            .font: NSFont.monospacedDigitSystemFont(ofSize: 8, weight: .medium),
            .foregroundColor: ink, .kern: 0.35
        ]).draw(at: CGPoint(x: 10, y: 40))
        ctx.saveGState()
        ctx.translateBy(x: 10, y: 54)
        ctx.scaleBy(x: 0.82, y: 0.72)
        let art = CGRect(x: 0, y: 0, width: 100, height: 100)
        ctx.clip(to: art)
        ctx.setBlendMode(.multiply)
        ctx.setFillColor(color(stock).cgColor)
        ctx.fill(art)
        ctx.setBlendMode(.normal)
        ctx.setStrokeColor(ink.cgColor)
        ctx.setFillColor(color(spot).cgColor)
        ctx.setLineWidth(1.25)
        let phase = CGFloat((seed / 5) % 13) * 0.18
        Self.patternArt(pattern, phase: phase, context: ctx)
        ctx.restoreGState()
        if !fullPage {
            let shade = color(0x48300f)
            let spine = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB),
                                   colors: [0.32, 0.06, 0.15, 0.0].map { shade.withAlphaComponent($0).cgColor } as CFArray,
                                   locations: [0, 0.38, 0.6, 1])!
            ctx.drawLinearGradient(spine, start: .zero, end: CGPoint(x: 8, y: 0), options: [])
        }
        ctx.restoreGState()
        if reading {
            ctx.setFillColor(NSColor.paperAccent.cgColor)
            ctx.addLines(between: [CGPoint(x: 84, y: -1), CGPoint(x: 94, y: -1), CGPoint(x: 94, y: 22),
                                   CGPoint(x: 89, y: 18), CGPoint(x: 84, y: 22)])
            ctx.closePath()
            ctx.fillPath()
        }
    }

    static func patternArt(_ pattern: Int, phase: CGFloat, context ctx: CGContext) {
        func circle(_ x: CGFloat, _ y: CGFloat, _ r: CGFloat) {
            ctx.fillEllipse(in: CGRect(x: x-r, y: y-r, width: r*2, height: r*2))
        }
        switch pattern {
        case 0:
            circle(30 + 5 * sin(phase), 43, 32)
            for i in 0..<15 {
                let t = CGFloat(i) / 14
                ctx.saveGState()
                ctx.translateBy(x: 39 + 31 * t, y: 46 + 17 * t)
                ctx.rotate(by: phase * 0.2 - 0.75 + t * 1.42)
                ctx.strokeEllipse(in: CGRect(x: -23, y: -42, width: 46, height: 84))
                ctx.restoreGState()
            }
        case 1:
            circle(67, 28 + 5 * cos(phase), 20)
            for i in 0..<15 {
                let x = CGFloat(i) * 3.65
                let y = CGFloat(i) * 2.65
                ctx.move(to: CGPoint(x: x-7, y: y+64))
                ctx.addLine(to: CGPoint(x: x+24, y: y+40))
                ctx.addLine(to: CGPoint(x: x+24, y: y+22))
                ctx.addLine(to: CGPoint(x: x+62, y: y-9))
            }
            ctx.strokePath()
            circle(18, 76, 5)
        case 2:
            circle(60, 40, 31)
            ctx.setLineWidth(1.8)
            for i in 0..<27 {
                let x = CGFloat(i) * 3.3 + 7
                let y = 50 + 12 * sin(x / 6 + phase)
                let h = 15 + 9 * cos(x / 5) + 8 * sin(x / 2)
                ctx.move(to: CGPoint(x: x, y: y-h))
                ctx.addLine(to: CGPoint(x: x, y: y+h))
            }
            ctx.strokePath()
        case 3:
            ctx.translateBy(x: 50, y: 50)
            ctx.rotate(by: phase)
            for _ in 0..<12 {
                for r: CGFloat in [41, 45, 49] {
                    ctx.move(to: CGPoint(x: r, y: 0))
                    ctx.addQuadCurve(to: .zero, control: CGPoint(x: r * 0.6, y: r * 0.34))
                }
                ctx.strokePath()
                ctx.rotate(by: .pi / 6)
            }
            circle(0, 0, 16)
        default:
            circle(48, 44, 22)
            for i in 0..<19 {
                let t = CGFloat(i) / 18
                ctx.move(to: CGPoint(x: -4, y: 68 + t * 40))
                ctx.addCurve(to: CGPoint(x: 115, y: 7 + t * 39),
                             control1: CGPoint(x: 42, y: -86 + t * 141),
                             control2: CGPoint(x: 46 + phase * 4, y: 154 + t * 48))
            }
            ctx.strokePath()
        }
    }
}
