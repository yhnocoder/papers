import AppKit
import UniformTypeIdentifiers

@MainActor
final class Application: NSObject, NSApplicationDelegate {
    private var window: ReaderWindow?

    func applicationDidChangeScreenParameters(_ notification: Notification) {
        window?.fitDisplay()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        do {
            let issue = try Magazine.load()
            let screen = NSScreen.main?.visibleFrame ?? CGRect(x: 0, y: 0, width: 1512, height: 982)
            let size = CGSize(width: min(1600, screen.width - 32), height: min(1030, screen.height - 32))
            let frame = CGRect(x: screen.midX - size.width / 2, y: screen.midY - size.height / 2,
                               width: size.width, height: size.height)
            let window = ReaderWindow(contentRect: frame,
                styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
                backing: .buffered, defer: false)
            self.window = window
            window.minSize = CGSize(width: 760, height: 520)
            window.title = "Papers · \(issue.date)"
            window.configureTitlebar()
            window.isReleasedWhenClosed = false
            window.appearance = NSAppearance(named: .darkAqua)
            window.backgroundColor = NSColor(srgbRed: 0.22, green: 0.18, blue: 0.10, alpha: 1)
            let reader = Reader(issue)
            window.contentView = reader
            window.delegate = reader
            let menu = NSMenu()
            let app = NSMenu(title: "Papers")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = app
            app.addItem(withTitle: "隐藏 Papers", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
            app.addItem(withTitle: "退出 Papers", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
            let picture = NSMenu(title: "图片")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = picture
            picture.addItem(withTitle: "复制原图", action: #selector(Reader.copyFigure(_:)), keyEquivalent: "c")
            picture.addItem(.separator())
            picture.addItem(withTitle: "放大", action: #selector(Reader.zoomIn(_:)), keyEquivalent: "+")
            picture.addItem(withTitle: "缩小", action: #selector(Reader.zoomOut(_:)), keyEquivalent: "-")
            picture.addItem(withTitle: "适合窗口", action: #selector(Reader.resetZoom(_:)), keyEquivalent: "0")
            let view = NSMenu(title: "窗口")
            menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = view
            view.addItem(withTitle: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
            view.addItem(withTitle: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
            let fullScreen = view.addItem(withTitle: "进入全屏", action: #selector(NSWindow.toggleFullScreen(_:)),
                                          keyEquivalent: "f")
            fullScreen.keyEquivalentModifierMask = [.command, .control]
            fullScreen.target = window
            let debug = view.addItem(withTitle: "翻页调试盘", action: #selector(Reader.toggleTurnPanel(_:)), keyEquivalent: "t")
            debug.keyEquivalentModifierMask = [.command, .option]
            debug.target = reader
            let meter = view.addItem(withTitle: "显示帧率仪表盘", action: #selector(Reader.toggleMeter(_:)), keyEquivalent: "p")
            meter.keyEquivalentModifierMask = [.command, .option]
            meter.target = reader
            NSApp.mainMenu = menu
            window.makeKeyAndOrderFront(nil)
            window.makeFirstResponder(reader)
            NSApp.activate(ignoringOtherApps: true)
        } catch {
            NSAlert(error: error).runModal()
            NSApp.terminate(nil)
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

@MainActor
func exportSpreads(to folder: URL) throws {
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    let issue = try Magazine.load()
    let press = try Press(pages: PrintedPages(issue), count: issue.pages)
    func export(_ frame: Frame, named name: String) throws {
        let scene = try press.draw(frame)
        let context = CGContext.canvas(frame.size, scale: frame.scale)
        context.paint(scene, at: CGRect(origin: .zero, size: frame.size))
        _ = Navigation(issue: issue, page: frame.page, size: frame.size).controls(in: context)
        let path = folder.appending(path: name + ".png")
        guard let output = CGImageDestinationCreateWithURL(path as CFURL, UTType.png.identifier as CFString, 1, nil),
              let image = context.makeImage() else { throw CocoaError(.fileWriteUnknown) }
        CGImageDestinationAddImage(output, image, nil)
        if !CGImageDestinationFinalize(output) { throw CocoaError(.fileWriteUnknown) }
    }
    let viewport = CGSize(width: 1728, height: 1080)
    try export(Frame(size: viewport, scale: 2, page: 25, presentation: .window(buttonBottom: 28)), named: "Window")
    try export(Frame(size: viewport, scale: 2, page: 25, presentation: .fullScreen), named: "Fullscreen")
    try export(Frame(size: CGSize(width: 1728, height: 1117), scale: 2, page: 3,
                     presentation: .immersive(safeTop: 37)), named: "Immersive")
    for page in stride(from: 1, through: issue.pages, by: 2) {
        for size in [CGSize(width: 1512, height: 982), CGSize(width: 1280, height: 800)] {
            let small = size.width == 1280
            if small && page != 3 { continue }
            try autoreleasepool {
                let frame = Frame(size: size, scale: 2, page: page, presentation: .reference)
                if small || [1,3,9,19,21,33].contains(page) {
                    try export(frame, named: "\(page)\(small ? "-small" : "")")
                } else {
                    _ = try press.draw(frame)
                }
            }
        }
    }
    print("Rendered \(issue.pages) pages")
}

if CommandLine.arguments.count == 3, CommandLine.arguments[1] == "--export" {
    try exportSpreads(to: URL(filePath: CommandLine.arguments[2]))
} else {
    let app = NSApplication.shared
    let delegate = Application()
    app.delegate = delegate
    app.setActivationPolicy(.regular)
    app.run()
}
