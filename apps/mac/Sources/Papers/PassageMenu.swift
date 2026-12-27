import SwiftUI

@MainActor
final class PassageMenu: NSView {
    @Observable final class Selection {
        var item: NSMenuItem?
    }

    private struct Commands: View {
        let menu: NSMenu
        let selection: Selection
        let choose: (NSMenuItem) -> Void

        var body: some View {
            VStack(spacing: 1) {
                ForEach(menu.items, id: \.self) { item in
                    if item.isSeparatorItem {
                        Divider().padding(.horizontal, 10).padding(.vertical, 4)
                    } else {
                        row(item)
                    }
                }
            }
            .padding(6)
            .frame(width: 212)
            .overlay {
                RoundedRectangle(cornerRadius: 19)
                    .strokeBorder(.linearGradient(colors: [.white, .white.opacity(0.12), .white.opacity(0.75)],
                                                  startPoint: .topLeading, endPoint: .bottomTrailing), lineWidth: 0.8)
                    .allowsHitTesting(false)
            }
            .environment(\.colorScheme, .light)
            .accessibilityElement(children: .contain)
        }

        private func row(_ item: NSMenuItem) -> some View {
            let active = selection.item === item
            return Button { choose(item) } label: {
                HStack(spacing: 9) {
                    if let image = item.image { Image(nsImage: image).frame(width: 18) }
                    Text(item.title)
                    Spacer()
                    if !item.keyEquivalent.isEmpty {
                        let key = item.keyEquivalent.uppercased()
                        Text((key == item.keyEquivalent ? "⇧⌘" : "⌘") + key)
                            .font(.system(size: 12)).opacity(active ? 0.94 : 0.68)
                    }
                }
                .font(.system(size: 14, weight: .medium))
                .foregroundStyle(active ? Color.white : Color(nsColor: .paperInk))
                .padding(.horizontal, 11).frame(height: 32)
                .background(Color(nsColor: .paperAccent).opacity(active ? 0.80 : 0), in: .rect(cornerRadius: 13))
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .onHover { inside in
                if inside { selection.item = item }
                else if selection.item === item { selection.item = nil }
            }
        }
    }

    private let commands: NSMenu
    private let selection = Selection()
    override var isFlipped: Bool { true }
    override var acceptsFirstResponder: Bool { true }

    init(_ commands: NSMenu, at point: CGPoint, frame: CGRect) {
        self.commands = commands
        super.init(frame: frame)
        autoresizingMask = [.width, .height]
        let host = NSHostingView(rootView: Commands(menu: commands, selection: selection) { [weak self] in self?.choose($0) })
        let size = host.fittingSize
        let x = point.x + size.width + 12 < bounds.width ? point.x + 3 : point.x - size.width - 3
        let y = min(point.y - 5, bounds.height - size.height - 12)
        let rect = CGRect(origin: CGPoint(x: max(12, x).rounded(), y: max(12, y).rounded()), size: size)
        let frost = NSVisualEffectView(frame: rect)
        frost.blendingMode = .withinWindow
        frost.material = .menu
        frost.appearance = NSAppearance(named: .aqua)
        frost.state = .active
        frost.alphaValue = 0.45
        frost.wantsLayer = true
        frost.layer?.cornerRadius = 19
        frost.layer?.masksToBounds = true
        addSubview(frost)
        let glass = NSGlassEffectView(frame: rect)
        glass.style = .clear
        glass.appearance = NSAppearance(named: .aqua)
        glass.cornerRadius = 19
        glass.tintColor = NSColor.white.withAlphaComponent(0.14)
        addSubview(glass)
        host.frame = rect
        host.clipsToBounds = false
        addSubview(host)
    }

    required init?(coder: NSCoder) { nil }

    func dismiss() {
        window?.makeFirstResponder(superview)
        removeFromSuperview()
    }

    private func choose(_ item: NSMenuItem) {
        dismiss()
        if let action = item.action { NSApp.sendAction(action, to: item.target, from: item) }
    }

    override func mouseDown(with event: NSEvent) { dismiss() }
    override func scrollWheel(with event: NSEvent) {}

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        guard event.modifierFlags.contains(.command) else { return false }
        dismiss()
        return commands.performKeyEquivalent(with: event)
    }

    override func keyDown(with event: NSEvent) {
        switch event.keyCode {
        case 53: dismiss()
        case 36, 76, 49:
            if let item = selection.item { choose(item) }
        case 125, 126:
            let items = commands.items.filter { !$0.isSeparatorItem }
            let down = event.keyCode == 125
            let index = selection.item.flatMap { items.firstIndex(of: $0) } ?? (down ? -1 : 0)
            selection.item = items[(index + (down ? 1 : -1) + items.count) % items.count]
        default: dismiss()
        }
    }
}
