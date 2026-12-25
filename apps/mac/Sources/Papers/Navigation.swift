import AppKit

@MainActor
struct Navigation {
    enum Destination {
        case contents, fullscreen, page(Int), dropped
    }

    let issue: Magazine
    let page: Int
    let size: CGSize

    func controls(in ctx: CGContext? = nil) -> [(CGRect, Destination)] {
        let sections = issue.sections.sorted { $0.value < $1.value }
        let active = sections.last { $0.value <= page + 1 }?.key
        let count = "\(page)–\(page + 1) / \(issue.pages)"
        let labels = ["", ""] + sections.map(\.key) + ["Dropped ↗", count]
        let widths: [CGFloat] = [16,13] + labels.dropFirst(2).map { CGFloat($0.count) * 6.65 }
        let width = widths.reduce(0,+) + CGFloat(labels.count - 1) * 16 + 6
        var x = (size.width - width) / 2
        let y = size.height - 20
        var hits = [(CGRect, Destination)]()
        for (index, label) in labels.enumerated() {
            let w = widths[index]
            defer { x += w + 16 }
            if label == count { x += 6 }
            let box = CGRect(x: x - 6, y: y - 10, width: w + 12, height: 20)
            if index == 0 { hits.append((box, .contents)) }
            else if index == 1 { hits.append((box, .fullscreen)) }
            else if let p = issue.sections[label] { hits.append((box, .page(p))) }
            else if label != count { hits.append((box, .dropped)) }
            guard let ctx else { continue }
            let alpha: CGFloat = index < 2 ? 0.65 : label == active ? 0.95 : 0.48
            let ink = NSColor(srgbRed: 244/255, green: 240/255, blue: 230/255, alpha: alpha)
            ctx.setFillColor(ink.cgColor)
            if index == 0 {
                for dx in [0,6,12] {
                    for dy in [-5,1] { ctx.fill(CGRect(x: x + CGFloat(dx), y: y + CGFloat(dy), width: 4, height: 4)) }
                }
            } else if index == 1 {
                for dx: CGFloat in [-1,1] {
                    for dy: CGFloat in [-1,1] {
                        let p = CGPoint(x: x + 6 + 5.5 * dx, y: y + 4.5 * dy)
                        ctx.fill(CGRect(origin: p, size: CGSize(width: -4*dx, height: -1.5*dy)).standardized)
                        ctx.fill(CGRect(origin: p, size: CGSize(width: -1.5*dx, height: -4*dy)).standardized)
                    }
                }
            } else {
                let text = NSAttributedString(string: label, attributes: [
                    .font: NSFont.systemFont(ofSize: 11.5, weight: .medium),
                    .foregroundColor: ink, .kern: label == count ? 0.0 : 0.8
                ])
                let line = CTLineCreateWithAttributedString(text)
                let textWidth = CTLineGetTypographicBounds(line, nil, nil, nil)
                ctx.saveGState()
                ctx.translateBy(x: x + (w - textWidth) / 2, y: y + 4)
                ctx.scaleBy(x: 1, y: -1)
                ctx.textMatrix = .identity
                ctx.textPosition = .zero
                CTLineDraw(line, ctx)
                ctx.restoreGState()
            }
        }
        return hits
    }
}
