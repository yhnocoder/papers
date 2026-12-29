import SwiftUI

struct ReadingSettings: View {
    @State var spaced: Bool
    let apply: (Bool) async throws -> Void
    let close: () -> Void
    @State private var busy = false
    @State private var failure: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            Text("设置").font(.title2.bold())
            Picker("段落样式", selection: $spaced) {
                Text("首行缩进").tag(false)
                Text("段间留白").tag(true)
            }
            .pickerStyle(.segmented)
            .disabled(busy)
            VStack(alignment: .leading, spacing: spaced ? 11 : 0) {
                let indent = spaced ? "" : "　　"
                Text(indent + "多轮对话里，模型每次回答都要读到之前的历史。两次回答用到的前缀，往往大部分相同。")
                Text(indent + "把对话画成一棵树，共享的部分就是树干。从分叉处开始，每个回答才有了自己的上下文。")
            }
            .font(.custom("Songti SC", size: 16))
            .lineSpacing(5)
            .foregroundStyle(Color(white: 0.15))
            .padding(22)
            .frame(maxWidth: .infinity, minHeight: 178, alignment: .leading)
            .background(Color(red: 0.965, green: 0.95, blue: 0.915), in: RoundedRectangle(cornerRadius: 5))
            if let failure { Text(failure).foregroundStyle(.red) }
            HStack {
                if busy {
                    ProgressView().controlSize(.small)
                    Text("正在重新排版…").foregroundStyle(.secondary)
                }
                Spacer()
                Button("取消", action: close).keyboardShortcut(.cancelAction)
                Button("应用") {
                    busy = true
                    Task {
                        do {
                            try await apply(spaced)
                            close()
                        } catch {
                            failure = error.localizedDescription
                            busy = false
                        }
                    }
                }.keyboardShortcut(.defaultAction)
            }.disabled(busy)
        }
        .padding(24)
        .frame(width: 450)
    }
}

extension Reader {
    @objc func showReadingSettings(_ sender: Any?) {
        guard let window, editingAvailable else { return }
        let panel = NSPanel(contentRect: .zero, styleMask: [.titled], backing: .buffered, defer: false)
        panel.title = "设置"
        let settings = ReadingSettings(spaced: issue.spacedParagraphs, apply: applyStyle) { [weak panel] in
            if let panel { panel.sheetParent?.endSheet(panel) }
        }
        let content = NSHostingController(rootView: settings)
        panel.contentViewController = content
        panel.setContentSize(content.view.fittingSize)
        window.beginSheet(panel) { [weak self] _ in self?.restoreFocus() }
    }
}
