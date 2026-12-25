import AppKit

func symbol(_ name: String, size: CGFloat, weight: NSFont.Weight = .medium, tint: NSColor, at center: CGPoint) {
  let style = NSImage.SymbolConfiguration(pointSize: size, weight: weight)
    .applying(.init(paletteColors: [tint]))
  guard let icon = NSImage(systemSymbolName: name, accessibilityDescription: nil)?.withSymbolConfiguration(style) else {
    return
  }
  icon.draw(
    in: CGRect(
      x: center.x - icon.size.width / 2, y: center.y - icon.size.height / 2,
      width: icon.size.width, height: icon.size.height),
    from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
}

final class Action: NSButton {
  var execute: () -> Void
  var foreground = Ink.cream { didSet { needsDisplay = true } }
  var background = NSColor.clear { didSet { needsDisplay = true } }
  var corner: CGFloat = 8
  var iconSize: CGFloat = 14
  var icon: String { didSet { needsDisplay = true } }
  private var hovered = false
  private var tracking: NSTrackingArea?
  override var isFlipped: Bool { true }

  init(_ icon: String, _ text: String = "", tip: String, dark: Bool = false, run: @escaping () -> Void = {}) {
    self.icon = icon
    self.execute = run
    super.init(frame: .zero)
    title = text
    isBordered = false
    setButtonType(.momentaryChange)
    font = sans(13, .medium)
    foreground = dark ? Ink.muted : Ink.cream
    toolTip = tip
    setAccessibilityLabel(tip)
    target = self
    action = #selector(invoke)
    focusRingType = .none
  }

  @available(*, unavailable)
  required init?(coder: NSCoder) { fatalError() }
  @objc func invoke() { execute() }
  override func updateTrackingAreas() {
    super.updateTrackingAreas()
    if let tracking { removeTrackingArea(tracking) }
    let area = NSTrackingArea(
      rect: bounds, options: [.mouseEnteredAndExited, .activeInActiveApp, .inVisibleRect],
      owner: self, userInfo: nil)
    tracking = area
    addTrackingArea(area)
  }

  override func mouseEntered(with event: NSEvent) {
    hovered = true
    needsDisplay = true
  }
  override func mouseExited(with event: NSEvent) {
    hovered = false
    needsDisplay = true
  }
  override func resetCursorRects() {
    if isEnabled { addCursorRect(bounds, cursor: .pointingHand) }
  }

  override func draw(_ dirtyRect: NSRect) {
    let shape = NSBezierPath(roundedRect: bounds, xRadius: corner, yRadius: corner)
    background.setFill()
    shape.fill()
    if isEnabled && (hovered || isHighlighted) {
      foreground.withAlphaComponent(isHighlighted ? 0.21 : 0.12).setFill()
      shape.fill()
    }
    let color = isEnabled ? foreground : foreground.withAlphaComponent(0.30)
    let caption = Typeset(title, font: font ?? sans(13), color: color)
    let gap: CGFloat = title.isEmpty || icon.isEmpty ? 0 : 7
    let space = icon.isEmpty ? 0 : iconSize + 3 + gap
    let left = (bounds.width - space - caption.size.width) / 2
    if !icon.isEmpty {
      symbol(icon, size: iconSize, tint: color, at: CGPoint(x: left + (iconSize + 3) / 2, y: bounds.midY))
    }
    if !title.isEmpty { caption.draw(left + space, (bounds.height - caption.size.height) / 2) }
  }
}

final class SelectionBar: Canvas {
  let ask = Action("bubble.left", "问 Codex", tip: "向 Codex 提问 (⌘J)")
  let copyText = Action("doc.on.doc", tip: "复制 (⌘C)")

  init() {
    super.init(frame: CGRect(x: 0, y: 0, width: 146, height: 39))
    layer?.backgroundColor = NSColor(hex: 0x2c2924).cgColor
    layer?.cornerRadius = 11
    layer?.shadowOpacity = 0.24
    layer?.shadowRadius = 10
    layer?.shadowOffset = CGSize(width: 0, height: -3)
    ask.frame = CGRect(x: 3, y: 3, width: 103, height: 33)
    copyText.frame = CGRect(x: 108, y: 3, width: 35, height: 33)
    addSubview(ask)
    addSubview(copyText)
    isHidden = true
  }

  override func draw(_ dirtyRect: NSRect) {
    line(106, 11, 0.65, NSColor.white.withAlphaComponent(0.22), 17)
  }
}

final class Definition: Canvas {
  let term: Term
  let body: Typeset

  init(_ term: Term) {
    self.term = term
    body = Typeset(term.def, font: sans(14), color: Ink.black, width: 294, spacing: 5)
    super.init(frame: CGRect(x: 0, y: 0, width: 338, height: 116 + body.size.height))
  }

  override func draw(_ dirtyRect: NSRect) {
    NSColor(hex: 0xfffcf5).setFill()
    bounds.fill()
    label(term.term, 22, 17, song(20, bold: true), Ink.black)
    label(term.en, 22, 47, roman(16, italic: true), Ink.red)
    line(22, 77, 294)
    body.draw(22, 92)
  }
}

final class Loupe: Canvas {
  var picture: CGImage?
  var caption = ""
  let close = Action("xmark", tip: "关闭图片 (Esc)")
  let zoom = Action("plus.magnifyingglass", tip: "放大或还原图片")
  var factor: CGFloat = 1
  private var displacement = CGPoint.zero
  private var start = CGPoint.zero
  private var dragged = false
  private var frameOfImage = CGRect.zero
  var dismiss: () -> Void = {}
  override var acceptsFirstResponder: Bool { true }

  init() {
    super.init(frame: .zero)
    addSubview(close)
    addSubview(zoom)
    close.execute = { [weak self] in self?.dismiss() }
    zoom.execute = { [weak self] in self?.toggle() }
    isHidden = true
  }

  func show(_ image: CGImage, caption: String) {
    self.picture = image
    self.caption = caption
    displacement = .zero
    factor = 1
    isHidden = false
    zoom.icon = "plus.magnifyingglass"
    window?.makeFirstResponder(self)
    needsDisplay = true
  }

  private func toggle() {
    factor = factor > 1 ? 1 : 2
    displacement = .zero
    moved()
  }

  private func moved() {
    displacement.x = max(-bounds.width * (factor - 1) / 2, min(displacement.x, bounds.width * (factor - 1) / 2))
    displacement.y = max(-bounds.height * (factor - 1) / 2, min(displacement.y, bounds.height * (factor - 1) / 2))
    zoom.icon = factor > 1 ? "minus.magnifyingglass" : "plus.magnifyingglass"
    window?.invalidateCursorRects(for: self)
    needsDisplay = true
  }

  override func layout() {
    super.layout()
    close.frame = CGRect(x: bounds.width - 51, y: 9, width: 36, height: 34)
    zoom.frame = close.frame.offsetBy(dx: -42, dy: 0)
  }

  override func draw(_ dirtyRect: NSRect) {
    NSColor(hex: 0x161411, alpha: 0.94).setFill()
    bounds.fill()
    guard let picture else { return }
    let ctx = NSGraphicsContext.current!.cgContext
    let photo = CGSize(width: picture.width, height: picture.height)
    let width = min(bounds.width - 140, 900)
    let text = Typeset(caption, font: sans(14), color: Ink.cream, width: width, spacing: 6)
    let available = bounds.height - text.size.height - 156
    let scale = min((bounds.width - 90) / photo.width, available / photo.height)
    let w = photo.width * scale * factor
    let h = photo.height * scale * factor
    let y = bounds.midY - (text.size.height + 32) / 2
    frameOfImage = CGRect(x: bounds.midX - w / 2 + displacement.x, y: y - h / 2 + displacement.y, width: w, height: h)
    ctx.saveGState()
    ctx.clip(to: CGRect(x: 0, y: 54, width: bounds.width, height: available + 26))
    NSColor.white.setFill()
    frameOfImage.insetBy(dx: -10, dy: -10).fill()
    ctx.interpolationQuality = .high
    ctx.image(picture, in: frameOfImage)
    ctx.restoreGState()
    text.draw(
      (bounds.width - width) / 2, min(y + photo.height * scale * factor / 2 + 32, bounds.height - text.size.height - 43)
    )
  }

  override func resetCursorRects() {
    addCursorRect(bounds, cursor: factor > 1 ? .openHand : .zoomIn)
  }

  override func mouseDown(with event: NSEvent) {
    start = convert(event.locationInWindow, from: nil)
    dragged = false
  }

  override func mouseDragged(with event: NSEvent) {
    guard factor > 1 else { return }
    dragged = true
    displacement.x += event.deltaX
    displacement.y += event.deltaY
    moved()
  }

  override func mouseUp(with event: NSEvent) {
    guard !dragged else { return }
    if frameOfImage.contains(start) { toggle() } else { dismiss() }
  }

  override func magnify(with event: NSEvent) {
    factor = max(1, min(4, factor * (1 + event.magnification)))
    moved()
  }

  override func keyDown(with event: NSEvent) {
    if event.keyCode == 53 || event.keyCode == 49 { dismiss() } else { super.keyDown(with: event) }
  }
}
