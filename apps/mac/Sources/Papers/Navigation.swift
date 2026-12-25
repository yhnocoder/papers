import AppKit

struct ReadingPath {
    enum Move {
        case turn(Int), jump(Int), back
    }

    let issue: Magazine
    private(set) var focus: Int
    private var history = [Int]()

    init(_ issue: Magazine, at page: Int) {
        self.issue = issue
        focus = min(max(page, 1), issue.pages)
    }

    var spread: Int { issue.spread(focus) }
    var previous: Int? { history.last { issue.spread($0) != spread }.map(issue.spread) }

    mutating func move(_ move: Move) {
        switch move {
        case .turn(let page):
            guard issue.spread(page) != spread else { return }
            focus = issue.spread(page)
        case .jump(let page):
            guard (1...issue.pages).contains(page) else { return }
            if issue.spread(page) != spread {
                history.append(focus)
                if history.count > 30 { history.removeFirst() }
            }
            focus = page
        case .back:
            while let target = history.popLast() {
                if issue.spread(target) != spread {
                    focus = target
                    break
                }
            }
        }
    }
}

extension Magazine {
    func rangeLabel(_ page: Int) -> String {
        let start = spread(page)
        return start == pages ? String(start) : "\(start)–\(start + 1)"
    }

    func pageNumber(_ input: String) -> Int? {
        let digits = input.trimmingCharacters(in: .whitespacesAndNewlines).folding(options: .widthInsensitive, locale: nil)
        guard digits.utf8.allSatisfy({ (48...57).contains($0) }),
              let value = Int(digits), (1...pages).contains(value) else { return nil }
        return value
    }
}

@MainActor
struct Navigation {
    enum Destination: Equatable {
        case contents, fullscreen, page(Int), dropped, jump, back
    }

    let issue: Magazine
    let page: Int
    let size: CGSize
    var previous: Int?
    var hovered: Destination?
    var showingContents = false

    var jumpRect: CGRect { controls().first { $0.1 == .jump }!.0 }

    func controls(in ctx: CGContext? = nil) -> [(CGRect, Destination)] {
        let sections = issue.sections.sorted { $0.value < $1.value }
        let active = sections.last { $0.value <= page + 1 }?.key
        let count = "\(issue.rangeLabel(page)) / \(issue.pages)"
        var labels: [(String, Destination)] = [("", .contents), ("", .fullscreen)]
        labels += sections.map { ($0.key, .page($0.value)) }
        if !issue.dropped.isEmpty { labels.append(("Dropped ↗", .dropped)) }
        labels.append((count, .jump))
        let numberWidth = CGFloat(3 * String(issue.pages).count + 4) * 6.8
        let width = 29 + labels.dropFirst(2).dropLast().reduce(CGFloat.zero) { $0 + CGFloat($1.0.count) * 6.65 }
                  + numberWidth + CGFloat(labels.count - 1) * 16 + 6
        if let previous { labels.append(("← 返回 \(issue.rangeLabel(previous))", .back)) }
        var x = (size.width - width) / 2
        let y = size.height - 20
        var hits = [(CGRect, Destination)]()
        for (label, destination) in labels {
            let w: CGFloat
            switch destination {
            case .contents: w = 16
            case .fullscreen: w = 13
            case .jump: x += 6; w = numberWidth
            case .back: w = 88
            default: w = CGFloat(label.count) * 6.65
            }
            defer { x += w + 16 }
            hits.append((CGRect(x: x - 6, y: y - 12, width: w + 12, height: 24), destination))
            guard let ctx else { continue }
            let highlight = hovered == destination
            let selected = label == active || destination == .back || (destination == .contents && showingContents)
            let alpha: CGFloat = highlight ? 1 : selected ? 0.95 : label.isEmpty ? 0.65 : 0.50
            let ink = NSColor(srgbRed: 244/255, green: 240/255, blue: 230/255, alpha: alpha)
            ctx.setFillColor(ink.cgColor)
            switch destination {
            case .contents:
                for dx in [0,6,12] {
                    for dy in [-5,1] { ctx.fill(CGRect(x: x + CGFloat(dx), y: y + CGFloat(dy), width: 4, height: 4)) }
                }
            case .fullscreen:
                for dx: CGFloat in [-1,1] {
                    for dy: CGFloat in [-1,1] {
                        let p = CGPoint(x: x + 6 + 5.5 * dx, y: y + 4.5 * dy)
                        ctx.fill(CGRect(origin: p, size: CGSize(width: -4*dx, height: -1.5*dy)).standardized)
                        ctx.fill(CGRect(origin: p, size: CGSize(width: -1.5*dx, height: -4*dy)).standardized)
                    }
                }
            default:
                let text = NSAttributedString(string: label, attributes: [
                    .font: NSFont.systemFont(ofSize: 11.5, weight: .medium),
                    .foregroundColor: ink, .kern: destination == .jump ? 0.0 : 0.8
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
