import AppKit
import MarkdownCore
import MarkdownUI

struct TitleLayout {
    let flow: MarkdownFlow
    let fragment: MarkdownFragment
    let palette: MarkdownPalette
    let color: NSColor

    init?(_ title: String, font: NSFont, color: NSColor, width: CGFloat, leading: CGFloat,
          balance: Bool, kern: CGFloat, maxLines: Int?) {
        guard title.contains(where: { "$*_`~^".contains($0) }) else { return nil }
        let document = MarkdownDocument(title)
        guard document.blocks.count == 1, let block = document.blocks.first, block.kind == .paragraph,
              block.inlines.contains(where: { $0.kind != .text }) else { return nil }
        var theme = MarkdownTheme.sample(dark: false)
        let family = CTFontCopyFamilyName(font) as String
        theme.typography.fonts.body = [family, "Noto Serif SC", "Songti SC"]
        theme.typography.metrics.bodySize = font.pointSize
        theme.typography.metrics.bodyWeight = font.fontDescriptor.symbolicTraits.contains(.bold) ? 700 : 400
        theme.typography.metrics.strongWeight = 900
        theme.typography.metrics.lineHeight = leading / font.pointSize
        theme.typography.paragraphs.body.lineBreaking = balance ? .balanced : .lineByLine
        theme.typography.paragraphs.body.trackingEms = kern / font.pointSize
        let resources = ArticleResources(math: try? MarkdownAssets.engines())
        flow = MarkdownFlow(document, typography: theme.typography, resources: resources)
        fragment = flow.fill(MarkdownRegion(width: width, height: maxLines.map { leading * CGFloat($0) } ?? .infinity))
        guard !fragment.isEmpty else { return nil }
        palette = theme.palette
        self.color = color
    }

    func draw(at rect: CGRect, ink: NSColor?) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        var palette = palette
        let c = (ink ?? color).usingColorSpace(.sRGB) ?? color
        palette.colors.ink = MDColor(c.redComponent, c.greenComponent, c.blueComponent, c.alphaComponent)
        ctx.saveGState()
        ctx.translateBy(x: rect.minX, y: rect.minY)
        fragment.draw(in: ctx, clip: CGRect(origin: .zero, size: rect.size), palette: palette) { _ in nil }
        ctx.restoreGState()
    }
}
