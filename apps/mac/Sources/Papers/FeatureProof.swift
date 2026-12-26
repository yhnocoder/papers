import AppKit

struct FeatureProof: Sendable {
    let article: Magazine.Article
    let plate: Magazine.Plate?
    let left: Data
    let right: Data
    let bands: Bands
    let selectable: Selectable

    struct Selectable: @unchecked Sendable {
        let links: [OverviewLayout.Text]
        let labels: [OverviewLayout.Text]
        let frames: [[CTFrame]]
        let text: String
    }

    struct Bands: Sendable {
        let english: CGFloat
        let byline: CGFloat
        let illustration: CGFloat
        let columns: CGFloat
        let continuationBottom: CGFloat
    }

    init(article: Magazine.Article, note: Magazine.Note, source: Magazine.Plate?) {
        self.article = article
        let fonts = MagazineFonts()
        let header = Header(article.title, note: note, id: article.id)
        let artTop = header.bottom + 16
        var picture: Magazine.Plate?
        var description: OverviewLayout.Text?
        var top = artTop
        if let source {
            let factor = min(604 / source.frame.width, min(318, 632 - artTop) / source.frame.height)
            let width = source.frame.width * factor
            let frame = CGRect(x: 350 - width / 2, y: top + 10, width: width, height: source.frame.height * factor)
            picture = Magazine.Plate(file: source.file, frame: frame, label: source.label, caption: source.caption)
            let caption = source.caption.replacingOccurrences(of: #"^图\s*\d+\s*[：:]\s*"#, with: "", options: .regularExpression)
            let label = OverviewLayout.Text(caption, font: fonts.serif("Regular", size: 13.5), color: .paperMuted,
                                            x: 78, y: frame.maxY + 18, width: 586, lineHeight: 22)
            description = label
            top = label.rect.maxY + 14
        }
        plate = picture
        let body = Self.columns(note.body.joined(separator: "\n"), top: top, fonts: fonts)
        selectable = Selectable(links: header.links, labels: [header.title, header.english, header.authors, header.category] + header.links + [description].compactMap { $0 },
                                frames: body.map(\.frames), text: note.body.joined(separator: "\n"))
        bands = Bands(english: header.english.rect.minY, byline: header.line, illustration: artTop,
                      columns: top, continuationBottom: body[1].divider.maxY)
        left = Self.pdf { ctx in
            header.draw(ctx)
            if let picture, let description {
                let backing = CGRect(x: 36, y: artTop, width: 628, height: picture.frame.height + 20)
                ctx.setFillColor(NSColor.plateTone.cgColor)
                ctx.addPath(CGPath(roundedRect: backing, cornerWidth: 5, cornerHeight: 5, transform: nil))
                ctx.fillPath()
                OverviewLayout.Text(picture.label, font: .systemFont(ofSize: 12, weight: .medium),
                                    color: .paperAccent, x: 36, y: description.rect.minY + 3, kern: 0.8).draw()
                description.draw()
            }
            body[0].draw(ctx)
        }
        right = Self.pdf { body[1].draw($0) }
    }

    private struct Header {
        let title: OverviewLayout.Text
        let english: OverviewLayout.Text
        let authors: OverviewLayout.Text
        let category: OverviewLayout.Text
        let links: [OverviewLayout.Text]
        let line: CGFloat
        let bottom: CGFloat

        init(_ headline: String, note: Magazine.Note, id: String?) {
            title = OverviewLayout.Text(headline, font: NSFont(name: "Songti SC Bold", size: 27) ?? .boldSystemFont(ofSize: 27),
                                        color: .paperInk, x: 36, y: 65, width: 628, lineHeight: 34, balance: true, kern: 0.27)
            english = OverviewLayout.Text(note.english, font: NSFont(name: "Georgia-Italic", size: 14.5) ?? .systemFont(ofSize: 14.5),
                                          color: .paperMuted, x: 36, y: title.rect.maxY + 6, width: 628, lineHeight: 20.3)
            line = english.rect.maxY + 10
            let sans = NSFont.systemFont(ofSize: 12)
            var edge: CGFloat = 664
            var items = [OverviewLayout.Text]()
            if let id, let version = note.version {
                for label in ["en", "\(id)v\(version)"] {
                    edge -= ceil((label as NSString).size(withAttributes: [.font: sans]).width + 1)
                    items.insert(OverviewLayout.Text(label, font: sans, color: .paperInk, x: edge, y: line + 6, lineHeight: 19), at: 0)
                    edge -= 14
                }
            }
            links = items
            category = OverviewLayout.Text(note.category, font: sans, color: .paperMuted,
                                           x: 36, y: line + 6, width: edge - 36, lineHeight: 19, kern: 0.9, alignment: .right)
            let width = edge - 54 - (note.category as NSString).size(withAttributes: [.font: sans, .kern: 0.9]).width
            authors = OverviewLayout.Text(note.authors, font: sans, color: .paperMuted,
                                          x: 36, y: line + 6, width: width, lineHeight: 19)
            bottom = max(authors.rect.maxY, category.rect.maxY) + 6
        }

        func draw(_ ctx: CGContext) {
            title.draw()
            english.draw()
            authors.draw()
            category.draw()
            links.forEach { $0.draw() }
            ctx.setFillColor(NSColor.paperLine.cgColor)
            for y in [line, bottom] { ctx.fill(CGRect(x: 36, y: y, width: 628, height: 1)) }
        }
    }

    private struct Columns {
        let frames: [CTFrame]
        let divider: CGRect

        func draw(_ ctx: CGContext) {
            ctx.setFillColor(NSColor.paperLine.cgColor)
            ctx.fill(divider)
            ctx.saveGState()
            ctx.translateBy(x: 0, y: 920)
            ctx.scaleBy(x: 1, y: -1)
            ctx.textMatrix = .identity
            for frame in frames { CTFrameDraw(frame, ctx) }
            ctx.restoreGState()
        }
    }

    private static func columns(_ text: String, top: CGFloat, fonts: MagazineFonts) -> [Columns] {
        var result = [Columns]()
        for size in stride(from: CGFloat(14.5), through: 11, by: -0.25) {
            let style = NSMutableParagraphStyle()
            style.alignment = .justified
            style.firstLineHeadIndent = 2 * size
            let step = size * 1.74
            style.minimumLineHeight = step
            style.maximumLineHeight = step
            let story = NSAttributedString(string: text, attributes: [
                .font: fonts.serif("Regular", size: size), .paragraphStyle: style,
                .foregroundColor: NSColor(srgbRed: 42/255, green: 39/255, blue: 34/255, alpha: 1)
            ])
            let typesetter = CTFramesetterCreateWithAttributedString(story)
            var cursor = 0
            func columns(x: CGFloat, y: CGFloat, height: CGFloat) -> Columns {
                var frames = [CTFrame]()
                for left in [x, x + 329.5] where cursor < story.length {
                    let box = CGRect(x: left, y: 920 - y - height, width: 298.5, height: height)
                    let frame = CTFramesetterCreateFrame(typesetter, CFRange(location: cursor, length: 0),
                                                         CGPath(rect: box, transform: nil), nil)
                    cursor += CTFrameGetVisibleStringRange(frame).length
                    frames.append(frame)
                }
                return Columns(frames: frames, divider: CGRect(x: x + 313.5, y: y, width: 1, height: height))
            }
            let left = columns(x: 36, y: top, height: 894 - top)
            let start = cursor
            let right = columns(x: 64, y: 65, height: 829)
            result = [left, right]
            guard cursor == story.length else { continue }
            let rows = right.frames.reduce(0) { $0 + CFArrayGetCount(CTFrameGetLines($1)) }
            cursor = start
            let balanced = columns(x: 64, y: 65, height: min(829, ceil(Double(rows) / 2) * step + 2))
            if cursor == story.length { result[1] = balanced }
            break
        }
        return result
    }

    static func pdf(_ draw: (CGContext) -> Void) -> Data {
        let data = NSMutableData()
        var box = SpreadGeometry.page
        let ctx = CGContext(consumer: CGDataConsumer(data: data)!, mediaBox: &box, nil)!
        ctx.beginPDFPage(nil)
        ctx.translateBy(x: 0, y: box.height)
        ctx.scaleBy(x: 1, y: -1)
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: true)
        draw(ctx)
        NSGraphicsContext.restoreGraphicsState()
        ctx.endPDFPage()
        ctx.closePDF()
        return data as Data
    }

    static func printPage(_ data: Data, in ctx: CGContext) throws {
        guard let provider = CGDataProvider(data: data as CFData),
              let pdf = CGPDFDocument(provider), let page = pdf.page(at: 1) else { throw CocoaError(.fileReadCorruptFile) }
        ctx.saveGState()
        ctx.translateBy(x: 0, y: 920)
        ctx.scaleBy(x: 1, y: -1)
        ctx.drawPDFPage(page)
        ctx.restoreGState()
    }
}
