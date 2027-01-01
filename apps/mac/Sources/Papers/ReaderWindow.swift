import AppKit

final class ReaderWindow: NSWindow {
    private struct Restore {
        let frame: NSRect
        let displayFrame: NSRect
        let style: StyleMask
        var title: String
        let options: NSApplication.PresentationOptions

        func windowFrame(on display: NSScreen?) -> NSRect {
            guard let display, display.frame != displayFrame else { return frame }
            let area = display.visibleFrame
            let width = min(frame.width, area.width)
            let height = min(frame.height, area.height)
            return NSRect(x: area.midX - width / 2, y: area.midY - height / 2, width: width, height: height)
        }
    }

    private var restore: Restore?
    var isImmersive: Bool { restore != nil }

    func setIssueTitle(_ text: String) {
        title = text
        restore?.title = text
    }

    override var canBecomeKey: Bool { isImmersive || super.canBecomeKey }
    override var canBecomeMain: Bool { isImmersive || super.canBecomeMain }

    override func constrainFrameRect(_ frameRect: NSRect, to screen: NSScreen?) -> NSRect {
        isImmersive ? frameRect : super.constrainFrameRect(frameRect, to: screen)
    }

    func fitDisplay() {
        guard isImmersive, let display = screen ?? NSScreen.main else { return }
        if frame != display.frame { setFrame(display.frame, display: true) }
        contentView?.needsLayout = true
    }

    var presentation: Presentation {
        if isImmersive { return .immersive(safeTop: screen?.safeAreaInsets.top ?? 0) }
        if styleMask.contains(.fullScreen) { return .fullScreen }
        let buttons: [NSWindow.ButtonType] = [.closeButton, .miniaturizeButton, .zoomButton]
        let bottom = buttons.compactMap { standardWindowButton($0) }
            .filter { !$0.isHiddenOrHasHiddenAncestor }
            .compactMap { contentView?.convert($0.bounds, from: $0).maxY }
            .max() ?? 0
        return .window(buttonBottom: bottom)
    }

    func showBook() {
        let animate = !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        animationBehavior = .none
        alphaValue = animate ? 0 : 1
        displayIfNeeded()
        makeKeyAndOrderFront(nil)
        makeFirstResponder(contentView)
        guard animate else { return }
        NSAnimationContext.runAnimationGroup { context in
            context.duration = 0.38
            context.timingFunction = CAMediaTimingFunction(name: .easeOut)
            animator().alphaValue = 1
        }
    }

    override func sendEvent(_ event: NSEvent) {
        let contextClick = event.type == .rightMouseDown || (event.type == .leftMouseDown && event.modifierFlags.contains(.control))
        if contextClick, let reader = contentView as? Reader, reader.showPassageMenu(for: event) {
            return
        }
        if event.type == .leftMouseDown, event.clickCount == 2, !isImmersive,
           !styleMask.contains(.fullScreen), attachedSheet == nil, let reader = contentView as? Reader {
            let point = reader.convert(event.locationInWindow, from: nil)
            let controls: [NSWindow.ButtonType] = [.closeButton, .miniaturizeButton, .zoomButton]
            let overControl = controls.compactMap { standardWindowButton($0) }.contains {
                !$0.isHiddenOrHasHiddenAncestor && reader.convert($0.bounds, from: $0).insetBy(dx: -4, dy: -4).contains(point)
            }
            if point.y >= 0, point.y < reader.geometry.origin.y, !overControl {
                zoom(nil)
                return
            }
        }
        super.sendEvent(event)
    }

    func configureTitlebar() {
        titleVisibility = .hidden
        titlebarAppearsTransparent = true
        titlebarSeparatorStyle = .none
        let button = standardWindowButton(.zoomButton)
        button?.target = self
        button?.action = #selector(toggleFullScreen(_:))
    }

    override func toggleFullScreen(_ sender: Any?) {
        if styleMask.contains(.fullScreen) {
            super.toggleFullScreen(sender)
            return
        }
        if !isImmersive, sender is NSButton, NSApp.currentEvent?.modifierFlags.contains(.option) == true {
            zoom(sender)
            return
        }
        if let saved = restore {
            let display = screen ?? NSScreen.main
            restore = nil
            NSApp.presentationOptions = saved.options
            styleMask = saved.style
            title = saved.title
            configureTitlebar()
            hasShadow = true
            isMovable = true
            setFrame(constrainFrameRect(saved.windowFrame(on: display), to: display), display: true)
        } else if let display = screen ?? NSScreen.main {
            restore = Restore(frame: frame, displayFrame: display.frame, style: styleMask,
                              title: title, options: NSApp.presentationOptions)
            NSApp.presentationOptions = [.autoHideDock, .autoHideMenuBar]
            styleMask = .borderless
            hasShadow = false
            isMovable = false
            setFrame(display.frame, display: true)
        }
        makeKeyAndOrderFront(nil)
        (contentView as? Reader)?.restoreFocus()
        contentView?.needsLayout = true
    }

    override func performClose(_ sender: Any?) {
        if isImmersive {
            if delegate?.windowShouldClose?(self) != false { close() }
        } else { super.performClose(sender) }
    }

    override func close() {
        if let saved = restore { NSApp.presentationOptions = saved.options }
        super.close()
    }

    override func validateMenuItem(_ menuItem: NSMenuItem) -> Bool {
        if menuItem.action == #selector(toggleFullScreen(_:)) {
            menuItem.title = isImmersive || styleMask.contains(.fullScreen) ? "退出全屏" : "进入全屏"
            return true
        }
        if isImmersive && menuItem.action == #selector(performClose(_:)) { return true }
        return super.validateMenuItem(menuItem)
    }
}
