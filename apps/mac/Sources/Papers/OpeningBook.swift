import AppKit

final class OpeningBook: NSView {
    private var backdrop: CGImage?
    private var paper: CALayer?
    private var preview: Task<Void, Never>?
    var visible: Bool { paper != nil }

    override var isFlipped: Bool { true }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    override func draw(_ dirtyRect: NSRect) {
        if let backdrop { NSGraphicsContext.current?.cgContext.paint(backdrop, at: bounds) }
    }

    func prepare(_ studio: Studio, date: String, cover: Bool) {
        guard let window = window as? ReaderWindow, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return }
        let frame = Frame(size: bounds.size, scale: window.backingScaleFactor, page: 1, presentation: window.presentation)
        preview = Task { [weak self] in
            do {
                try await studio.preview(frame, date: date, cover: cover) { [weak self] spread in
                    guard let self, let window = self.window as? ReaderWindow, window.contentView === self, !Task.isCancelled else { return }
                    let first = !visible
                    show(spread.image, backdrop: spread.backdrop, scale: frame.scale)
                    if first { window.showBook() }
                }
            } catch is CancellationError {
            } catch { NSLog("Opening book: %@", String(describing: error)) }
        }
    }

    func finishPreview() {
        preview?.cancel()
        preview = nil
    }

    func show(_ image: CGImage, backdrop: CGImage, scale: CGFloat) {
        wantsLayer = true
        self.backdrop = backdrop
        needsDisplay = true
        let sheet = CALayer()
        sheet.frame = bounds
        sheet.contents = image
        sheet.contentsScale = scale
        sheet.autoresizingMask = [.layerWidthSizable, .layerHeightSizable]
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        layer?.insertSublayer(sheet, at: 0)
        CATransaction.commit()
        if let paper { develop(paper) { paper.removeFromSuperlayer() } }
        paper = sheet
    }

    func reveal(_ completion: @escaping @MainActor () -> Void) {
        guard let layer else { completion(); return }
        develop(layer, completion)
    }

    private func develop(_ paper: CALayer, _ completion: @escaping @MainActor () -> Void) {
        guard let ink = Overview.ink, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else {
            completion()
            return
        }
        let mask = CALayer()
        mask.frame = paper.bounds
        mask.setAffineTransform(CGAffineTransform(scaleX: -1, y: -1))
        let frames = CAKeyframeAnimation(keyPath: "contents")
        frames.values = Array(ink.reversed())
        frames.calculationMode = .discrete
        frames.duration = 0.6
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        CATransaction.setCompletionBlock { MainActor.assumeIsolated { completion() } }
        paper.mask = mask
        mask.add(frames, forKey: "develop")
        CATransaction.commit()
    }
}
