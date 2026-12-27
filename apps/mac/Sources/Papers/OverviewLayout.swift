import AppKit

extension NSColor {
    static let paperInk = NSColor(srgbRed: 27/255, green: 25/255, blue: 22/255, alpha: 1)
    static let paperMuted = NSColor(srgbRed: 111/255, green: 104/255, blue: 92/255, alpha: 1)
    static let paperAccent = NSColor(srgbRed: 196/255, green: 53/255, blue: 28/255, alpha: 1)
    static let paperLine = NSColor(srgbRed: 217/255, green: 210/255, blue: 195/255, alpha: 1)
    static let plateTone = NSColor(srgbRed: 120/255, green: 100/255, blue: 70/255, alpha: 0.09)
}

extension CGContext {
    func drawPaper(_ paper: CGImage, in rect: CGRect) {
        saveGState()
        clip(to: rect)
        setFillColor(CGColor(srgbRed: 244/255, green: 240/255, blue: 230/255, alpha: 1))
        fill(rect)
        translateBy(x: rect.minX, y: rect.minY)
        scaleBy(x: 1, y: -1)
        interpolationQuality = .low
        draw(paper, in: CGRect(x: 0, y: -418, width: 418, height: 418), byTiling: true)
        restoreGState()
    }

    func drawPlate(_ picture: CGImage, in box: CGRect) {
        let scale = min(box.width / CGFloat(picture.width), box.height / CGFloat(picture.height))
        let width = CGFloat(picture.width) * scale
        let height = CGFloat(picture.height) * scale
        saveGState()
        setBlendMode(.multiply)
        interpolationQuality = .high
        paint(picture, at: CGRect(x: box.midX - width/2, y: box.midY - height/2, width: width, height: height))
        restoreGState()
    }
}

struct MagazineFonts {
    private let faces: [String: CTFontDescriptor] = {
        let url = asset("Newsreader.woff2") as CFURL
        let descriptors = CTFontManagerCreateFontDescriptorsFromURL(url) as? [CTFontDescriptor] ?? []
        var fonts = [String: CTFontDescriptor]()
        for descriptor in descriptors {
            if let style = CTFontDescriptorCopyAttribute(descriptor, kCTFontStyleNameAttribute) as? String {
                fonts[style] = descriptor
            }
        }
        return fonts
    }()

    func serif(_ style: String, size: CGFloat, fallback: String = "Songti SC") -> NSFont {
        let font = NSFont(name: fallback, size: size) ?? .systemFont(ofSize: size)
        guard let face = faces[style] else { return font }
        let attributes = [kCTFontCascadeListAttribute: [font.fontDescriptor]] as CFDictionary
        let descriptor = CTFontDescriptorCreateCopyWithAttributes(face, attributes)
        return CTFontCreateWithFontDescriptor(descriptor, size, nil)
    }
}

enum Stationery {
    static let paper = try? image("paper.webp", limit: 836)
    @MainActor private static let fonts = MagazineFonts()

    @MainActor static func serif(_ style: String, size: CGFloat, fallback: String = "Songti SC") -> NSFont {
        fonts.serif(style, size: size, fallback: fallback)
    }

    static func fill(_ rect: CGRect, in ctx: CGContext) {
        if let paper { ctx.drawPaper(paper, in: rect) }
        else {
            ctx.setFillColor(CGColor(srgbRed: 244/255, green: 240/255, blue: 230/255, alpha: 1))
            ctx.fill(rect)
        }
    }

    @MainActor static func shadow(_ view: NSView, radius: CGFloat, offset: CGFloat, inset: CGFloat = 0) {
        view.clipsToBounds = false
        let shadow = NSShadow()
        shadow.shadowColor = NSColor(srgbRed: 0.07, green: 0.04, blue: 0.01, alpha: 0.55)
        shadow.shadowBlurRadius = radius
        shadow.shadowOffset = CGSize(width: 0, height: view.isFlipped ? offset : -offset)
        view.shadow = shadow
        view.layer?.shadowPath = CGPath(rect: view.bounds.insetBy(dx: inset, dy: inset), transform: nil)
    }
}

@MainActor
struct OverviewLayout {
    enum Destination: Equatable {
        case page(Int), section(String), dropped, resume
    }

    struct Text {
        let string: NSAttributedString
        let rect: CGRect
        private let options: NSString.DrawingOptions

        init(_ title: String, font: NSFont, color: NSColor, x: CGFloat, y: CGFloat,
             width: CGFloat? = nil, lineHeight: CGFloat? = nil, balance: Bool = false,
             kern: CGFloat = 0, alignment: NSTextAlignment = .left, maxLines: Int? = nil) {
            let style = NSMutableParagraphStyle()
            style.lineBreakStrategy = .pushOut
            style.alignment = alignment
            if let lineHeight {
                style.minimumLineHeight = lineHeight
                style.maximumLineHeight = lineHeight
            }
            let text = NSAttributedString(string: title, attributes: [
                .font: font, .foregroundColor: color, .paragraphStyle: style, .kern: kern
            ])
            string = text
            func measure(_ w: CGFloat) -> CGFloat {
                let size = CGSize(width: w, height: .greatestFiniteMagnitude)
                return ceil(text.boundingRect(with: size, options: [.usesLineFragmentOrigin, .usesFontLeading]).height)
            }
            var w = width ?? ceil(text.size().width + 1)
            options = maxLines == nil ? [.usesLineFragmentOrigin, .usesFontLeading]
                                      : [.usesLineFragmentOrigin, .usesFontLeading, .truncatesLastVisibleLine]
            let h = min(measure(w), maxLines.map { ceil(CGFloat($0) * (lineHeight ?? font.pointSize)) } ?? .greatestFiniteMagnitude)
            if balance, let lineHeight, h > ceil(lineHeight) {
                var lower = w / 2
                while w - lower > 2 {
                    let mid = floor((w + lower) / 2)
                    if measure(mid) > h { lower = mid } else { w = mid }
                }
            }
            rect = CGRect(x: x, y: y, width: w, height: h)
        }

        func draw(ink: NSColor? = nil, underline: Bool = false) {
            let text: NSAttributedString
            if ink != nil || underline {
                let copy = NSMutableAttributedString(attributedString: string)
                let range = NSRange(location: 0, length: copy.length)
                if let ink { copy.addAttribute(.foregroundColor, value: ink, range: range) }
                if underline {
                    copy.addAttributes([.underlineStyle: NSUnderlineStyle.single.rawValue,
                                        .underlineColor: NSColor.paperAccent], range: range)
                }
                text = copy
            } else { text = string }
            text.draw(with: rect, options: options)
        }
    }

    struct Story {
        let page: Int
        let title: String
        let english: String
        let subject: String
        let reference: String
        let excerpt: String
        let plate: Magazine.Plate?
    }

    struct Item {
        let frame: CGRect
        let destination: Destination?
        let label: String
        let texts: [Text]
        var story: Story?

        func draw(in ctx: CGContext, current: Bool, selected: Bool, hover: Bool) {
            ctx.setShouldSmoothFonts(false)
            if story != nil {
                let folio = texts[1].rect
                texts[0].draw(ink: selected ? .paperAccent : nil)
                texts[1].draw(ink: selected || current ? .paperAccent : nil)
                if selected { circle(folio, in: ctx) }
                return
            }
            if current, case .section = destination, let title = texts.first {
                let f = title.rect
                ctx.setLineCap(.round)
                ctx.setStrokeColor(NSColor.paperAccent.withAlphaComponent(0.90).cgColor)
                ctx.setLineWidth(1.7)
                ctx.move(to: CGPoint(x: f.minX, y: f.maxY + 3))
                ctx.addQuadCurve(to: CGPoint(x: f.maxX, y: f.maxY + 1),
                                 control: CGPoint(x: f.midX + 4, y: f.maxY - 1))
                ctx.strokePath()
            }
            for (n, text) in texts.enumerated() {
                if n == 0 && (current || hover) { text.draw(ink: hover && !current ? .paperAccent : .paperInk) }
                else { text.draw() }
            }
        }

        private func circle(_ number: CGRect, in ctx: CGContext) {
            ctx.saveGState()
            ctx.translateBy(x: number.midX, y: number.midY - 0.5)
            ctx.rotate(by: -0.18)
            ctx.scaleBy(x: number.width/42, y: number.height/22)
            ctx.setLineCap(.round)
            ctx.setLineWidth(1.65)
            ctx.setStrokeColor(NSColor.paperAccent.withAlphaComponent(0.92).cgColor)
            ctx.move(to: CGPoint(x: 7, y: -12))
            ctx.addCurve(to: CGPoint(x: -17.5, y: 2), control1: CGPoint(x: -4, y: -16), control2: CGPoint(x: -18, y: -7))
            ctx.addCurve(to: CGPoint(x: 2, y: 12), control1: CGPoint(x: -17, y: 11), control2: CGPoint(x: -8, y: 14))
            ctx.addCurve(to: CGPoint(x: 17.5, y: -2), control1: CGPoint(x: 11, y: 11), control2: CGPoint(x: 18, y: 5))
            ctx.addCurve(to: CGPoint(x: -8, y: -10), control1: CGPoint(x: 17, y: -11), control2: CGPoint(x: 4, y: -15))
            ctx.strokePath()
            ctx.restoreGState()
        }
    }

    struct Leaf {
        let section: String
        var rows: Range<Int>
    }

    let size: CGSize
    let indexWidth: CGFloat
    let scale: CGFloat
    let margin: CGFloat
    let headerHeight: CGFloat
    let scrollFrame: CGRect
    let previewFrame: CGRect
    private(set) var header = [Item]()
    private(set) var items = [Item]()
    private(set) var leaves = [Leaf]()
    private(set) var current: Int?
    var book: CGRect { CGRect(x: indexWidth, y: 0, width: size.width - indexWidth, height: size.height) }

    static func frame(for geometry: SpreadGeometry) -> CGRect {
        let size = geometry.size
        let k = min(geometry.zoom, (size.width - 44) / 1780)
        let center = geometry.origin.y + 460 * geometry.zoom
        return CGRect(x: (size.width - k*1780)/2, y: center - 460*k, width: 1780*k, height: 920*k)
    }

    init(issue: Magazine, size: CGSize, resume: Int? = nil) {
        self.size = size
        let k = size.width / 1780
        scale = k
        indexWidth = size.width - 1456*k
        margin = 57*k
        headerHeight = 193*k
        scrollFrame = CGRect(x: indexWidth + margin, y: headerHeight, width: 610*k, height: 646*k)
        previewFrame = CGRect(x: indexWidth + 728*k, y: 68*k, width: 728*k, height: 852*k)
        let papers = Dictionary(uniqueKeysWithValues: (issue.source?.papers ?? []).map { ($0.id, $0) })
        let plates = issue.plates.values.flatMap { $0 }
        let notes = issue.articles.dropFirst(issue.featuredCount)
        for (name, articles) in [("Featured", issue.articles.prefix(issue.featuredCount)),
                                 ("Interested", notes.prefix(issue.interestedCount)),
                                 ("Skim", notes.suffix(issue.skimCount))] {
            for (offset, article) in articles.enumerated() {
                let paper = article.id.flatMap { papers[$0] }
                let plate = article.figure.flatMap { file in plates.first { $0.file == file } }
                entry(Story(page: article.page, title: article.title, english: paper?.originalTitle ?? article.note?.english ?? "",
                            subject: paper?.directions.joined(separator: " · ") ?? article.note?.category ?? name,
                            reference: paper?.reference ?? article.id ?? "", excerpt: article.summary, plate: plate), section: name, ordinal: offset + 1)
            }
        }
        if let start = issue.sections["Related"], let end = issue.relatedLast, end >= start {
            let related = issue.source?.papers.filter { $0.tier == "related" } ?? []
            if related.isEmpty {
                for (offset, page) in stride(from: issue.spread(start), through: issue.spread(end), by: 2).enumerated() {
                    entry(Story(page: max(start, page), title: "第 \(issue.rangeLabel(page)) 页", english: "",
                                subject: "Related", reference: "", excerpt: "", plate: nil), section: "Related", ordinal: offset + 1)
                }
            }
            for (offset, paper) in related.enumerated() {
                entry(Story(page: issue.paperPages?[paper.id] ?? start, title: paper.originalTitle, english: "",
                            subject: paper.directions.joined(separator: " · "), reference: paper.reference,
                            excerpt: paper.summary ?? "", plate: nil), section: "Related", ordinal: offset + 1)
            }
        }
        if let resume, resume <= (issue.relatedLast ?? issue.pages) {
            let start = issue.sections.values.filter { $0 <= resume }.max() ?? 1
            current = items.firstIndex { $0.story?.page == resume } ?? items.lastIndex {
                guard let page = $0.story?.page else { return false }
                return page >= start && page <= resume
            }
        }
        buildHeader(issue, resume: resume)
    }

    private mutating func entry(_ story: Story, section: String, ordinal: Int) {
        let k = scale, width = scrollFrame.width
        let gutter = 62*k
        let pt = max(11.5, 19.2*k)
        let font = Stationery.serif("SemiBold", size: pt, fallback: "Songti SC Bold")
        let title = Text(story.title, font: font, color: .paperInk, x: gutter, y: 10*k,
                         width: width - gutter, lineHeight: 1.42*pt, maxLines: 5)
        let number = Text(String(format: "%02d", ordinal), font: Stationery.serif("Regular", size: max(12, 21*k)),
                          color: .paperMuted, x: 0, y: 12*k, width: 48*k, alignment: .center)
        let h = ceil(max(title.rect.maxY, number.rect.maxY) + 12*k)
        var y = items.last?.frame.maxY ?? 0
        let i = items.count
        if leaves.last?.section != section || y + h > scrollFrame.height {
            leaves.append(Leaf(section: section, rows: i..<(i+1)))
            y = 0
        } else {
            leaves[leaves.count-1].rows = leaves.last!.rows.lowerBound..<(i+1)
        }
        let frame = CGRect(x: 0, y: y, width: width, height: h)
        items.append(Item(frame: frame, destination: .page(story.page), label: "\(story.title)，第 \(story.page) 页",
                          texts: [title, number], story: story))
    }

    func leaf(for row: Int) -> Int {
        leaves.firstIndex { $0.rows.contains(row) } ?? 0
    }

    func previewRow(on index: Int) -> Int? {
        guard leaves.indices.contains(index) else { return nil }
        let rows = leaves[index].rows
        if let current, rows.contains(current) { return current }
        return rows.first { items[$0].story?.plate != nil } ?? rows.first
    }

    private mutating func buildHeader(_ issue: Magazine, resume: Int?) {
        let k = scale
        let small = NSFont.systemFont(ofSize: max(9.5, 13*k), weight: .medium)
        let action = resume.map { "续读第 \($0) 页  →" } ?? "打开本期  →"
        let jump = Text(action, font: small, color: .paperAccent, x: 0, y: 8*k)
        let origin = CGPoint(x: book.maxX - margin - jump.rect.width, y: 29*k)
        header.append(Item(frame: CGRect(origin: origin, size: CGSize(width: jump.rect.width, height: 29*k)),
                           destination: .resume, label: issue.date + "，" + action, texts: [jump]))
        let date = Text(issue.date.replacingOccurrences(of: "-", with: "  /  ") + "    " + issue.weekday,
                        font: small, color: .paperMuted, x: 0, y: 8*k, kern: 0.3*k)
        header.append(Item(frame: CGRect(x: previewFrame.minX + 52*k, y: 29*k, width: date.rect.width, height: 29*k),
                           destination: nil, label: issue.date, texts: [date]))
        let parts = [("Featured", issue.featuredCount), ("Interested", issue.interestedCount),
                     ("Skim", issue.skimCount), ("Related", issue.relatedCount)].filter { $0.1 > 0 }
        let pt = (parts.count > 3 ? 24.0 : 27.0) * k
        let face = Stationery.serif("Regular", size: pt)
        var x = scrollFrame.minX
        for (name, count) in parts {
            let title = Text(name, font: face, color: .paperMuted, x: 0, y: 7*k)
            let n = Text(String(count), font: small, color: .paperMuted, x: title.rect.maxX + 6*k, y: 5*k)
            let box = CGRect(x: x, y: 128*k, width: n.rect.maxX + 8*k, height: 48*k)
            header.append(Item(frame: box, destination: .section(name), label: "\(name) · \(count) 篇", texts: [title,n]))
            x = box.maxX + (parts.count > 3 ? 19 : 31)*k
        }
        if !issue.dropped.isEmpty {
            let label = Text("Dropped ↗", font: small, color: .paperMuted, x: 0, y: 6*k)
            let frame = CGRect(x: scrollFrame.maxX - label.rect.width, y: 55*k, width: label.rect.width, height: 32*k)
            header.append(Item(frame: frame, destination: .dropped, label: "Dropped", texts: [label]))
        }
    }

    func foot(of leaf: Int) -> [Item] {
        let k = scale
        var foot = [Item]()
        let y = 868*k
        if leaves.indices.contains(leaf) {
            let title = "\(leaf+1)   /   \(leaves.count)"
            let number = Text(title, font: Stationery.serif("Regular", size: max(11, 17*k)), color: .paperInk, x: 0, y: 9*k)
            let rect = CGRect(x: scrollFrame.midX-number.rect.width/2, y: y, width: number.rect.width, height: 40*k)
            foot.append(Item(frame: rect, destination: nil, label: title, texts: [number]))
        }
        return foot
    }

    func drawSheet(in ctx: CGContext) {
        let k = scale
        let heading = Text("Contents", font: Stationery.serif("Light", size: 75*k), color: .paperInk,
                           x: scrollFrame.minX, y: 37*k, kern: -2.8*k)
        heading.draw()
        ctx.setFillColor(NSColor.paperLine.cgColor)
        ctx.fill(CGRect(x: previewFrame.minX + 52*k, y: 66*k, width: 619*k, height: 1))
        ctx.fill(CGRect(x: scrollFrame.minX, y: 855*k, width: scrollFrame.width, height: 1))
    }
}
