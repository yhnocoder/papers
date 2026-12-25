import AppKit
import MarkdownUI

extension NSColor {
  convenience init(hex: Int, alpha: CGFloat = 1) {
    self.init(
      srgbRed: CGFloat((hex >> 16) & 255) / 255, green: CGFloat((hex >> 8) & 255) / 255,
      blue: CGFloat(hex & 255) / 255, alpha: alpha)
  }
}

enum Ink {
  static let black = NSColor(hex: 0x231f19)
  static let muted = NSColor(hex: 0x6d6356)
  static let light = NSColor(hex: 0x968b79)
  static let red = NSColor(hex: 0xb03920)
  static let rule = NSColor(hex: 0xc9c1b0)
  static let cream = NSColor(hex: 0xf8f4e9)
  static let selection = NSColor(hex: 0xe5a33b, alpha: 0.25)
}

func roman(_ size: CGFloat, italic: Bool = false) -> NSFont {
  NSFont(name: italic ? "Baskerville-Italic" : "Baskerville", size: size) ?? .systemFont(ofSize: size)
}

func song(_ size: CGFloat, bold: Bool = false) -> NSFont {
  NSFont(name: bold ? "STSongti-SC-Black" : "STSongti-SC-Regular", size: size)
    ?? .systemFont(ofSize: size, weight: bold ? .bold : .regular)
}

func sans(_ size: CGFloat, _ weight: NSFont.Weight = .regular) -> NSFont {
  NSFont.systemFont(ofSize: size, weight: weight)
}

func mono(_ size: CGFloat, _ weight: NSFont.Weight = .regular) -> NSFont {
  NSFont.monospacedSystemFont(ofSize: size, weight: weight)
}

extension MarkdownTheme {
  static func journal(size: CGFloat) -> MarkdownTheme {
    var t = MarkdownTheme.sample(dark: false)
    t.fonts.body = ["Georgia", "Songti SC", "PingFang SC"]
    t.fonts.headings = Array(repeating: ["Songti SC", "Baskerville"], count: 6)
    t.colors.ink = MDColor(hex: "#302b23")
    t.colors.ink2 = MDColor(hex: "#675e51")
    t.colors.link = MDColor(hex: "#a53018")
    t.colors.accent = t.colors.link
    t.colors.heading = MDColor(hex: "#211e18")
    t.marks.highlight = MDColor(hex: "#efaf67", alpha: 0.52)
    t.metrics.bodySize = size
    t.metrics.lineHeight = 1.72
    t.metrics.headingSizes[1] = 1.25
    t.metrics.headingLineHeights[1] = 1.42
    t.metrics.headingWeight = 800
    t.metrics.strongWeight = 750
    t.metrics.strongStroke = 0.018
    t.metrics.headingMargins[1] = [13, 6]
    t.metrics.tracking = 0.12
    t.metrics.paragraphGap = 0.88
    t.metrics.imageRadius = 2
    t.metrics.imageMargin = 5
    t.metrics.captionSize = 0.76
    t.metrics.captionLineHeight = 1.58
    t.metrics.captionMargin = [9, 4]
    return t
  }

  static var answer: MarkdownTheme {
    var t = MarkdownTheme.sample(dark: false)
    t.metrics.bodySize = 14
    t.metrics.lineHeight = 1.68
    t.metrics.paragraphGap = 0.8
    t.metrics.headingSizes = [1.22, 1.15, 1.08, 1, 1, 1]
    t.metrics.codePadding = [10, 12]
    t.metrics.codeRadius = 6
    t.colors.link = MDColor(hex: "#a3331f")
    return t
  }
}

struct Typeset: @unchecked Sendable {
  let value: NSAttributedString
  let size: CGSize

  init(
    _ text: String, font: NSFont, color: NSColor = Ink.black, width: CGFloat = 3000,
    spacing: CGFloat = 0, tracking: CGFloat = 0, balance: Bool = false
  ) {
    let style = NSMutableParagraphStyle()
    style.lineSpacing = spacing
    style.lineBreakMode = .byWordWrapping
    let a = NSAttributedString(
      string: text,
      attributes: [
        .font: font, .foregroundColor: color, .paragraphStyle: style, .kern: tracking,
      ])
    func measure(_ w: CGFloat) -> CGSize {
      let s = a.boundingRect(
        with: CGSize(width: w, height: 10000),
        options: [.usesLineFragmentOrigin, .usesFontLeading])
      return CGSize(width: ceil(s.width), height: ceil(s.height))
    }
    var s = measure(width)
    if balance && s.height > font.pointSize * 1.8 {
      var lo = width * 0.5
      var hi = width
      for _ in 0..<9 {
        let mid = (lo + hi) / 2
        if measure(mid).height <= s.height { hi = mid } else { lo = mid }
      }
      s.width = min(width, ceil(hi) + 1)
    } else if width < 3000 {
      s.width = width
    }
    value = a
    size = s
  }

  func draw(_ x: CGFloat, _ y: CGFloat, align: CGFloat = 0) {
    value.draw(
      with: CGRect(x: x - size.width * align, y: y, width: size.width + 0.2, height: size.height + 3),
      options: [.usesLineFragmentOrigin, .usesFontLeading])
  }
}

func label(
  _ text: String, _ x: CGFloat, _ y: CGFloat, _ font: NSFont, _ color: NSColor = Ink.black,
  tracking: CGFloat = 0, align: CGFloat = 0
) {
  Typeset(text, font: font, color: color, tracking: tracking).draw(x, y, align: align)
}

func line(_ x: CGFloat, _ y: CGFloat, _ width: CGFloat, _ color: NSColor = Ink.rule, _ height: CGFloat = 0.75) {
  color.setFill()
  NSRect(x: x, y: y, width: width, height: height).fill()
}

extension CGContext {
  func image(_ image: CGImage, in frame: CGRect) {
    saveGState()
    translateBy(x: frame.minX, y: frame.maxY)
    scaleBy(x: 1, y: -1)
    draw(image, in: CGRect(origin: .zero, size: frame.size))
    restoreGState()
  }

  func gradient(_ colors: [NSColor], _ points: [CGFloat], from: CGPoint, to: CGPoint) {
    let gradient = CGGradient(
      colorsSpace: CGColorSpace(name: CGColorSpace.sRGB),
      colors: colors.map(\.cgColor) as CFArray, locations: points)!
    drawLinearGradient(gradient, start: from, end: to, options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
  }
}

func bitmap(_ size: CGSize, scale: CGFloat, draw: (CGContext) -> Void) -> CGImage {
  let width = Int((size.width * scale).rounded(.up))
  let height = Int((size.height * scale).rounded(.up))
  let ctx = CGContext(
    data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4,
    space: CGColorSpace(name: CGColorSpace.sRGB)!,
    bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
  ctx.translateBy(x: 0, y: CGFloat(height))
  ctx.scaleBy(x: scale, y: -scale)
  NSGraphicsContext.saveGraphicsState()
  NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: true)
  draw(ctx)
  NSGraphicsContext.restoreGraphicsState()
  return ctx.makeImage()!
}
