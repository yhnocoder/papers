import AppKit

class Canvas: NSView {
  override var isFlipped: Bool { true }
  override init(frame: NSRect) {
    super.init(frame: frame)
    wantsLayer = true
    layerContentsRedrawPolicy = .onSetNeedsDisplay
  }

  @available(*, unavailable)
  required init?(coder: NSCoder) { fatalError() }
}

final class Desk: Canvas {
  let grain: CGImage
  override var isOpaque: Bool { true }

  private let renderer: MetalPage?
  private let light: Film?
  private var timer: Timer?
  private var time: TimeInterval = 0

  init(grain: CGImage, metal: MetalPage?) {
    self.grain = grain
    renderer = metal
    light = metal.map { Film(device: $0.device) }
    super.init(frame: .zero)
    if let light {
      light.isHidden = false
      addSubview(light)
    }
  }

  override func layout() {
    super.layout()
    if !bounds.isEmpty {
      light?.fit(bounds, scale: 0.45)
      illuminate()
    }
  }

  func moving(_ active: Bool) {
    timer?.invalidate()
    timer = nil
    guard active, renderer != nil, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return }
    let tick = Timer.scheduledTimer(
      timeInterval: 1 / 12, target: self, selector: #selector(illuminate), userInfo: nil, repeats: true)
    tick.tolerance = 0.018
    timer = tick
  }

  @objc private func illuminate() {
    guard !bounds.isEmpty, let renderer, let drawable = light?.surface.nextDrawable() else { return }
    _ = renderer.light(target: drawable.texture, size: bounds.size, time: time, drawable: drawable)
    time += 1 / 12
  }

  override func draw(_ dirtyRect: NSRect) {
    let ctx = NSGraphicsContext.current!.cgContext
    let extent = max(bounds.width, bounds.height)
    let palette = [NSColor(hex: 0x796244), NSColor(hex: 0x52432e), NSColor(hex: 0x31281d), NSColor(hex: 0x231e18)]
    let gradient = CGGradient(
      colorsSpace: CGColorSpace(name: CGColorSpace.sRGB),
      colors: palette.map(\.cgColor) as CFArray, locations: [0, 0.43, 0.82, 1])!
    let focus = CGPoint(x: bounds.width * 0.76, y: bounds.height * 0.16)
    ctx.drawRadialGradient(
      gradient, startCenter: focus, startRadius: 0, endCenter: focus,
      endRadius: extent, options: [.drawsAfterEndLocation])
    ctx.saveGState()
    ctx.setBlendMode(.overlay)
    ctx.setAlpha(0.85)
    ctx.draw(grain, in: CGRect(x: 0, y: 0, width: 450, height: 450), byTiling: true)
    ctx.restoreGState()
    ctx.gradient(
      [NSColor(hex: 0x100d08, alpha: 0.48), .clear, .clear, NSColor(hex: 0x120f0b, alpha: 0.40)],
      [0, 0.17, 0.76, 1], from: .zero, to: CGPoint(x: 0, y: bounds.height))
  }
}

struct Spread {
  let scale: CGFloat
  let single: Bool
  let right: CGRect
  let first: Int

  init(bounds: CGRect, page: Int, preferSingle: Bool) {
    let usable = CGSize(width: max(1, bounds.width - 72), height: max(1, bounds.height - 104))
    single = preferSingle || usable.width / usable.height < 1.23
    first = single ? page : page - page % 2
    let count: CGFloat = single ? 1 : 2
    let fit = min(usable.width / (Sheet.width * count), usable.height / Sheet.height)
    scale = fit >= 1 && fit < 1.04 ? 1 : fit
    let w = scale * Sheet.width
    let h = scale * Sheet.height
    right = CGRect(
      x: (bounds.midX - (single ? w / 2 : 0)).rounded(), y: (bounds.midY - h / 2).rounded(), width: w, height: h)
  }

  var step: Int { single ? 1 : 2 }
  var visible: Range<Int> { first..<(first + step) }

  func frame(_ page: Int) -> CGRect {
    if single || !page.isMultiple(of: 2) { return right }
    return right.offsetBy(dx: -right.width, dy: 0)
  }

  func local(_ point: CGPoint, page: Int) -> CGPoint {
    let f = frame(page)
    return CGPoint(x: (point.x - f.minX) / scale, y: (point.y - f.minY) / scale)
  }

  func canvas(_ rect: CGRect, page: Int) -> CGRect {
    let f = frame(page)
    return CGRect(
      x: f.minX + rect.minX * scale, y: f.minY + rect.minY * scale,
      width: rect.width * scale, height: rect.height * scale)
  }

  func stack(_ ctx: CGContext, total: Int) {
    let outer = single ? right : right.union(frame(first))
    let ratio = CGFloat(first + 1) / CGFloat(total)
    let a = single ? 1 : (4 + ratio * 8) * scale
    let b = (4 + (1 - ratio) * 8) * scale
    ctx.saveGState()
    ctx.setShadow(
      offset: CGSize(width: -2, height: 16), blur: 33, color: NSColor.black.withAlphaComponent(0.54).cgColor)
    let base = CGRect(
      x: outer.minX - a, y: outer.minY + 1, width: outer.width + a + b, height: outer.height + 7 * scale)
    ctx.setFillColor(NSColor(hex: 0x1b1712).cgColor)
    ctx.addPath(CGPath(roundedRect: base, cornerWidth: 9, cornerHeight: 9, transform: nil))
    ctx.fillPath()
    ctx.restoreGState()
    for i in (1...8).reversed() {
      let k = CGFloat(i) / 8
      ctx.saveGState()
      ctx.setShadow(
        offset: CGSize(width: 0, height: 0.8), blur: 1.7,
        color: NSColor(hex: 0x312416, alpha: 0.66).cgColor)
      ctx.setFillColor(NSColor(hex: [0xdfd7c5, 0xd6cdbc, 0xf1ead9][i % 3]).cgColor)
      let edge = CGRect(
        x: outer.minX - a * k, y: outer.minY + k * 0.9,
        width: outer.width + (a + b) * k, height: outer.height + 5 * k * scale)
      ctx.addPath(CGPath(roundedRect: edge, cornerWidth: 8, cornerHeight: 8, transform: nil))
      ctx.fillPath()
      ctx.restoreGState()
    }
  }
}

final class Film: NSView {
  override func makeBackingLayer() -> CALayer { CAMetalLayer() }
  override func hitTest(_ point: NSPoint) -> NSView? { nil }
  var surface: CAMetalLayer { layer as! CAMetalLayer }

  init(device: MTLDevice) {
    super.init(frame: .zero)
    wantsLayer = true
    surface.device = device
    surface.isOpaque = false
    surface.pixelFormat = .bgra8Unorm
    surface.framebufferOnly = true
    surface.colorspace = CGColorSpace(name: CGColorSpace.sRGB)
    isHidden = true
  }

  @available(*, unavailable)
  required init?(coder: NSCoder) { fatalError() }

  func fit(_ frame: CGRect, scale: CGFloat) {
    self.frame = frame
    surface.contentsScale = scale
    surface.drawableSize = CGSize(width: (frame.width * scale).rounded(), height: (frame.height * scale).rounded())
  }
}

final class Marker: Canvas {
  var rects: [CGRect] = [] { didSet { needsDisplay = true } }
  override func hitTest(_ point: NSPoint) -> NSView? { nil }

  override func draw(_ dirtyRect: NSRect) {
    Ink.selection.setFill()
    for rect in rects { rect.fill() }
  }
}
