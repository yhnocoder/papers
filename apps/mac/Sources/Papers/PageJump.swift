import AppKit

final class PageJump: NSView, NSTextFieldDelegate {
    private let issue: Magazine
    private let field = NSTextField()
    private let submit = NSButton()
    private let prompt = NSTextField(labelWithString: "前往")
    private let slip = NSView()
    var onFinish: ((Int?) -> Void)?
    override var isFlipped: Bool { true }
    override var mouseDownCanMoveWindow: Bool { false }

    init(issue: Magazine, page: Int) {
        self.issue = issue
        super.init(frame: .zero)
        appearance = NSAppearance(named: .aqua)
        setAccessibilityRole(.group)
        setAccessibilityLabel("前往页码")
        slip.frame = CGRect(x: 0, y: 0, width: 196, height: 58)
        slip.wantsLayer = true
        addSubview(slip)
        Stationery.shadow(slip, radius: 12, offset: 5, inset: 1)
        let surface = CALayer()
        surface.frame = slip.bounds
        surface.cornerRadius = 5
        surface.masksToBounds = true
        surface.backgroundColor = CGColor(srgbRed: 244/255, green: 240/255, blue: 230/255, alpha: 1)
        if let paper = Stationery.paper {
            surface.contents = paper
            surface.contentsRect = CGRect(x: 0, y: 0, width: slip.frame.width/418, height: slip.frame.height/418)
        }
        slip.layer?.addSublayer(surface)
        prompt.font = .systemFont(ofSize: 13, weight: .medium)
        prompt.textColor = .paperMuted
        prompt.alignment = .center
        prompt.frame = CGRect(x: 6, y: 19, width: 46, height: 20)
        slip.addSubview(prompt)
        field.frame = CGRect(x: 54, y: 17, width: 53, height: 24)
        field.stringValue = String(page)
        field.font = .monospacedDigitSystemFont(ofSize: 19, weight: .medium)
        field.textColor = .paperInk
        field.isBordered = false
        field.drawsBackground = false
        field.focusRingType = .none
        field.alignment = .center
        field.usesSingleLineMode = true
        field.delegate = self
        field.setAccessibilityLabel("页码，1 至 \(issue.pages)")
        slip.addSubview(field)
        let line = CALayer()
        line.frame = CGRect(x: 54, y: 14, width: 53, height: 1)
        line.backgroundColor = NSColor.paperAccent.cgColor
        slip.layer?.addSublayer(line)
        let count = NSTextField(labelWithString: "/  \(issue.pages)")
        count.frame = CGRect(x: 114, y: 19, width: 41, height: 19)
        count.font = .monospacedDigitSystemFont(ofSize: 13, weight: .regular)
        count.textColor = .paperMuted
        slip.addSubview(count)
        submit.image = NSImage(systemSymbolName: "arrow.right", accessibilityDescription: "前往")
        submit.isBordered = false
        submit.title = ""
        submit.imagePosition = .imageOnly
        submit.contentTintColor = .paperAccent
        submit.frame = CGRect(x: 151, y: 12, width: 36, height: 34)
        submit.target = self
        submit.action = #selector(confirm)
        slip.addSubview(submit)
    }

    required init?(coder: NSCoder) { nil }

    func fit(_ bounds: CGRect, anchor: CGRect) {
        frame = bounds
        let x = max(12, min(bounds.width - slip.frame.width - 12, anchor.midX - slip.frame.width / 2))
        slip.setFrameOrigin(CGPoint(x: floor(x), y: floor(anchor.minY - slip.frame.height - 8)))
    }

    func focus() {
        window?.makeFirstResponder(field)
        field.selectText(nil)
    }

    func show() {
        focus()
        guard !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return }
        let motion = CABasicAnimation(keyPath: "transform.translation.y")
        motion.fromValue = 9
        motion.toValue = 0
        motion.duration = 0.16
        motion.timingFunction = CAMediaTimingFunction(name: .easeOut)
        slip.layer?.add(motion, forKey: "rise")
        let fade = CABasicAnimation(keyPath: "opacity")
        fade.fromValue = 0
        fade.toValue = 1
        fade.duration = 0.13
        slip.layer?.add(fade, forKey: "fade")
    }

    @objc private func confirm() {
        if let value = issue.pageNumber(field.stringValue) {
            onFinish?(value)
        } else {
            indicateInvalid(true)
            focus()
            if !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
                let motion = CAKeyframeAnimation(keyPath: "transform.translation.x")
                motion.values = [0, -4, 3, -2, 0]
                motion.duration = 0.2
                slip.layer?.add(motion, forKey: "invalid")
            }
        }
    }

    func controlTextDidChange(_ notification: Notification) {
        indicateInvalid(!field.stringValue.isEmpty && issue.pageNumber(field.stringValue) == nil)
    }

    private func indicateInvalid(_ invalid: Bool) {
        prompt.stringValue = invalid ? "1–\(issue.pages)" : "前往"
        prompt.textColor = invalid ? .paperAccent : .paperMuted
        field.textColor = invalid ? .paperAccent : .paperInk
        submit.contentTintColor = invalid ? .paperMuted : .paperAccent
    }

    func control(_ control: NSControl, textView: NSTextView, doCommandBy command: Selector) -> Bool {
        switch command {
        case #selector(insertNewline(_:)): confirm()
        case #selector(cancelOperation(_:)): onFinish?(nil)
        default: return false
        }
        return true
    }

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        if event.modifierFlags.intersection([.command, .option, .control]) == .command,
           let editor = field.currentEditor() {
            switch event.charactersIgnoringModifiers?.lowercased() {
            case "a": editor.selectAll(nil)
            case "x": editor.cut(nil)
            case "c": editor.copy(nil)
            case "v": editor.paste(nil)
            default: return super.performKeyEquivalent(with: event)
            }
            return true
        }
        return super.performKeyEquivalent(with: event)
    }

    override func mouseDown(with event: NSEvent) {
        if slip.frame.contains(convert(event.locationInWindow, from: nil)) { focus() }
        else { onFinish?(nil) }
    }
}
