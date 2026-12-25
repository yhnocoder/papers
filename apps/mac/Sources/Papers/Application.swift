import AppKit

final class ReadingWindow: NSWindow {
  override func sendEvent(_ event: NSEvent) {
    if event.type == .keyDown && event.keyCode == 53,
      let workspace = contentView as? Workspace, attachedSheet == nil,
      (firstResponder as? NSTextView)?.hasMarkedText() != true
    {
      workspace.cancel()
      return
    }
    super.sendEvent(event)
  }
}

@MainActor
final class Application: NSObject, NSApplicationDelegate, NSWindowDelegate {
  private(set) var window: ReadingWindow?
  private(set) var workspace: Workspace?

  func applicationDidFinishLaunching(_ notification: Notification) {
    do {
      let library = try Library()
      let workspace = Workspace(library: library)
      self.workspace = workspace
      let available = NSScreen.main?.visibleFrame ?? CGRect(x: 0, y: 0, width: 1440, height: 900)
      let width = min(available.width - 28, 1460)
      let height = min(available.height - 32, 1010)
      let frame = CGRect(x: available.midX - width / 2, y: available.midY - height / 2, width: width, height: height)
      let window = ReadingWindow(
        contentRect: frame,
        styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
        backing: .buffered, defer: false)
      self.window = window
      window.delegate = self
      window.isReleasedWhenClosed = false
      window.title = "Papers"
      window.appearance = NSAppearance(named: .darkAqua)
      window.titleVisibility = .hidden
      window.titlebarAppearsTransparent = true
      window.titlebarSeparatorStyle = .none
      window.tabbingMode = .disallowed
      window.minSize = CGSize(width: 870, height: 650)
      window.backgroundColor = NSColor(hex: 0x352e21)
      window.contentView = workspace
      NSApp.mainMenu = menus(workspace)
      window.makeKeyAndOrderFront(nil)
      window.makeFirstResponder(workspace.reader)
      NSApp.activate(ignoringOtherApps: true)
      workspace.reader.refresh()
    } catch {
      NSAlert(error: error).runModal()
      NSApp.terminate(nil)
    }
  }

  func windowDidBecomeKey(_ notification: Notification) { workspace?.desk.moving(true) }
  func windowDidResignKey(_ notification: Notification) { workspace?.desk.moving(false) }

  func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

  func applicationWillTerminate(_ notification: Notification) {
    workspace?.conversations.forEach { $0.client.close() }
  }

  private func menus(_ workspace: Workspace) -> NSMenu {
    let main = NSMenu()
    func group(_ name: String) -> NSMenu {
      let menu = NSMenu(title: name)
      let item = main.addItem(withTitle: name, action: nil, keyEquivalent: "")
      item.submenu = menu
      return menu
    }
    let app = group("Papers")
    app.addItem(
      withTitle: "关于 Papers", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
    app.addItem(.separator())
    app.addItem(withTitle: "隐藏 Papers", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
    app.addItem(withTitle: "退出 Papers", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
    let read = group("阅读")
    read.addItem(withTitle: "目录", action: #selector(Workspace.openDirectory), keyEquivalent: "o").target = workspace
    for (i, article) in workspace.library.articles.enumerated() {
      let item = read.addItem(
        withTitle: article.title.excerpt(26), action: #selector(Workspace.choosePaper(_:)),
        keyEquivalent: "\(i + 1)")
      item.target = workspace
      item.tag = i
    }
    read.addItem(.separator())
    read.addItem(withTitle: "问 Codex", action: #selector(Workspace.toggleChat), keyEquivalent: "j").target = workspace
    read.addItem(.separator())
    read.addItem(withTitle: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
    let edit = group("编辑")
    edit.addItem(withTitle: "撤销", action: Selector(("undo:")), keyEquivalent: "z")
    edit.addItem(withTitle: "重做", action: Selector(("redo:")), keyEquivalent: "Z")
    edit.addItem(.separator())
    edit.addItem(withTitle: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
    edit.addItem(withTitle: "复制", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
    edit.addItem(withTitle: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
    edit.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
    edit.addItem(.separator())
    edit.addItem(withTitle: "在笔记中查找", action: #selector(Workspace.find), keyEquivalent: "f").target = workspace
    edit.addItem(withTitle: "查找下一个", action: #selector(Workspace.findNext), keyEquivalent: "g").target = workspace
    edit.addItem(withTitle: "查找上一个", action: #selector(Workspace.findPrevious), keyEquivalent: "G").target = workspace
    let view = group("显示")
    view.addItem(withTitle: "放大字号", action: #selector(Workspace.increase), keyEquivalent: "=").target = workspace
    view.addItem(withTitle: "缩小字号", action: #selector(Workspace.decrease), keyEquivalent: "-").target = workspace
    view.addItem(withTitle: "默认字号", action: #selector(Workspace.standard), keyEquivalent: "0").target = workspace
    view.addItem(.separator())
    let full = view.addItem(withTitle: "切换全屏", action: #selector(NSWindow.toggleFullScreen(_:)), keyEquivalent: "f")
    full.keyEquivalentModifierMask = [.command, .control]
    let window = group("窗口")
    window.addItem(withTitle: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
    window.addItem(withTitle: "缩放", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
    NSApp.windowsMenu = window
    return main
  }
}
