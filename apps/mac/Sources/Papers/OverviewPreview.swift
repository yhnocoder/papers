import AppKit

@MainActor
struct OverviewPreview {
    private typealias Text = OverviewLayout.Text
    private let lines: [Text]
    private let footer: CGRect
    let picture: CGRect?
    private var ornament: CGRect?
    private let seed: Int

    init(_ story: OverviewLayout.Story, size: CGSize) {
        var lines = [Text]()
        let page = story.page
        seed = story.reference.utf8.reduce(0) { ($0*31 + Int($1)) % 10007 }
        let k = max(0.64, min(size.width / 641, size.height / 825, 1.40))
        let compact = size.height < 560 || size.width < 400
        let margin = round(size.width * 0.071)
        let width = size.width - 2 * margin
        let small = NSFont.systemFont(ofSize: max(10, 12 * k), weight: .medium)
        let footerY = size.height - 62 * k
        footer = CGRect(x: margin, y: footerY, width: width, height: 1)
        let action = Text("翻到第 \(page) 页  →", font: small, color: .paperAccent, x: 0, y: footerY + 16 * k)
        lines += [
            Text(story.reference, font: small, color: .paperMuted, x: margin, y: action.rect.minY, kern: 0.5 * k),
            Text(action.string.string, font: small, color: .paperAccent, x: size.width - margin - action.rect.width, y: action.rect.minY)
        ]
        var y = round(29 * k)
        func block(_ text: String, _ font: NSFont, color: NSColor = .paperInk, leading: CGFloat,
                   after: CGFloat, maxLines: Int, balance: Bool = false, kern: CGFloat = 0) {
            guard !text.isEmpty, maxLines > 0 else { return }
            let line = Text(text, font: font, color: color, x: margin, y: y, width: width, lineHeight: leading,
                            balance: balance, kern: kern, maxLines: maxLines)
            lines.append(line)
            y = line.rect.maxY + after * k
        }
        let parts = story.title.split(separator: "：", maxSplits: 1)
        let separate = parts.count == 2 && parts[0].count <= 20 && !compact
        let heading = separate ? String(parts[1]) : story.title
        let pointSize: CGFloat = story.plate == nil ? (story.english.isEmpty ? 33 : 28) : 25.5
        let headline = Stationery.serif("SemiBold", size: max(15, pointSize * k), fallback: "Songti SC Bold")
        block(story.subject, small, color: .paperAccent, leading: 16 * k, after: 16, maxLines: 1, kern: k)
        if separate {
            let name = String(parts[0])
            let large = Stationery.serif("Light", size: 63 * k)
            let length = (name as NSString).size(withAttributes: [.font: large]).width
            let point = 63 * k * min(1, width / max(1, length))
            block(name, Stationery.serif("Light", size: point), leading: point * 1.06, after: 4,
                  maxLines: 1, kern: -0.024 * point)
        }
        block(heading, headline, leading: headline.pointSize * 1.36, after: 12, maxLines: compact ? 4 : 5, balance: true)
        if !compact {
            let font = NSFont(name: "Georgia-Italic", size: 15.5 * k) ?? .systemFont(ofSize: 15.5 * k)
            block(story.english, font, color: .paperMuted, leading: font.pointSize * 1.42, after: 22, maxLines: 3)
        }
        let remaining = max(0, footerY - y)
        if let plate = story.plate {
            let ratio = plate.frame.width / max(1, plate.frame.height)
            let hasCaption = !compact && remaining > 210 * k
            let h = min(width / ratio, max(1, remaining - (hasCaption ? 95 : 20) * k))
            let w = min(width, h * ratio)
            let space = max(0, remaining - h - (hasCaption ? 82 : 0) * k)
            let box = CGRect(x: (size.width - w) / 2, y: y + space * 0.42, width: w, height: h)
            picture = box
            if hasCaption {
                y = box.maxY + 16 * k
                block(plate.label + "   " + plate.caption, Stationery.serif("Regular", size: 14 * k),
                      color: .paperMuted, leading: 21 * k, after: 0, maxLines: 3)
            }
        } else {
            picture = nil
            let leading = max(18, 30*k)
            let limit = max(0, min(5, Int((remaining - 50*k)/leading)))
            let lead = story.excerpt
            let excerpt: String
            if let end = lead.firstIndex(of: "。"), lead.count > 110 {
                let sentence = String(lead[...end])
                excerpt = sentence.count >= 30 ? sentence : lead
            } else { excerpt = lead }
            let face = Stationery.serif("Regular", size: max(12, 19*k))
            let body = Text(excerpt, font: face, color: .paperInk, x: margin, y: 0, width: width, lineHeight: leading, maxLines: limit)
            let space = remaining - body.rect.height
            if !compact && space > 137*k {
                let side = min(175*k, space*0.65)
                ornament = CGRect(x: (size.width-side)/2, y: y + (space-side)*0.33, width: side, height: side)
                y += space - 44*k
            } else { y += min(space/3, 32*k) }
            block(excerpt, face, color: .paperInk, leading: leading, after: 0, maxLines: limit)
        }
        self.lines = lines
    }

    func draw(in ctx: CGContext, image: CGImage?) {
        ctx.setShouldSmoothFonts(false)
        if let picture, let image { ctx.drawPlate(image, in: picture) }
        if let ornament { drawPrint(in: ctx, box: ornament) }
        ctx.setFillColor(NSColor.paperInk.cgColor)
        ctx.fill(footer)
        for text in lines { text.draw() }
    }

    private func drawPrint(in ctx: CGContext, box: CGRect) {
        ctx.saveGState()
        defer { ctx.restoreGState() }
        ctx.clip(to: box)
        ctx.setBlendMode(.multiply)
        ctx.translateBy(x: box.minX, y: box.minY)
        ctx.scaleBy(x: box.width/100, y: box.height/100)
        ctx.setFillColor(NSColor.paperAccent.withAlphaComponent(0.86).cgColor)
        ctx.setStrokeColor(CGColor(srgbRed: 0.16, green: 0.31, blue: 0.27, alpha: 0.92))
        ctx.setLineWidth(0.85)
        IssueCover.patternArt(seed % 5, phase: CGFloat((seed/5) % 13)*0.18, context: ctx)
    }
}

final class OverviewPage: NSView {
    private let cache = NSCache<NSURL, CGImage>()
    private var load: Task<Void, Never>?
    private var story: OverviewLayout.Story?
    private var illustration: CGImage?
    private var preview: OverviewPreview?
    var drawPaper: ((CGContext) -> Void)?
    var onRead: ((Int) -> Void)?
    var onZoom: ((Magazine.Plate, CGRect) -> Void)?
    override var isFlipped: Bool { true }

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        cache.totalCostLimit = 20 * 1024 * 1024
        setAccessibilityElement(true)
        setAccessibilityRole(.button)
    }

    required init?(coder: NSCoder) { nil }

    func show(_ next: OverviewLayout.Story, in issue: Magazine, animated: Bool) {
        load?.cancel()
        guard let plate = next.plate else {
            display(next, image: nil, animated: animated)
            return
        }
        let url = issue.resource(plate.file)
        if let image = cache.object(forKey: url as NSURL) {
            display(next, image: image, animated: animated)
            return
        }
        if !animated { display(next, image: nil, animated: false) }
        load = Task { [weak self] in
            guard !Task.isCancelled else { return }
            let bitmap = await Self.decode(url)
            guard !Task.isCancelled, let self else { return }
            if let bitmap { cache.setObject(bitmap, forKey: url as NSURL, cost: bitmap.bytesPerRow * bitmap.height) }
            display(next, image: bitmap, animated: animated)
        }
    }

    private func display(_ next: OverviewLayout.Story, image: CGImage?, animated: Bool) {
        story = next
        illustration = image
        setAccessibilityLabel("\(next.title)，翻到第 \(next.page) 页")
        preview = OverviewPreview(next, size: bounds.size)
        window?.invalidateCursorRects(for: self)
        needsDisplay = true
        if animated { IssueTransition.blend(layer) }
    }

    @concurrent private static func decode(_ url: URL) async -> CGImage? {
        try? image(url, limit: 1728)
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        if let box = preview?.picture, illustration != nil {
            ctx.saveGState()
            ctx.clip(to: box)
            drawPaper?(ctx)
            ctx.restoreGState()
        }
        preview?.draw(in: ctx, image: illustration)
    }

    override func resetCursorRects() {
        addCursorRect(bounds, cursor: .pointingHand)
        if let box = preview?.picture { addCursorRect(box, cursor: .zoomIn) }
    }

    override func accessibilityPerformPress() -> Bool {
        guard let story else { return false }
        onRead?(story.page)
        return true
    }

    override func mouseDown(with event: NSEvent) {
        if let box = preview?.picture, box.contains(convert(event.locationInWindow, from: nil)),
           let plate = story?.plate, let onZoom {
            onZoom(plate, convert(box, to: nil))
        } else {
            _ = accessibilityPerformPress()
        }
    }
}
