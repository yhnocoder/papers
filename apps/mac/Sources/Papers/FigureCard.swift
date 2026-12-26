import AppKit

struct FigureCard {
    let size: CGSize
    let picture: CGRect
    private let caption: NSAttributedString
    let captionRect: CGRect

    init(_ plate: Magazine.Plate, image: CGImage, available: CGSize) {
        let text = Self.text(plate)
        caption = text
        let aspect = CGFloat(image.width) / CGFloat(image.height)
        let maxHeight = floor(available.height * 0.86)
        let maxWidth = floor(available.width * 0.94) - 80
        func measure(_ string: NSAttributedString, width: CGFloat) -> CGFloat {
            let limit = CGSize(width: width, height: .greatestFiniteMagnitude)
            return ceil(string.boundingRect(with: limit, options: [.usesLineFragmentOrigin, .usesFontLeading]).height)
        }
        var width = floor(min(maxWidth, (maxHeight - 130) * aspect, CGFloat(image.width) * 2))
        var height = ceil(width / aspect)
        var cardWidth: CGFloat
        var captionHeight: CGFloat
        repeat {
            cardWidth = max(width + 80, min(560, maxWidth + 80))
            captionHeight = measure(text, width: cardWidth - 56)
            let remaining = maxHeight - 84 - captionHeight
            if height <= remaining { break }
            height = max(1, remaining)
            width = floor(height * aspect)
        } while height > 1
        size = CGSize(width: cardWidth, height: height + 84 + captionHeight)
        picture = CGRect(x: (cardWidth - width) / 2, y: size.height - 36 - height, width: width, height: height)
        var lineWidth = cardWidth - 56
        if captionHeight > 25 {
            let prefix = NSRange(text.string.startIndex..<text.string.dropLast(8).endIndex, in: text.string)
            let shorter = floor(lineWidth - min(160, lineWidth * 0.12))
            if measure(text.attributedSubstring(from: prefix), width: lineWidth) < captionHeight,
               measure(text, width: shorter) == captionHeight { lineWidth = shorter }
        }
        captionRect = CGRect(x: 28, y: 20, width: lineWidth, height: captionHeight)
    }

    private static func text(_ plate: Magazine.Plate) -> NSAttributedString {
        let style = NSMutableParagraphStyle()
        style.lineBreakStrategy = .pushOut
        style.minimumLineHeight = 24.75
        style.maximumLineHeight = 24.75
        let number = NSMutableAttributedString(string: plate.label + "  ", attributes: [
            .font: NSFont.systemFont(ofSize: 12, weight: .medium), .kern: 0.96,
            .foregroundColor: NSColor(srgbRed: 0.77, green: 0.21, blue: 0.11, alpha: 1), .paragraphStyle: style
        ])
        let prefix = plate.label + "："
        let body = plate.caption.hasPrefix(prefix) ? String(plate.caption.dropFirst(prefix.count)) : plate.caption
        number.append(NSAttributedString(string: body, attributes: [
            .font: NSFont(name: "Songti SC", size: 15) ?? NSFont.systemFont(ofSize: 15),
            .foregroundColor: NSColor(srgbRed: 0.435, green: 0.408, blue: 0.361, alpha: 1), .paragraphStyle: style
        ]))
        return number
    }

    func drawCaption(scale: CGFloat) -> CGImage? {
        let ctx = CGContext.canvas(captionRect.size, scale: scale)
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: true)
        caption.draw(with: CGRect(origin: .zero, size: captionRect.size), options: [.usesLineFragmentOrigin, .usesFontLeading])
        NSGraphicsContext.restoreGraphicsState()
        return ctx.makeImage()
    }
}

final class FigurePaper {
    let surface = CALayer()
    private let grain = CALayer()
    private let bed = CALayer()
    private let light = CAGradientLayer()
    private let caption = CALayer()
    private let tile: CGImage

    init(_ tile: CGImage) {
        self.tile = tile
        surface.masksToBounds = true
        surface.cornerRadius = 5
        surface.backgroundColor = CGColor(srgbRed: 0.957, green: 0.941, blue: 0.902, alpha: 1)
        surface.borderColor = CGColor(gray: 1, alpha: 0.5)
        surface.borderWidth = 0.5
        surface.addSublayer(grain)
        surface.addSublayer(bed)
        surface.addSublayer(light)
        surface.addSublayer(caption)
        bed.cornerRadius = 7
        bed.backgroundColor = CGColor(srgbRed: 0.47, green: 0.39, blue: 0.275, alpha: 0.09)
        light.colors = [CGColor(srgbRed: 1, green: 0.99, blue: 0.94, alpha: 0.16), CGColor.clear,
                        CGColor(srgbRed: 0.18, green: 0.13, blue: 0.07, alpha: 0.07)]
        light.locations = [0, 0.4, 1]
        light.startPoint = CGPoint(x: 0.3, y: 1)
        light.endPoint = CGPoint(x: 0.7, y: 0)
    }

    func fit(_ card: FigureCard, scale: CGFloat) {
        surface.frame = CGRect(origin: .zero, size: card.size)
        light.frame = surface.bounds
        grain.frame = surface.bounds
        let columns = Int(ceil(card.size.width / 418))
        let rows = Int(ceil(card.size.height / 418))
        var tiles = grain.sublayers ?? []
        while tiles.count < columns * rows {
            let layer = CALayer()
            layer.contents = tile
            grain.addSublayer(layer)
            tiles.append(layer)
        }
        for (i, tile) in tiles.enumerated() {
            tile.frame = CGRect(x: i % columns * 418, y: i / columns * 418, width: 418, height: 418)
        }
        bed.frame = CGRect(x: 24, y: card.picture.minY - 14, width: card.size.width - 48, height: card.picture.height + 28)
        if caption.frame != card.captionRect || caption.contentsScale != scale {
            caption.frame = card.captionRect
            caption.contentsScale = scale
            caption.contents = card.drawCaption(scale: scale)
        }
    }
}
