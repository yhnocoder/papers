import AppKit

final class ProofSlip: NSView {
    private static let page = CGRect(x: 0, y: 0, width: 164, height: 210)
    override var isFlipped: Bool { true }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    init(_ article: Magazine.Article, number: Int, picture: CGImage?) {
        let page = Self.page
        super.init(frame: page)
        wantsLayer = true
        layer?.zPosition = 2
        clipsToBounds = false
        setAccessibilityElement(false)
        guard let host = layer else { return }
        let leaf = CALayer()
        leaf.anchorPoint = CGPoint(x: 0.76, y: 1.11)
        leaf.frame = page
        leaf.shadowColor = NSColor.black.cgColor
        leaf.shadowOpacity = 0.32
        leaf.shadowOffset = CGSize(width: 0, height: 6)
        leaf.shadowRadius = 11
        leaf.shadowPath = CGPath(roundedRect: page, cornerWidth: 3, cornerHeight: 3, transform: nil)
        leaf.contents = Self.art(page) { Stationery.fill(page, in: $0) }
        leaf.cornerRadius = 3
        leaf.borderWidth = 0.5
        leaf.borderColor = NSColor.paperMuted.withAlphaComponent(0.5).cgColor
        host.addSublayer(leaf)
        let print = CALayer()
        print.frame = page
        print.contents = Self.art(page) { ctx in
            let title = OverviewLayout.Text("Featured", font: Stationery.serif("Medium", size: 17, fallback: "Baskerville"),
                                            color: .paperAccent, x: 13, y: 8, kern: -0.6)
            title.draw()
            OverviewLayout.Text(String(format: "%02d", number), font: .monospacedDigitSystemFont(ofSize: 9, weight: .medium),
                                color: .paperMuted, x: 123, y: 13, width: 27, alignment: .right).draw()
            ctx.setFillColor(NSColor.paperAccent.cgColor)
            ctx.fill(CGRect(x: 13, y: 31, width: 138, height: 0.9))
            let short = article.title.count > 35 && !article.summary.isEmpty ? article.summary : article.title
            let label = OverviewLayout.Text(short, font: NSFont(name: "Songti SC Bold", size: 11.5) ?? .boldSystemFont(ofSize: 11.5),
                                            color: .paperInk, x: 13, y: 38, width: 138, lineHeight: 14.5)
            var rect = label.rect
            rect.size.height = min(44, rect.height)
            label.string.draw(with: rect, options: [.usesLineFragmentOrigin, .truncatesLastVisibleLine])
            let y = max(74, rect.maxY + 7)
            let art = CGRect(x: 13, y: y, width: 138, height: 159 - y)
            ctx.setFillColor(NSColor.plateTone.cgColor)
            ctx.fill(art)
            if let picture {
                ctx.drawPlate(picture, in: art.insetBy(dx: 4, dy: 4))
            } else {
                let excerpt = OverviewLayout.Text(article.note?.english ?? article.summary,
                                                 font: Stationery.serif("Regular", size: 10),
                                                 color: .paperMuted, x: 21, y: y + 8, width: 122, lineHeight: 14)
                excerpt.string.draw(with: art.insetBy(dx: 8, dy: 7),
                                    options: [.usesLineFragmentOrigin, .truncatesLastVisibleLine])
            }
            ctx.setFillColor(NSColor.paperMuted.withAlphaComponent(0.72).cgColor)
            for i in 0..<6 {
                ctx.fill(CGRect(x: 13, y: 168 + 4.5 * CGFloat(i), width: i == 5 ? 49 : 66, height: 1))
                if i < 5 { ctx.fill(CGRect(x: 85, y: 168 + 4.5 * CGFloat(i), width: 66, height: 1)) }
            }
        }
        let mask = CALayer()
        mask.backgroundColor = NSColor.white.cgColor
        mask.anchorPoint = .zero
        mask.frame = page
        print.mask = mask
        leaf.addSublayer(print)
        let seal = CALayer()
        let circle = CGRect(x: 0, y: 0, width: 34, height: 34)
        seal.frame = circle.offsetBy(dx: 119, dy: 165)
        seal.contents = Self.art(circle) { ctx in
            ctx.addEllipse(in: circle)
            ctx.clip()
            Stationery.fill(circle, in: ctx)
            ctx.setStrokeColor(NSColor.paperAccent.cgColor)
            ctx.strokeEllipse(in: circle.insetBy(dx: 1, dy: 1))
            ctx.setLineWidth(0.65)
            ctx.strokeEllipse(in: circle.insetBy(dx: 3.5, dy: 3.5))
            ctx.setFillColor(NSColor.paperAccent.cgColor)
            ctx.addPath(starPath(at: CGPoint(x: 17, y: 17), radius: 9.5))
            ctx.fillPath()
        }
        seal.setAffineTransform(CGAffineTransform(rotationAngle: -0.23))
        leaf.addSublayer(seal)
        func animate(_ target: CALayer, _ key: String, _ values: [Double], _ times: [Double]) {
            let animation = CAKeyframeAnimation(keyPath: key)
            animation.values = values
            animation.keyTimes = times.map { NSNumber(value: $0 / 2.31) }
            animation.duration = 2.31
            animation.isRemovedOnCompletion = false
            animation.fillMode = .both
            target.add(animation, forKey: key)
        }
        CATransaction.begin()
        CATransaction.setCompletionBlock { [weak self] in
            Task { @MainActor in self?.removeFromSuperview() }
        }
        animate(mask, "bounds.size.height", [0, 0, 33, 83, 159, 165, 172, 177, 181, 186, 190, 210, 210],
                [0, 0.22, 0.42, 0.68, 1.04, 1.05, 1.09, 1.13, 1.17, 1.21, 1.25, 1.30, 2.31])
        animate(seal, "opacity", [0, 0, 1, 1], [0, 1.27, 1.38, 2.31])
        animate(seal, "transform.scale", [1.65, 1.65, 0.91, 1.04, 1, 1], [0, 1.27, 1.39, 1.50, 1.63, 2.31])
        animate(leaf, "opacity", [0, 1, 1, 0, 0], [0, 0.24, 1.94, 2.22, 2.31])
        animate(leaf, "transform.scale", [0.1, 0.96, 1, 1, 0.984, 1, 1, 0.13, 0.13],
                [0, 0.22, 0.33, 1.25, 1.34, 1.46, 1.92, 2.22, 2.31])
        animate(leaf, "transform.rotation.z", [0.17, 0.047, 0.042, 0.03, 0.039, 0.039, -0.07],
                [0, 0.27, 1.24, 1.34, 1.46, 1.92, 2.31])
        CATransaction.commit()
    }

    required init?(coder: NSCoder) { nil }

    private static func art(_ rect: CGRect, _ draw: (CGContext) -> Void) -> CGImage {
        let ctx = CGContext.canvas(rect.size, scale: 2)
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: true)
        draw(ctx)
        NSGraphicsContext.restoreGraphicsState()
        return ctx.makeImage()!
    }
}
