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
        let rich: TitleLayout?
        let string: NSAttributedString
        let rect: CGRect
        private let options: NSString.DrawingOptions

        init(_ title: String, markdown: Bool = false, font: NSFont, color: NSColor, x: CGFloat, y: CGFloat,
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
            rich = markdown ? TitleLayout(title, font: font, color: color, width: width ?? text.size().width,
                                          leading: lineHeight ?? font.pointSize, balance: balance, kern: kern, maxLines: maxLines) : nil
            var w = width ?? ceil(text.size().width + 1)
            options = maxLines == nil ? [.usesLineFragmentOrigin, .usesFontLeading]
                                      : [.usesLineFragmentOrigin, .usesFontLeading, .truncatesLastVisibleLine]
            if let rich {
                rect = CGRect(x: x, y: y, width: w, height: ceil(rich.fragment.usedHeight))
                return
            }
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
            if let rich { return rich.draw(at: rect, ink: ink) }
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

    struct Item {
        var frame: CGRect
        let destination: Destination
        let label: String
        let texts: [Text]
        var plate: Magazine.Plate?
        var thumbnail: CGRect?

        func draw(in ctx: CGContext, current: Bool, hover: Bool, picture: CGImage? = nil) {
            ctx.setShouldSmoothFonts(false)
            if case .page = destination {
                ctx.setFillColor(NSColor.paperLine.cgColor)
                ctx.fill(CGRect(x: 0, y: 0, width: frame.width, height: 1))
                if let thumbnail {
                    ctx.setFillColor(NSColor.plateTone.cgColor)
                    ctx.addPath(CGPath(roundedRect: thumbnail, cornerWidth: 5, cornerHeight: 5, transform: nil))
                    ctx.fillPath()
                    if let picture {
                        ctx.drawPlate(picture, in: thumbnail.insetBy(dx: thumbnail.width*0.06, dy: thumbnail.height*0.07))
                    }
                }
                texts[0].draw(ink: current || (hover && texts[0].rich != nil) ? .paperAccent : nil, underline: hover)
                for text in texts.dropFirst() { text.draw() }
            } else if destination == .resume {
                for text in texts.dropLast() { text.draw() }
                texts.last?.draw(underline: hover)
            } else {
                texts.first?.draw(ink: current || hover ? .paperInk : nil)
                for text in texts.dropFirst() { text.draw() }
            }
        }
    }

    struct Section {
        let name: String
        let y: CGFloat
        let rows: Range<Int>
        let heading: [Text]
    }

    let indexWidth: CGFloat
    let scale: CGFloat
    let scrollFrame: CGRect
    let columns: Int
    private(set) var header = [Item]()
    private(set) var items = [Item]()
    private(set) var sections = [Section]()
    private(set) var current: Int?
    var height: CGFloat { max(scrollFrame.height, (items.last?.frame.maxY ?? 0) + 64*scale) }

    static func frame(for geometry: SpreadGeometry) -> CGRect {
        let size = geometry.size
        let top = min(geometry.origin.y, 54)
        let k = min((size.width - 34)/1494, (size.height - top - SpreadGeometry.footerHeight)/937)
        return CGRect(x: (size.width - 1494*k)/2, y: top, width: 1494*k, height: 937*k)
    }

    init(issue: Magazine, size: CGSize, resume: Int? = nil) {
        let k = size.width / 1494
        scale = k
        indexWidth = 276*k
        columns = size.width < 940 ? 1 : 2
        let top = k < 0.68 ? 90*k : 57*k
        scrollFrame = CGRect(x: 343*k, y: top, width: 1084*k, height: size.height - top)
        let papers = Dictionary(uniqueKeysWithValues: (issue.source?.papers ?? []).map { ($0.id, $0) })
        let plates = issue.plates.values.flatMap { $0 }
        let notes = issue.articles.dropFirst(issue.featuredCount)
        for (name, articles) in [("Featured", issue.articles.prefix(issue.featuredCount)),
                                 ("Interested", notes.prefix(issue.interestedCount)),
                                 ("Skim", notes.suffix(issue.skimCount))] where !articles.isEmpty {
            let start = items.count
            for article in articles {
                let paper = article.id.flatMap { papers[$0] }
                let plate = article.figure.flatMap { file in plates.first { $0.file == file } }
                entry(article.page, article.title, paper?.originalTitle ?? article.note?.english ?? article.summary, plate)
            }
            arrange(name, from: start, count: articles.count)
        }
        if let start = issue.sections["Related"], let end = issue.relatedLast, end >= start {
            let first = items.count
            let related = issue.source?.papers.filter { $0.tier == "related" } ?? []
            if related.isEmpty {
                for page in stride(from: issue.spread(start), through: issue.spread(end), by: 2) {
                    entry(max(start, page), "第 \(issue.rangeLabel(page)) 页", "", nil)
                }
            }
            for paper in related {
                entry(issue.paperPages?[paper.id] ?? start, paper.originalTitle, paper.summary ?? "", nil)
            }
            arrange("Related", from: first, count: issue.relatedCount)
        }
        if let resume, resume <= (issue.relatedLast ?? issue.pages) {
            let start = issue.sections.values.filter { $0 <= resume }.max() ?? 1
            current = items.firstIndex { $0.destination == .page(resume) } ?? items.lastIndex {
                guard case .page(let page) = $0.destination else { return false }
                return page >= start && page <= resume
            }
        }
        buildHeader(issue)
    }

    private mutating func entry(_ page: Int, _ title: String, _ subtitle: String, _ plate: Magazine.Plate?) {
        let k = scale
        let width = columns == 1 ? scrollFrame.width : (scrollFrame.width - 34*k)/2
        let image = plate == nil ? nil : CGRect(x: 0, y: 16*k, width: 116*k, height: 88*k)
        let x = image == nil ? 0 : 130*k
        let pt = max(12.5, 14.5*k)
        let font = Stationery.serif("SemiBold", size: pt, fallback: "Songti SC Bold")
        let headline = Text(title, markdown: true, font: font, color: .paperInk, x: x, y: 16*k,
                            width: width - x, lineHeight: 1.45*pt)
        var labels = [headline]
        if !subtitle.isEmpty && subtitle != title {
            let small = max(11.5, 13*k)
            labels.append(Text(subtitle, markdown: true, font: Stationery.serif("Regular", size: small),
                               color: .paperMuted, x: x, y: headline.rect.maxY + 4*k,
                               width: width - x, lineHeight: 1.5*small))
        }
        let h = max(labels.last!.rect.maxY, image?.maxY ?? 0) + 17*k
        items.append(Item(frame: CGRect(x: 0, y: 0, width: width, height: h), destination: .page(page),
                          label: "\(title)，第 \(page) 页", texts: labels, plate: plate, thumbnail: image))
    }

    private mutating func arrange(_ name: String, from first: Int, count: Int) {
        let k = scale
        let y = first == 0 ? 26*k : items[first-1].frame.maxY + 30*k
        let title = Text(name, font: Stationery.serif("Light", size: 34*k), color: .paperInk,
                         x: 0, y: y + 12*k, kern: -0.68*k)
        let n = Text("\(count) 篇", font: .systemFont(ofSize: max(10, 12*k), weight: .medium), color: .paperMuted,
                     x: 0, y: y + 28*k, width: scrollFrame.width, alignment: .right)
        sections.append(Section(name: name, y: y, rows: first..<items.count, heading: [title, n]))
        var top = y + 68*k
        for i in stride(from: first, to: items.count, by: columns) {
            let row = i..<min(i+columns, items.count)
            let h = row.map { items[$0].frame.height }.max()!
            for j in row {
                let w = items[j].frame.width
                items[j].frame = CGRect(x: j == i ? 0 : scrollFrame.width-w, y: top, width: w, height: h)
            }
            top += h
        }
    }

    private mutating func buildHeader(_ issue: Magazine) {
        let k = scale
        let font = NSFont.systemFont(ofSize: max(10, 12*k), weight: .medium)
        let date = Text(String(issue.date.suffix(5)), font: .monospacedDigitSystemFont(ofSize: max(11, 13.5*k), weight: .medium),
                        color: .paperAccent, x: 0, y: 6*k)
        let weekday = Text(issue.weekday, font: font, color: .paperMuted, x: date.rect.maxX + 9*k, y: 7*k)
        let jump = Text("打开本期 →", font: font, color: .paperAccent, x: weekday.rect.maxX + 19*k, y: 7*k)
        let frame = CGRect(x: scrollFrame.minX, y: (k < 0.68 ? 7 : 23)*k, width: jump.rect.maxX, height: 32*k)
        header.append(Item(frame: frame, destination: .resume, label: issue.date + "，打开本期", texts: [date, weekday, jump]))
        var edge = scrollFrame.maxX
        var parts = sections.map { ($0.name, $0.name == "Related" ? issue.relatedCount : $0.rows.count, Destination.section($0.name)) }
        if !issue.dropped.isEmpty { parts.append(("Dropped", issue.dropped.count, .dropped)) }
        for (name, count, target) in parts.reversed() {
            let title = Text(name, font: font, color: .paperMuted, x: 0, y: 7*k, kern: 0.45*k)
            let n = Text(String(count) + (target == .dropped ? " ↗" : ""), font: .systemFont(ofSize: max(9, 11*k)),
                         color: NSColor.paperMuted.withAlphaComponent(0.65), x: title.rect.maxX + 5*k, y: 8*k)
            let box = CGRect(x: edge-n.rect.maxX, y: scrollFrame.minY-34*k, width: n.rect.maxX, height: 32*k)
            header.append(Item(frame: box, destination: target, label: "\(name) · \(count) 篇", texts: [title,n]))
            edge = box.minX - 26*k
        }
    }

    func drawHeadings(in ctx: CGContext) {
        for section in sections {
            ctx.setFillColor(NSColor.paperInk.cgColor)
            ctx.fill(CGRect(x: 0, y: section.y, width: scrollFrame.width, height: 2*scale))
            for text in section.heading { text.draw() }
        }
    }
}
