import AppKit

struct IssueCover {
    let date: String
    private static let palettes = [
        (0xe7c8ab, 0x4d382e, 0xb5331c),
        (0xd5dacc, 0x254e49, 0xc94725),
        (0xcddbe0, 0x213e55, 0xcb5630),
        (0xe2d7ac, 0x4a492a, 0xad3e22),
        (0xd6d7df, 0x373e65, 0xb84f34),
        (0xeadfbf, 0x503350, 0xc45531),
        (0xc6dcd5, 0x174353, 0xd25d39),
        (0xd1dbdf, 0x193e55, 0xe38f34),
        (0xe5d7c8, 0x5a3148, 0xb54d25),
        (0xe1d9b7, 0x224a4b, 0xd25039),
        (0xd0dcca, 0x284837, 0xa8442c),
        (0xd6d7e2, 0x303951, 0xd46024),
        (0xefd3bb, 0x763935, 0x17616c),
        (0xd3d7c6, 0x233a41, 0xe57942),
        (0xdbced7, 0x493349, 0xb24d27),
        (0xefce9d, 0x392b3e, 0xbd4629),
        (0xc5d4e0, 0x2b3d67, 0xd45134),
        (0xdbe0c7, 0x254e43, 0xbe5422),
        (0xe6d5ba, 0x273958, 0xc15432),
        (0xd3ddd6, 0x343253, 0xc53e2d),
    ]
    static let patternCount = palettes.count

    private func color(_ rgb: Int) -> NSColor {
        NSColor(srgbRed: CGFloat(rgb >> 16)/255, green: CGFloat(rgb >> 8 & 255)/255,
                blue: CGFloat(rgb & 255)/255, alpha: 1)
    }

    @MainActor func draw(in rect: CGRect, reading: Bool, context ctx: CGContext) {
        draw(in: rect, reading: reading, context: ctx, font: Stationery.serif("Medium", size: 27.5, fallback: "Baskerville"))
    }

    func draw(in rect: CGRect, reading: Bool, context ctx: CGContext, font: NSFont, fullPage: Bool = false) {
        let seed = Int(date.filter(\.isNumber)) ?? 0
        let origin = Date(timeIntervalSince1970: 20797 * 86400)
        let issue = (try? Date(date, strategy: .iso8601.year().month().day())) ?? origin
        let day = Int((issue.timeIntervalSince(origin) / 86400).rounded())
        let n = Self.patternCount
        let cycle = Int(floor(Double(day) / Double(n)))
        let pattern = day - cycle * n
        let (stock, print, spot) = Self.palettes[((pattern + cycle * 7) % n + n) % n]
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
        Self.patternArt(pattern, phase: phase, context: ctx, ink: ink.cgColor, stock: color(stock).cgColor)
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

    static func patternArt(_ pattern: Int, phase: CGFloat, context ctx: CGContext,
                           ink: CGColor = CGColor(gray: 0.2, alpha: 1), stock: CGColor = CGColor(gray: 1, alpha: 1)) {
        func point(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: x, y: y) }
        func fill(_ color: CGColor?, stroke: Bool = false) {
            ctx.saveGState()
            if let color { ctx.setFillColor(color) }
            ctx.closePath()
            ctx.drawPath(using: stroke ? .fillStroke : .fill)
            ctx.restoreGState()
        }
        func circle(_ x: CGFloat, _ y: CGFloat, _ r: CGFloat, _ color: CGColor? = nil) {
            ctx.addEllipse(in: CGRect(x: x-r, y: y-r, width: r*2, height: r*2))
            fill(color)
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
        case 4:
            circle(48, 44, 22)
            for i in 0..<19 {
                let t = CGFloat(i) / 18
                ctx.move(to: CGPoint(x: -4, y: 68 + t * 40))
                ctx.addCurve(to: CGPoint(x: 115, y: 7 + t * 39),
                             control1: CGPoint(x: 42, y: -86 + t * 141),
                             control2: CGPoint(x: 46 + phase * 4, y: 154 + t * 48))
            }
            ctx.strokePath()
        case 5:
            circle(49 + 6 * sin(phase), 86, 22)
            ctx.setLineWidth(2.4)
            for i in 0..<9 {
                let r = 47 - CGFloat(i) * 4.4
                ctx.move(to: point(50-r, 100))
                ctx.addArc(center: point(50, 52), radius: r, startAngle: .pi, endAngle: 2 * .pi, clockwise: false)
                ctx.addLine(to: point(50+r, 100))
            }
            ctx.strokePath()
        case 6:
            for j in 0..<15 {
                for i in 0..<15 {
                    let x = CGFloat(i * 7 + 1), y = CGFloat(j * 7 + 1)
                    let size = 1.96 + 1.45 * cos(hypot(x - 34, y - 57) * 0.17 - phase)
                    circle(x, y, size, hypot(x - 63, y - 39) < 31 ? nil : ink)
                }
            }
        case 7:
            circle(32 + phase * 4, 31, 22)
            ctx.setLineWidth(0.9)
            for i in 0..<10 {
                let x = CGFloat(i * 11 - 10), y = CGFloat(88 - i * 8)
                ctx.addRect(CGRect(x: x, y: y, width: 11, height: 100-y))
                fill(ink)
                for j in 0..<3 {
                    let start = x + CGFloat(j * 3) + 0.5
                    ctx.move(to: point(start, y))
                    ctx.addLine(to: point(start-30, y+12))
                }
                ctx.strokePath()
            }
        case 8:
            for i in 0..<240 {
                let t = sqrt(CGFloat(i) / 240), angle = CGFloat(i) * 2.39996323 + phase
                circle(50 + 48 * t * cos(angle), 50 + 48 * t * sin(angle), 0.6 + 1.64 * t, i < 54 ? nil : ink)
            }
        case 9:
            ctx.setLineWidth(7)
            for i in 0..<16 {
                let x = i % 4, y = i / 4
                let turn = (x * y + y + Int((phase * 3).rounded())) % 2
                ctx.saveGState()
                ctx.translateBy(x: 12.5 + CGFloat(x * 25), y: 12.5 + CGFloat(y * 25))
                ctx.rotate(by: CGFloat(turn) * .pi / 2)
                ctx.addArc(center: point(-12.5, -12.5), radius: 12.5, startAngle: .pi/2, endAngle: 0, clockwise: true)
                ctx.strokePath()
                ctx.addArc(center: point(12.5, 12.5), radius: 12.5, startAngle: -.pi/2, endAngle: -.pi, clockwise: true)
                ctx.strokePath()
                if (i + y) % 3 == 0 { circle(0, 0, 4.5) }
                ctx.restoreGState()
            }
        case 10:
            for i in 0..<17 {
                let t = CGFloat(i)
                ctx.setLineWidth(i % 5 == 0 ? 2 : 0.8)
                let points = (0..<112).map { j in
                    let a = CGFloat(j) * .pi / 56
                    let ripple = 0.14 * cos(3*a + phase) + 0.07 * cos(5*a + t*0.08)
                    let r = (8 + t * 3.4) * (1 + ripple)
                    return point(41 + t * 0.55 + r * cos(a), 54 + r * sin(a))
                }
                ctx.addLines(between: points)
                ctx.closePath()
                if i < 4 {
                    ctx.replacePathWithStrokedPath()
                    ctx.fillPath()
                } else {
                    ctx.strokePath()
                }
            }
        case 11:
            ctx.translateBy(x: 50, y: 51)
            ctx.rotate(by: (-36 + phase * 9) * .pi / 180)
            for i in 0..<5 {
                let r = 38 * cos(CGFloat(i) * .pi / 10)
                ctx.strokeEllipse(in: CGRect(x: -r, y: -38, width: r * 2, height: 76))
            }
            for i in -4...4 {
                let a = CGFloat(i) * .pi / 10
                let x = 38 * cos(a), y = 38 * sin(a)
                ctx.move(to: point(-x, y))
                ctx.addLine(to: point(x, y))
            }
            ctx.strokePath()
            ctx.setLineWidth(2.3)
            ctx.strokeEllipse(in: CGRect(x: -63, y: -13, width: 126, height: 26))
            circle(44, -9, 8)
        case 12:
            ctx.translateBy(x: 50, y: 50)
            ctx.rotate(by: phase * .pi / 15)
            var side: CGFloat = 97
            for _ in 0..<16 {
                ctx.stroke(CGRect(x: -side/2, y: -side/2, width: side, height: side))
                ctx.rotate(by: .pi / 30)
                side *= 0.9
            }
            circle(0, 0, 7)
        case 13:
            circle(70 - 9 * phase, 29, 21)
            ctx.addLines(between: [point(-1,86), point(27,31), point(53,73), point(74,48), point(101,85), point(101,101), point(-1,101)])
            fill(ink)
            ctx.setLineWidth(1.8)
            for i in 0..<10 {
                let x = CGFloat(10 + i * 5)
                ctx.move(to: point(x, 101))
                ctx.addLine(to: point(x+24, 61))
                ctx.addLine(to: point(x+49, 101))
            }
            ctx.replacePathWithStrokedPath()
            ctx.fillPath()
        case 14:
            for i in 0..<6 { ctx.fill(CGRect(x: 0, y: i * 18, width: 100, height: 10)) }
            ctx.setLineWidth(2.6)
            for i in 0..<6 {
                for j in 0..<3 {
                    let x = CGFloat(i * 18) + 1.4 + CGFloat(j) * 3.6
                    ctx.move(to: point(x, 0))
                    ctx.addLine(to: point(x, 100))
                }
            }
            ctx.strokePath()
            for i in 0..<36 where (i + i / 6 + Int(phase.rounded())) % 2 == 1 {
                ctx.fill(CGRect(x: i % 6 * 18 - 1, y: i / 6 * 18, width: 12, height: 10))
            }
        case 15:
            for i in 0..<9 {
                let x = CGFloat(18 + i % 3 * 32), y = CGFloat(18 + i / 3 * 32)
                let bend = cos(CGFloat(i) * 0.73 + phase) * 18
                circle(x, y, 13.5, ink)
                ctx.addArc(center: point(x,y), radius: 13.5, startAngle: -.pi/2, endAngle: .pi/2, clockwise: false)
                ctx.addCurve(to: point(x,y-13.5), control1: point(x+bend,y+13.5), control2: point(x+bend,y-13.5))
                ctx.fillPath()
            }
        case 16:
            circle(50, 50, 23 + 6 * sin(phase))
            ctx.setLineWidth(0.7)
            for _ in 0..<4 {
                for i in 0..<25 {
                    ctx.move(to: point(0, CGFloat(i*4)))
                    ctx.addLine(to: point(CGFloat(96-i*4), 0))
                }
                ctx.strokePath()
                ctx.translateBy(x: 100, y: 0)
                ctx.rotate(by: .pi / 2)
            }
        case 17:
            ctx.translateBy(x: 50, y: 50)
            ctx.rotate(by: (18 + phase * 8) * .pi / 180)
            ctx.setLineWidth(2)
            ctx.move(to: point(0,-45))
            ctx.addLine(to: point(0,64))
            ctx.strokePath()
            for i in 0..<10 {
                let w = (21 + 15 * sin(CGFloat(i)*0.31)) * (i%2 == 1 ? 1 : -1)
                let y = CGFloat(i*8 - 29)
                ctx.move(to: point(0,y))
                ctx.addQuadCurve(to: point(w,y-21), control: point(0,y-14))
                ctx.addQuadCurve(to: point(0,y), control: point(w,y-6))
                fill(i%2 == 1 ? ink : nil)
            }
        case 18:
            ctx.setLineWidth(0.8)
            for j in 0..<5 {
                for i in 0..<5 {
                    let h = 22 + 12 * sin(CGFloat(i) * 1.3 + phase) + 10 * cos(CGFloat(j) * 1.4)
                    ctx.saveGState()
                    ctx.translateBy(x: CGFloat(50 + (i-j)*12), y: CGFloat(35 + (i+j)*7) - h)
                    ctx.addLines(between: [point(0,-7), point(12,0), point(0,7), point(-12,0)])
                    fill(stock, stroke: true)
                    for x: CGFloat in [-12, 12] {
                        ctx.addLines(between: [point(x,0), point(0,7), point(0,7+h), point(x,h)])
                        fill(x < 0 ? ink : nil, stroke: true)
                    }
                    ctx.restoreGState()
                }
            }
        default:
            ctx.translateBy(x: 50, y: 50)
            for i in 0..<32 {
                let r = 33 + 12 * sin(CGFloat(i) * 3 * .pi / 16 + phase)
                ctx.addLines(between: [point(15,0), point(r,-3), point(r+6,1)])
                fill(i%4 == 0 ? nil : ink)
                ctx.rotate(by: .pi / 16)
            }
            circle(0,0,10)
        }
    }
}
