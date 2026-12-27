import SwiftUI
import MarkdownCore
import MarkdownUI

final class Notepaper: NSView {
    override var isFlipped: Bool { true }
    let content: NSView
    private var closing = false

    override func hitTest(_ point: NSPoint) -> NSView? {
        closing ? nil : super.hitTest(point)
    }

    override func mouseDown(with event: NSEvent) {}

    func dismiss() {
        closing = true
        NSAnimationContext.runAnimationGroup { context in
            context.duration = 0.18
            context.timingFunction = CAMediaTimingFunction(name: .easeIn)
            animator().alphaValue = 0
            animator().setFrameOrigin(CGPoint(x: frame.minX, y: frame.minY + 12))
        } completionHandler: { [weak self] in
            MainActor.assumeIsolated { self?.removeFromSuperview() }
        }
    }
    private static let inset: CGFloat = 22

    init(_ content: NSView) {
        self.content = content
        super.init(frame: .zero)
        addSubview(content)
        wantsLayer = true
        layerContentsRedrawPolicy = .onSetNeedsDisplay
    }

    required init?(coder: NSCoder) { nil }

    func place(_ rect: CGRect) {
        frame = rect.insetBy(dx: -Self.inset, dy: -Self.inset)
        content.frame = bounds.insetBy(dx: Self.inset, dy: Self.inset)
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let box = bounds.insetBy(dx: Self.inset, dy: Self.inset)
        let outline = PaperStack.outline(box.insetBy(dx: -2, dy: -2))
        let scale = abs(ctx.ctm.a)
        let brown = NSColor(srgbRed: 0.24, green: 0.14, blue: 0.04, alpha: 1)
        for (angle, x, y) in [(0.018,4.0,6.0),(-0.011,-3,3),(0,0,0)] {
            ctx.saveGState()
            ctx.translateBy(x: box.midX+x, y: box.midY+y)
            ctx.rotate(by: angle)
            ctx.translateBy(x: -box.midX, y: -box.midY)
            ctx.saveGState()
            ctx.setShadow(offset: CGSize(width: 0.8*scale, height: 3*scale),
                          blur: (y == 6 ? 10 : 3.8)*scale, color: CGColor(srgbRed: 0.14, green: 0.09, blue: 0.03, alpha: 0.35))
            ctx.setFillColor(brown.cgColor)
            ctx.addPath(outline)
            ctx.fillPath()
            ctx.restoreGState()
            ctx.addPath(outline)
            ctx.clip()
            Stationery.fill(box.insetBy(dx: -2, dy: -2), in: ctx)
            ctx.setFillColor(CGColor(srgbRed: 0.99, green: 0.78, blue: 0.40, alpha: y == 0 ? 0.105 : 0.27))
            ctx.fill(bounds)
            ctx.restoreGState()
        }
        ctx.saveGState()
        ctx.addPath(outline)
        ctx.clip()
        let tint = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB),
                              colors: [0.03,0,0.02,0,0.055].map { brown.withAlphaComponent($0).cgColor } as CFArray,
                              locations: [0,0.17,0.78,0.96,1])!
        ctx.drawLinearGradient(tint, start: CGPoint(x: box.minX, y: box.maxY), end: CGPoint(x: box.maxX, y: box.minY), options: [])
        ctx.setFillColor(NSColor.paperAccent.withAlphaComponent(0.33).cgColor)
        ctx.fill(CGRect(x: box.minX+32, y: box.minY, width: 0.7, height: box.height))
        ctx.fill(CGRect(x: box.minX+35, y: box.minY, width: 0.45, height: box.height))
        ctx.restoreGState()
        drawClip(at: CGPoint(x: box.minX+58, y: box.minY), in: ctx)
    }

    private func drawClip(at point: CGPoint, in ctx: CGContext) {
        ctx.saveGState()
        ctx.translateBy(x: point.x, y: point.y)
        ctx.rotate(by: 0.11)
        let wire = CGMutablePath()
        wire.move(to: CGPoint(x: 0,y: 2))
        wire.addLine(to: CGPoint(x: 0, y: -2))
        wire.addCurve(to: CGPoint(x: 17, y: -2), control1: CGPoint(x: 0,y: -14), control2: CGPoint(x: 17,y: -14))
        wire.addLine(to: CGPoint(x: 17, y: 38))
        wire.addCurve(to: CGPoint(x: 4,y: 38), control1: CGPoint(x: 17,y: 47), control2: CGPoint(x: 4,y: 47))
        wire.addLine(to: CGPoint(x: 4,y: 3))
        wire.addCurve(to: CGPoint(x: 13,y: 3), control1: CGPoint(x: 4,y: -3), control2: CGPoint(x: 13,y: -3))
        wire.addLine(to: CGPoint(x: 13, y: 30))
        ctx.setLineCap(.round)
        ctx.setShadow(offset: CGSize(width: 1.5, height: 2.5), blur: 3, color: CGColor(gray: 0, alpha: 0.5))
        for (width, shade) in [(2.5,0.21),(1.8,0.56),(0.75,0.96)] {
            ctx.setLineWidth(width)
            ctx.setStrokeColor(CGColor(gray: shade, alpha: 1))
            ctx.addPath(wire)
            ctx.strokePath()
            ctx.setShadow(offset: .zero, blur: 0, color: nil)
            ctx.translateBy(x: -0.23, y: -0.25)
        }
        ctx.restoreGState()
    }
}

private final class WritingLines: NSTextView {
    static let leading: CGFloat = 30
    var onChange: ((String) -> Void)?
    var hint = ""

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        if let window { window.makeFirstResponder(self) }
    }

    override func resetCursorRects() {
        addCursorRect(visibleRect, cursor: .iBeam)
    }

    override func didChangeText() {
        super.didChangeText()
        needsDisplay = true
        onChange?(string)
    }

    override func drawBackground(in rect: NSRect) {
        let step = Self.leading
        NSColor(srgbRed: 0.26, green: 0.46, blue: 0.53, alpha: 0.33).setFill()
        for y in stride(from: floor(rect.minY/step)*step+step-2, through: rect.maxY, by: step) {
            CGRect(x: 0, y: y, width: bounds.width, height: 0.7).fill()
        }
        if string.isEmpty && !hasMarkedText() {
            var attributes = typingAttributes
            attributes[.foregroundColor] = NSColor.paperMuted.withAlphaComponent(0.57)
            (hint as NSString).draw(with: bounds.insetBy(dx: 0, dy: textContainerInset.height), options: .usesLineFragmentOrigin, attributes: attributes)
        }
    }
}

struct WritingPad: NSViewRepresentable {
    @Binding var text: String
    let hint: String

    static func ruledHeight(_ available: CGFloat) -> CGFloat {
        let line = WritingLines.leading
        return max(1, floor(available / line)) * line
    }

    func makeNSView(context: Context) -> NSScrollView {
        let scroll = NSScrollView()
        scroll.drawsBackground = false
        scroll.hasVerticalScroller = true
        scroll.autohidesScrollers = true
        scroll.scrollerStyle = .overlay
        let field = WritingLines(frame: scroll.contentView.bounds)
        field.drawsBackground = false
        field.isRichText = false
        field.isAutomaticQuoteSubstitutionEnabled = false
        field.isAutomaticDashSubstitutionEnabled = false
        field.isAutomaticTextReplacementEnabled = false
        field.isVerticallyResizable = true
        field.isHorizontallyResizable = false
        field.autoresizingMask = [.width, .height]
        field.textContainer?.widthTracksTextView = true
        field.textContainer?.lineFragmentPadding = 0
        let font = NSFont(name: "Kaiti SC", size: 19) ?? NSFont(name: "STKaiti", size: 19) ?? .systemFont(ofSize: 17)
        field.font = font
        field.textColor = NSColor(srgbRed: 0.10, green: 0.21, blue: 0.31, alpha: 1)
        field.insertionPointColor = .paperAccent
        let paragraph = NSMutableParagraphStyle()
        let height = ceil(NSLayoutManager().defaultLineHeight(for: font))
        paragraph.minimumLineHeight = height
        paragraph.maximumLineHeight = height
        paragraph.lineSpacing = max(0, WritingLines.leading - height)
        field.textContainerInset = NSSize(width: 0, height: max(0, WritingLines.leading - height - 2))
        field.defaultParagraphStyle = paragraph
        field.typingAttributes[.paragraphStyle] = paragraph
        field.hint = hint
        field.string = text
        field.setAccessibilityLabel(hint)
        field.onChange = { text = $0 }
        scroll.documentView = field
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        guard let field = scroll.documentView as? WritingLines else { return }
        field.onChange = { text = $0 }
        field.hint = hint
        if !field.hasMarkedText(), field.string != text { field.string = text }
    }
}

struct NotePreview: NSViewRepresentable {
    let source: String

    final class Page: NSView {
        override var isFlipped: Bool { true }
        private var blocks: BlockLayout?
        private var source = ""

        func measure(_ text: String, width: CGFloat) -> CGSize {
            if let blocks, text == source, blocks.size.width == width { return blocks.size }
            var theme = MarkdownTheme.sample(dark: false)
            theme.fonts.body = ["Kaiti SC", "STKaiti"] + theme.fonts.body
            theme.metrics.bodySize = 18
            theme.colors.ink = MDColor(0.10, 0.21, 0.31)
            theme.colors.surface = .clear
            let layout = BlockLayout(MarkdownDocument(text), width: width, theme: theme, layout: nil,
                                     resources: ArticleResources(math: nil))
            source = text
            blocks = layout
            needsDisplay = true
            return layout.size
        }

        override func draw(_ dirtyRect: NSRect) {
            guard let ctx = NSGraphicsContext.current?.cgContext else { return }
            blocks?.draw(in: ctx, scale: window?.backingScaleFactor ?? 1, clip: dirtyRect) { _ in nil }
        }
    }

    func makeNSView(context: Context) -> Page { Page() }
    func updateNSView(_ page: Page, context: Context) {}
    func sizeThatFits(_ proposal: ProposedViewSize, nsView: Page, context: Context) -> CGSize? {
        guard let width = proposal.width, width.isFinite, width > 0 else { return nil }
        return nsView.measure(source, width: width)
    }
}
