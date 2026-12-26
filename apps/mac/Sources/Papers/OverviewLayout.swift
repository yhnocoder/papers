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

@MainActor
enum Stationery {
    static let paper = try? image("paper.webp", limit: 836)
    private static let fonts = MagazineFonts()

    static func serif(_ style: String, size: CGFloat, fallback: String = "Songti SC") -> NSFont {
        fonts.serif(style, size: size, fallback: fallback)
    }

    static func fill(_ rect: CGRect, in ctx: CGContext) {
        if let paper { ctx.drawPaper(paper, in: rect) }
        else {
            ctx.setFillColor(CGColor(srgbRed: 244/255, green: 240/255, blue: 230/255, alpha: 1))
            ctx.fill(rect)
        }
    }

    static func shadow(_ view: NSView, radius: CGFloat, offset: CGFloat, inset: CGFloat = 0) {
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
        case page(Int), section(String), dropped, editions, resume
    }

    struct Thumbnail: Equatable, Sendable {
        let row: Int
        let file: String
        let limit: Int
    }

    struct Text {
        let string: NSAttributedString
        let rect: CGRect

        init(_ title: String, font: NSFont, color: NSColor, x: CGFloat, y: CGFloat,
             width: CGFloat? = nil, lineHeight: CGFloat? = nil, balance: Bool = false,
             kern: CGFloat = 0, alignment: NSTextAlignment = .left) {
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
            let h = measure(w)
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
            text.draw(with: rect, options: [.usesLineFragmentOrigin, .usesFontLeading])
        }
    }

    struct Item {
        var frame: CGRect
        let destination: Destination?
        let label: String
        let texts: [Text]
        var rule: CGFloat = 0
        var figure: String?
        var bed: CGRect?
        var inset: CGFloat = 0
        var marker = false

        var imageLimit: Int {
            guard let bed else { return 0 }
            let edge = max(bed.width, bed.height) - 2 * inset
            return min(rule == 0 ? 1440 : 320, 64 * Int(ceil(edge / 32)))
        }

        func draw(in ctx: CGContext, image: CGImage?, current: Bool, hover: Bool) {
            ctx.setShouldSmoothFonts(false)
            if rule > 0 {
                ctx.setFillColor((rule > 1 ? NSColor.paperInk : .paperLine).cgColor)
                ctx.fill(CGRect(x: 0, y: 0, width: frame.width, height: rule))
            }
            if let bed {
                ctx.setFillColor(NSColor.plateTone.cgColor)
                ctx.addPath(CGPath(roundedRect: bed, cornerWidth: 5, cornerHeight: 5, transform: nil))
                ctx.fillPath()
                if let image { ctx.drawPlate(image, in: bed.insetBy(dx: inset, dy: inset)) }
            }
            if marker {
                let fill = current ? NSColor.paperAccent : NSColor.paperMuted.withAlphaComponent(hover ? 0.42 : 0.17)
                ctx.setFillColor(fill.cgColor)
                let rect = CGRect(origin: .zero, size: frame.size)
                ctx.addPath(CGPath(roundedRect: rect, cornerWidth: 2, cornerHeight: 2, transform: nil))
                ctx.fillPath()
            }
            for (n, text) in texts.enumerated() {
                if n == 0, case .page = destination {
                    text.draw(ink: current ? .paperAccent : nil, underline: hover)
                } else if n == 0 && (current || hover) {
                    text.draw(ink: .paperInk)
                } else {
                    text.draw()
                }
            }
            if destination == .editions {
                let x = frame.width - 9, y = frame.height / 2
                ctx.setStrokeColor((hover ? NSColor.paperAccent : .paperMuted).cgColor)
                ctx.setLineWidth(1.2)
                ctx.setLineCap(.round)
                ctx.move(to: CGPoint(x: x-3.5, y: y-1.5))
                ctx.addLine(to: CGPoint(x: x, y: y+1.5))
                ctx.addLine(to: CGPoint(x: x+3.5, y: y-1.5))
                ctx.strokePath()
            }
        }
    }

    let size: CGSize
    let indexWidth: CGFloat
    var contentWidth: CGFloat { size.width - indexWidth }
    let scale: CGFloat
    let margin: CGFloat
    let headerHeight: CGFloat
    private(set) var header = [Item]()
    private(set) var items = [Item]()
    private(set) var sections = [(name: String, y: CGFloat)]()
    private(set) var height: CGFloat = 0
    private(set) var current: Int?

    var scrollFrame: CGRect {
        CGRect(x: indexWidth, y: headerHeight, width: contentWidth - 5, height: size.height - headerHeight - 5)
    }

    func scrollOffset(_ y: CGFloat, revealing frame: CGRect? = nil) -> CGFloat {
        let visible = scrollFrame.height
        var target = y
        if let frame, frame.minY < y || frame.maxY > y + visible {
            target = frame.minY - max(12, (visible - frame.height) / 2)
        }
        return max(0, min(target, height - visible))
    }

    func initialOffset(_ saved: CGFloat?) -> CGFloat {
        if let saved { return scrollOffset(saved) }
        return scrollOffset(0, revealing: current.map { items[$0].frame })
    }

    func thumbnails(at offset: CGFloat, padding: CGFloat = 1) -> [Thumbnail] {
        let viewport = CGRect(origin: CGPoint(x: 0, y: offset), size: scrollFrame.size).insetBy(dx: 0, dy: -padding)
        return items.enumerated().compactMap { i, item in
            guard item.frame.intersects(viewport), let file = item.figure else { return nil }
            return Thumbnail(row: i, file: file, limit: item.imageLimit)
        }
    }

    func drawSheet(in context: CGContext) {
        context.saveGState()
        context.addPath(PaperStack.outline(CGRect(origin: .zero, size: size)))
        context.clip()
        Stationery.fill(CGRect(origin: .zero, size: size), in: context)
        if indexWidth > 0 {
            let color = NSColor(srgbRed: 0.39, green: 0.30, blue: 0.13, alpha: 1)
            let colors = [0.045, 0.025, 0.078].map { color.withAlphaComponent($0).cgColor }
            let shadow = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: colors as CFArray,
                                    locations: [0, 0.94, 1])!
            context.drawLinearGradient(shadow, start: .zero, end: CGPoint(x: indexWidth, y: 0), options: [])
            context.setFillColor(NSColor.paperLine.cgColor)
            context.fill(CGRect(x: indexWidth - 1, y: 0, width: 1, height: size.height))
        }
        context.setFillColor(NSColor.paperLine.cgColor)
        context.fill(CGRect(x: indexWidth + margin, y: headerHeight - 1, width: contentWidth - 2 * margin, height: 1))
        context.restoreGState()
    }

    static func frame(for geometry: SpreadGeometry) -> CGRect {
        let size = geometry.size
        let k = geometry.zoom
        let width = min(size.width - 12, max(1494 * k, min(1080, size.width - 24)))
        let y = floor(geometry.origin.y - min(7, 6 * k))
        let height = min(937 * k, size.height - y - 32)
        return CGRect(x: floor((size.width - width) / 2), y: y,
                      width: floor(width), height: floor(height))
    }

    init(issue: Magazine, size: CGSize, indexOpen: Bool = false, resume: Int? = nil) {
        self.size = size
        indexWidth = indexOpen ? min(352, max(182, round(size.width * 0.21))) : 0
        let width = size.width - indexWidth
        scale = min(1.35, max(0.90, width / 1494))
        margin = (width * 67 / 1494).rounded()
        headerHeight = ((width < 680 ? 90 : 60) * scale).rounded()
        buildHeader(issue, resume: resume)
        height = 26 * scale
        let top = issue.featuredCount > 3 ? 2 : issue.featuredCount
        if top > 0 {
            sections.append(("Featured", 0))
            rows(issue.articles.prefix(top), columns: top, lead: true)
            rows(issue.articles.dropFirst(top).prefix(issue.featuredCount - top), columns: 2, lead: false)
        }
        let notes = issue.articles.dropFirst(issue.featuredCount)
        if !notes.isEmpty {
            section("Interested", count: notes.count)
            rows(notes, columns: width < 650 ? 1 : width < 1140 ? 2 : 3, lead: false)
        }
        if let start = issue.sections["Related"], let end = issue.relatedLast, end >= start {
            section("Related", count: issue.relatedCount)
            var x = margin
            for page in stride(from: issue.spread(start), through: issue.spread(end), by: 2) {
                if x + 24 * scale > width - margin {
                    height += 40 * scale
                    x = margin
                }
                let rect = CGRect(x: x, y: height, width: 24 * scale, height: 31 * scale)
                items.append(Item(frame: rect, destination: .page(max(start, page)),
                                  label: "第 \(issue.rangeLabel(page)) 页", texts: [], marker: true))
                x += 33 * scale
            }
            height += 31 * scale
        }
        for i in items.indices {
            if let file = items[i].figure { items[i].figure = issue.resource(file) }
        }
        if let resume, resume <= (issue.relatedLast ?? issue.pages) {
            let start = issue.sections.values.filter { $0 <= resume }.max() ?? 1
            current = items.lastIndex {
                if case .page(let page) = $0.destination { return page >= start && page <= resume }
                return false
            }
        }
        height = ceil(height + 64 * scale)
    }

    private mutating func buildHeader(_ issue: Magazine, resume: Int?) {
        let k = scale
        let y = headerHeight - 29 * k
        let font = NSFont.systemFont(ofSize: 12 * k, weight: .medium)
        let date = String(issue.date.suffix(5))
        let number = Text(date, font: .monospacedDigitSystemFont(ofSize: 13.5 * k, weight: .medium),
                          color: .paperAccent, x: 5, y: 8, kern: 0.4)
        let day = Text(issue.weekday, font: font, color: .paperMuted, x: number.rect.maxX + 7 * k, y: 8 + k)
        let origin = CGPoint(x: indexWidth + margin - 5, y: round(31 * k) - 8)
        var dateTexts = [number, day]
        var dateWidth = day.rect.maxX + 23
        var label = issue.date + "，选择刊期"
        if indexWidth > 0 {
            let action = resume.map { "续读第 \($0) 页 →" } ?? "打开本期 →"
            let button = Text(action, font: font, color: .paperAccent, x: day.rect.maxX + 18 * k, y: 8 + k)
            dateTexts.append(button)
            dateWidth = button.rect.maxX + 6
            label = issue.date + "，" + action
        }
        let box = CGRect(origin: origin, size: CGSize(width: dateWidth, height: 28 * k))
        header.append(Item(frame: box, destination: indexWidth == 0 ? .editions : .resume, label: label, texts: dateTexts))
        var x = size.width - margin
        for (name, count) in [("Dropped", issue.dropped.count), ("Related", issue.relatedCount),
                              ("Interested", issue.articles.count - issue.featuredCount), ("Featured", issue.featuredCount)] where count > 0 {
            let nameText = Text(name, font: font, color: .paperMuted, x: 7, y: 8 + k, kern: 0.45 * k)
            let total = Text("\(count)" + (name == "Dropped" ? " ↗" : ""),
                             font: .systemFont(ofSize: 11 * k), color: .paperMuted.withAlphaComponent(0.7),
                             x: nameText.rect.maxX + 5 * k, y: 8 + 2 * k)
            let rect = CGRect(x: x - total.rect.maxX, y: y - 8, width: total.rect.maxX + 7, height: 28 * k)
            header.append(Item(frame: rect, destination: name == "Dropped" ? .dropped : .section(name),
                               label: "\(name) · \(count) 篇", texts: [nameText, total]))
            x = rect.minX + 7 - 26 * k
        }
    }

    private mutating func section(_ name: String, count: Int) {
        let k = scale
        let width = contentWidth - 2 * margin
        sections.append((name, height))
        let heading = Text(name, font: Stationery.serif("Light", size: 34 * k, fallback: "Baskerville"),
                           color: .paperInk, x: 0, y: 16 * k, kern: -0.68 * k)
        let total = Text("\(count) 篇", font: .systemFont(ofSize: 12 * k, weight: .medium),
                         color: .paperMuted, x: width - 70 * k, y: 29 * k, width: 70 * k, alignment: .right)
        let frame = CGRect(x: margin, y: height, width: width, height: ceil((name == "Related" ? 73 : 68) * k))
        items.append(Item(frame: frame, destination: nil, label: name, texts: [heading, total], rule: 2))
        height += frame.height
    }

    private mutating func rows(_ entries: ArraySlice<Magazine.Article>, columns: Int, lead: Bool) {
        guard !entries.isEmpty else { return }
        let k = scale
        let gap: CGFloat = (columns == 3 ? 34 : 44) * k
        let width = floor((contentWidth - 2 * margin - CGFloat(columns - 1) * gap) / CGFloat(columns))
        for start in stride(from: entries.startIndex, to: entries.endIndex, by: columns) {
            let row = entries[start..<min(entries.endIndex, start + columns)]
            let first = items.count
            var bottom = height
            for (offset, article) in row.enumerated() {
                let x = margin + CGFloat(offset) * (width + gap)
                let item = entry(article, x: x, width: width, lead: lead, columns: columns)
                items.append(item)
                bottom = max(bottom, item.frame.maxY)
            }
            for i in first..<items.count { items[i].frame.size.height = bottom - height }
            height = ceil(bottom)
        }
        height += (lead ? 38 : 30) * k
    }

    private func entry(_ article: Magazine.Article, x: CGFloat, width: CGFloat, lead: Bool, columns: Int) -> Item {
        let k = scale
        let single = lead && columns == 1
        let wide = !lead && columns == 2 && contentWidth >= 1140
        let compact = !lead && columns > 1 && contentWidth < 880
        let thumb = (wide ? 168 : compact ? 86 : 116) * k
        let top = (lead ? 0 : wide ? 18 : 16) * k
        var bed: CGRect?
        var left: CGFloat = 0
        var y = top - (lead ? 0 : 4 * k)
        if article.figure != nil {
            if single {
                bed = CGRect(x: 0, y: 0, width: width/2 - 22*k, height: 236*k)
                left = width/2 + 22*k
            } else if lead {
                let h = min((columns == 3 ? 190 : 236) * k, width * 0.46)
                bed = CGRect(x: 0, y: 0, width: width, height: h)
                y = h + 8*k
            } else {
                bed = CGRect(x: 0, y: top, width: thumb, height: (wide ? 112 : compact ? 68 : 88) * k)
                left = thumb + (compact ? 10 : 14) * k
            }
        }
        let titleSize = (lead ? (columns == 3 ? 19 : 22) : wide ? 17 : 14.5) * k
        let bodySize = (lead ? 14.5 : wide ? 13.5 : 13) * k
        let bold = Stationery.serif("SemiBold", size: titleSize, fallback: "Songti SC Bold")
        let serif = Stationery.serif("Regular", size: bodySize)
        let title = Text(article.title, font: bold, color: .paperInk, x: left, y: y, width: width - left,
                         lineHeight: titleSize * (lead ? 1.4 : 1.45), balance: lead)
        let summary = Text(article.summary, font: serif, color: .paperMuted, x: left,
                           y: title.rect.maxY + (lead ? 6 : 4) * k, width: width - left,
                           lineHeight: bodySize * (lead ? 1.6 : 1.5))
        let h = max(bed?.maxY ?? 0, summary.rect.maxY) + (lead ? 0 : 20*k)
        return Item(frame: CGRect(x: x, y: height, width: width, height: ceil(h)), destination: .page(article.page),
                    label: "\(article.title)，第 \(article.page) 页", texts: [title, summary],
                    rule: lead ? 0 : 1, figure: article.figure, bed: bed, inset: (lead ? 14 : 7) * k)
    }
}
