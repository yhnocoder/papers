import AppKit

final class FigureViewer: NSView {
    private let plate: Magazine.Plate
    private let originalURL: URL
    private let side: Int
    private let original: CGImage
    private let paper: FigurePaper
    private let shade = CALayer()
    private let card = CALayer()
    private let sheet = CALayer()
    private let viewport = CALayer()
    private let photo = CALayer()
    private var source = CGRect.zero
    private var available = CGSize.zero
    private var drag: (start: CGPoint, offset: CGPoint)?
    private var closing = false
    private(set) var zoom: CGFloat = 1
    var onDismiss: (() -> Void)?

    init(plate: Magazine.Plate, side: Int, original: CGImage, originalURL: URL, paper: CGImage) {
        self.plate = plate
        self.originalURL = originalURL
        self.side = side
        self.original = original
        self.paper = FigurePaper(paper)
        super.init(frame: .zero)
        let root = CALayer()
        layer = root
        wantsLayer = true
        root.addSublayer(shade)
        root.addSublayer(card)
        card.addSublayer(sheet)
        sheet.addSublayer(self.paper.surface)
        sheet.addSublayer(viewport)
        viewport.addSublayer(photo)
        shade.backgroundColor = CGColor(srgbRed: 0.102, green: 0.078, blue: 0.047, alpha: 0.58)
        card.shadowColor = CGColor(srgbRed: 0.047, green: 0.027, blue: 0.008, alpha: 1)
        card.shadowOpacity = 0.52
        card.shadowOffset = CGSize(width: 0, height: -30)
        card.shadowRadius = 34
        sheet.shadowColor = card.shadowColor
        sheet.shadowOpacity = 0.34
        sheet.shadowOffset = CGSize(width: 0, height: -5)
        sheet.shadowRadius = 7
        viewport.masksToBounds = true
        viewport.compositingFilter = "multiplyBlendMode"
        photo.contents = original
        photo.anchorPoint = .zero
        photo.minificationFilter = .trilinear
        setAccessibilityElement(true)
        setAccessibilityRole(.image)
        setAccessibilityLabel(plate.label + " " + plate.caption)
    }

    required init?(coder: NSCoder) { nil }

    func fit(_ frame: Frame) {
        let top: CGFloat
        switch frame.presentation {
        case .immersive(let inset), .window(let inset): top = inset
        default: top = 0
        }
        let size = CGSize(width: frame.size.width, height: frame.size.height - top)
        let box = frame.geometry.rect(plate.frame, side: side)
        source = CGRect(x: box.minX, y: frame.size.height - box.maxY, width: box.width, height: box.height)
        guard !closing, size.width > 100, size.height > 180,
              size != available || bounds.size != frame.size || sheet.contentsScale != frame.scale else { return }
        let first = available == .zero
        available = size
        let layout = FigureCard(plate, image: original, available: size)
        let focus = CGPoint(x: layout.picture.midX, y: layout.picture.midY)
        let oldSize = viewport.bounds.size
        let oldOffset = photo.position
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        self.frame = CGRect(origin: .zero, size: frame.size)
        shade.frame = bounds
        card.bounds = CGRect(origin: .zero, size: layout.size)
        card.anchorPoint = CGPoint(x: focus.x / layout.size.width, y: focus.y / layout.size.height)
        card.position = CGPoint(x: floor((size.width - layout.size.width) / 2) + focus.x,
                                y: floor((size.height - layout.size.height) / 2) + focus.y)
        sheet.frame = card.bounds
        sheet.contentsScale = frame.scale
        paper.fit(layout, scale: frame.scale)
        card.shadowPath = CGPath(roundedRect: card.bounds, cornerWidth: 5, cornerHeight: 5, transform: nil)
        sheet.shadowPath = card.shadowPath
        viewport.frame = layout.picture
        photo.bounds = viewport.bounds
        if !first {
            card.removeAllAnimations()
            photo.removeAllAnimations()
            drag = nil
            photo.position = CGPoint(x: oldOffset.x * layout.picture.width / oldSize.width,
                                     y: oldOffset.y * layout.picture.height / oldSize.height)
        }
        CATransaction.commit()
        if first { transition(opening: true) }
        window?.invalidateCursorRects(for: self)
    }

    private func transition(opening: Bool) {
        let duration = opening ? 0.26 : 0.20
        let curve = opening ? CAMediaTimingFunction(controlPoints: 0.2, 0.7, 0.2, 1) : CAMediaTimingFunction(name: .easeIn)
        let center = CGPoint(x: source.midX, y: source.midY)
        let scale = source.width / viewport.bounds.width
        let live = card.presentation() ?? card
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        if !opening {
            CATransaction.setCompletionBlock { [weak self] in
                MainActor.assumeIsolated { self?.onDismiss?() }
            }
        }
        if !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            animate(card, "position", from: opening ? center : live.position, to: opening ? card.position : center,
                    duration: duration, curve: curve)
            animate(card, "transform.scale", from: opening ? scale : live.transform.m11, to: opening ? 1 : scale,
                    duration: duration, curve: curve)
            animate(shade, "opacity", from: opening ? 0 : (shade.presentation() ?? shade).opacity, to: opening ? 1 : 0,
                    duration: opening ? 0.24 : 0.18, curve: curve)
            let fade = CAKeyframeAnimation(keyPath: "opacity")
            fade.values = opening ? [0, 1, 1] : [live.opacity, live.opacity, 0]
            fade.keyTimes = opening ? [0, 0.35, 1] : [0, 0.6, 1]
            fade.duration = duration
            fade.timingFunction = curve
            card.add(fade, forKey: "opacity")
        }
        if !opening {
            card.position = center
            card.setAffineTransform(CGAffineTransform(scaleX: scale, y: scale))
            shade.opacity = 0
            card.opacity = 0
        }
        CATransaction.commit()
    }

    private func animate(_ layer: CALayer, _ key: String, from: Any, to: Any, duration: Double,
                         curve: CAMediaTimingFunction) {
        let motion = CABasicAnimation(keyPath: key)
        motion.fromValue = from
        motion.toValue = to
        motion.duration = duration
        motion.timingFunction = curve
        layer.add(motion, forKey: key)
    }

    func dismiss() {
        guard !closing else { return }
        setZoom(1)
        closing = true
        transition(opening: false)
    }

    func copyOriginal(to pasteboard: NSPasteboard) {
        guard let data = try? Data(contentsOf: originalURL) else { NSSound.beep(); return }
        pasteboard.clearContents()
        pasteboard.setData(data, forType: .png)
    }

    func setZoom(_ value: CGFloat, at point: CGPoint? = nil) {
        guard !closing else { return }
        let next = min(6, max(1, value))
        guard zoom != next else { return }
        let focus = point ?? CGPoint(x: viewport.bounds.midX, y: viewport.bounds.midY)
        let ratio = next / zoom
        zoom = next
        drag = nil
        let target = clamped(CGPoint(x: focus.x - (focus.x - photo.position.x) * ratio,
                                     y: focus.y - (focus.y - photo.position.y) * ratio))
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        if !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            let live = photo.presentation() ?? photo
            let curve = CAMediaTimingFunction(name: .easeOut)
            animate(photo, "position", from: live.position, to: target, duration: 0.18, curve: curve)
            animate(photo, "transform.scale", from: live.transform.m11, to: next, duration: 0.18, curve: curve)
        }
        photo.position = target
        photo.setAffineTransform(CGAffineTransform(scaleX: next, y: next))
        CATransaction.commit()
        window?.invalidateCursorRects(for: self)
    }

    private func clamped(_ point: CGPoint) -> CGPoint {
        CGPoint(x: min(0, max(viewport.bounds.width * (1 - zoom), point.x)),
                y: min(0, max(viewport.bounds.height * (1 - zoom), point.y)))
    }

    private var pictureRect: CGRect { viewport.convert(viewport.bounds, to: layer) }

    override func resetCursorRects() {
        addCursorRect(bounds, cursor: .zoomOut)
        addCursorRect(pictureRect, cursor: zoom == 1 ? .zoomIn : .openHand)
    }

    override func mouseDown(with event: NSEvent) {
        guard !closing else { return }
        let p = convert(event.locationInWindow, from: nil)
        let rect = pictureRect
        guard rect.contains(p) else { dismiss(); return }
        if event.clickCount == 2 {
            setZoom(zoom == 1 ? 2 : 1, at: CGPoint(x: p.x - rect.minX, y: p.y - rect.minY))
        } else if zoom > 1 {
            drag = (p, photo.position)
        }
    }

    override func mouseDragged(with event: NSEvent) {
        guard let drag, !closing else { return }
        let p = convert(event.locationInWindow, from: nil)
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        photo.removeAllAnimations()
        photo.position = clamped(CGPoint(x: drag.offset.x + p.x - drag.start.x, y: drag.offset.y + p.y - drag.start.y))
        CATransaction.commit()
        NSCursor.closedHand.set()
    }

    override func mouseUp(with event: NSEvent) {
        guard drag != nil else { return }
        drag = nil
        window?.invalidateCursorRects(for: self)
    }
}
