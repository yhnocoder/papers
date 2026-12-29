import AppKit

struct ReadingPath {
    enum Move {
        case turn(Int), jump(Int), open(Magazine, Int), back
    }

    struct Position {
        let issue: Magazine
        let focus: Int
        var spread: Int { issue.spread(focus) }
    }

    private(set) var issue: Magazine
    private(set) var focus: Int
    private var history = [Position]()
    private(set) var positions: [String: Int]

    init(_ issue: Magazine, at page: Int, positions: [String: Int] = [:]) {
        self.issue = issue
        focus = min(max(page, 1), issue.pages)
        self.positions = positions
        self.positions[issue.date] = focus
    }

    var spread: Int { issue.spread(focus) }
    private var last: Position? {
        history.last { !$0.issue.sameLayout(as: issue) || $0.spread != spread }
    }
    var previous: Int? { last?.spread }
    var previousDate: String? {
        guard let last, last.issue.date != issue.date else { return nil }
        return last.issue.date
    }

    private mutating func jump(to target: Magazine, page: Int) {
        guard (1...target.pages).contains(page) else { return }
        if !issue.sameLayout(as: target) || spread != target.spread(page) {
            history.append(Position(issue: issue, focus: focus))
            if history.count > 30 { history.removeFirst() }
        }
        issue = target
        focus = page
    }

    mutating func remember(_ page: Int, for date: String) {
        if positions[date] == nil { positions[date] = page }
    }

    mutating func replaceIssue(_ updated: Magazine, replacing previous: Magazine? = nil, restored: Int? = nil) {
        history = history.map { entry in
            guard entry.issue.date == updated.date else { return entry }
            return Position(issue: updated, focus: updated.remap(entry.focus, from: entry.issue))
        }
        guard updated.date == issue.date else {
            if let previous, let focus = positions[updated.date] {
                positions[updated.date] = restored ?? updated.remap(focus, from: previous)
            }
            return
        }
        focus = restored ?? updated.remap(focus, from: issue)
        positions[updated.date] = focus
        issue = updated
    }

    mutating func move(_ move: Move) {
        switch move {
        case .turn(let page):
            guard issue.spread(page) != spread else { return }
            focus = issue.spread(page)
        case .jump(let page): jump(to: issue, page: page)
        case .open(let target, let page): jump(to: target, page: page)
        case .back:
            while let target = history.popLast() {
                if !target.issue.sameLayout(as: issue) || target.spread != spread {
                    issue = target.issue
                    focus = target.focus
                    break
                }
            }
        }
        positions[issue.date] = focus
    }
}

extension Magazine {
    func sameLayout(as other: Magazine) -> Bool {
        date == other.date && publication === other.publication
    }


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
        case contents, fullscreen, page(Int), turn(Int), dropped, jump, back
    }

    let issue: Magazine
    let page: Int
    let size: CGSize
    var previous: Int?
    var previousDate: String?
    var hovered: Destination?
    var showingContents = false
    var trailingSpace: CGFloat = 0
    var selecting = false

    var jumpRect: CGRect { controls().first { $0.1 == .jump }?.0 ?? .zero }
    private var centerY: CGFloat { size.height - SpreadGeometry.footerHeight / 2 }
    private var numberWidth: CGFloat { CGFloat(3 * String(issue.pages).count + 4) * 6.8 }
    var selectionInset: CGFloat { 15 + 2 * 26 + numberWidth + 6 }

    private func pageControls(_ count: String, in ctx: CGContext?) -> [(CGRect, Destination)] {
        let y = centerY
        let box = CGRect(x: 41, y: y - 13, width: numberWidth, height: 26)
        var hits: [(CGRect, Destination)] = [(box, .jump)]
        let ink = NSColor(srgbRed: 244/255, green: 240/255, blue: 230/255, alpha: 1)
        if ctx != nil {
            let number = NSAttributedString(string: count, attributes: [
                .font: NSFont.monospacedDigitSystemFont(ofSize: 12, weight: .medium),
                .foregroundColor: ink.withAlphaComponent(hovered == .jump ? 1 : 0.84)
            ])
            let extent = number.size()
            number.draw(at: CGPoint(x: box.midX - extent.width / 2, y: y - extent.height / 2))
        }
        for step in [-1, 1] {
            let target = page + 2 * step
            guard (1...issue.pages).contains(target) else { continue }
            let destination = Destination.turn(target)
            let button = CGRect(x: step == -1 ? 15 : box.maxX, y: box.minY, width: 26, height: 26)
            hits.append((button, destination))
            guard let ctx else { continue }
            let dx = CGFloat(step) * 2.5
            ctx.saveGState()
            ctx.setStrokeColor(ink.withAlphaComponent(hovered == destination ? 1 : 0.78).cgColor)
            ctx.setLineWidth(1.25)
            ctx.setLineJoin(.round)
            ctx.addLines(between: [CGPoint(x: button.midX - dx, y: y - 5), CGPoint(x: button.midX + dx, y: y),
                                   CGPoint(x: button.midX - dx, y: y + 5)])
            ctx.strokePath()
            ctx.restoreGState()
        }
        return hits
    }

    func controls(in ctx: CGContext? = nil) -> [(CGRect, Destination)] {
        if showingContents {
            let title = "回到 \(issue.date.suffix(5))  ·  第 \(issue.rangeLabel(page)) 页    ⎋"
            let ink = NSColor(srgbRed: 244/255, green: 240/255, blue: 230/255,
                              alpha: hovered == .contents ? 1 : 0.82)
            let text = NSAttributedString(string: title, attributes: [
                .font: NSFont.systemFont(ofSize: 12, weight: .medium), .foregroundColor: ink, .kern: 0.4
            ])
            let box = CGRect(x: size.width/2 - text.size().width/2, y: centerY - 8,
                             width: ceil(text.size().width), height: 16)
            if ctx != nil { text.draw(in: box) }
            return [(box.insetBy(dx: -9, dy: -5), .contents)]
        }
        let count = "\(issue.rangeLabel(page)) / \(issue.pages)"
        if selecting { return pageControls(count, in: ctx) }
        let sections = issue.sections.sorted { $0.value < $1.value }
        let active = sections.last { $0.value <= page + 1 }?.value ?? 1
        var labels: [(String, Destination)] = [("", .contents), ("", .fullscreen)]
        labels += sections.map { ($0.key == "目录" ? "Home" : $0.key, .page($0.value)) }
        if !issue.dropped.isEmpty { labels.append(("Dropped ↗", .dropped)) }
        labels.append((count, .jump))
        let width = 29 + labels.dropFirst(2).dropLast().reduce(CGFloat.zero) { $0 + CGFloat($1.0.count) * 6.65 }
                  + numberWidth + CGFloat(labels.count - 1) * 16 + 6
        if let previous {
            let target = previousDate.map { String($0.suffix(5)) } ?? issue.rangeLabel(previous)
            labels.append(("← 返回 \(target)", .back))
        }
        var x = (size.width - width) / 2
        var gap: CGFloat = 16
        if trailingSpace > 0 {
            let full = width + (previous == nil ? 0 : 104)
            let available = size.width - trailingSpace - 24
            let adjustment = max(0, full - available)
            gap -= adjustment / CGFloat(labels.count - 1)
            x = min(x, available - full + adjustment + 12)
        }
        let y = centerY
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
            defer { x += w + gap }
            let padding = min(6, (gap - 1) / 2)
            hits.append((CGRect(x: x - padding, y: y - 12, width: w + 2 * padding, height: 24), destination))
            guard let ctx else { continue }
            let highlight = hovered == destination
            let selected = destination == .page(active) || destination == .back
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
