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
        if isImmersive { close() } else { super.performClose(sender) }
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
