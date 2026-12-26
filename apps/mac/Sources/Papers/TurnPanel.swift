import AppKit

@MainActor
final class TurnPanel: NSPanel, NSWindowDelegate {
    private unowned let player: TurnPlayer
    private let modes = NSSegmentedControl(labels: ["单张", "连翻", "跨页"], trackingMode: .selectOne,
                                           target: nil, action: nil)
    private let heading = NSTextField(labelWithString: "")
    private let readout = NSTextField(labelWithString: "")
    private let progress = NSSlider(value: 0, minValue: 0, maxValue: 1000, target: nil, action: nil)
    private let play = NSButton(title: "播放", target: nil, action: nil)
    private let locked = NSButton(checkboxWithTitle: "固定随机参数", target: nil, action: nil)
    private let source = NSPopUpButton()
    private let direction = NSSegmentedControl(labels: ["向前", "向后"], trackingMode: .selectOne,
                                               target: nil, action: nil)
    private let sliders = [
        ("连翻张数", 2.0, 8.0, 4.0), ("起翻间隔", 50, 350, 110), ("单张时长", 250, 1800, 750),
        ("纸张弯曲", 0, 5, 3.2), ("纸张扭转", 0, 1, 0.5), ("阴影强度", 0, 1, 0.75), ("透光程度", 0, 1.5, 0.9)
    ]
    private var inputs = [NSSlider]()
    private var labels = [NSTextField]()
    private var tracks = [(NSProgressIndicator,NSTextField)]()
    private var startPage: Int { 2 * source.indexOfSelectedItem + 1 }

    init(player: TurnPlayer) {
        self.player = player
        super.init(contentRect: NSRect(x: 0, y: 0, width: 338, height: 548),
                   styleMask: [.titled, .closable, .utilityWindow, .nonactivatingPanel], backing: .buffered, defer: false)
        title = "翻页调试盘"
        isFloatingPanel = true
        isReleasedWhenClosed = false
        hidesOnDeactivate = true
        delegate = self
        let stack = NSStackView()
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 9
        stack.translatesAutoresizingMaskIntoConstraints = false
        contentView!.addSubview(stack)
        NSLayoutConstraint.activate([stack.leadingAnchor.constraint(equalTo: contentView!.leadingAnchor, constant: 16),
                                     stack.topAnchor.constraint(equalTo: contentView!.topAnchor, constant: 16)])
        func row(_ items: NSView...) {
            let bar = NSStackView(views: items)
            bar.spacing = 7
            bar.alignment = .centerY
            bar.distribution = .fill
            bar.widthAnchor.constraint(equalToConstant: 306).isActive = true
            stack.addArrangedSubview(bar)
        }
        func button(_ name: String, _ action: Selector) -> NSButton {
            let b = NSButton(title: name, target: self, action: action)
            b.controlSize = .small
            return b
        }
        func divide() {
            let line = NSBox()
            line.boxType = .separator
            line.widthAnchor.constraint(equalToConstant: 306).isActive = true
            stack.addArrangedSubview(line)
        }
        for n in stride(from: 1, through: player.reader.issue.pages, by: 2) {
            source.addItem(withTitle: "第 \(n)–\(n+1) 页")
        }
        for control in [modes, direction, source, locked] as [NSControl] {
            control.target = self
            control.action = #selector(change)
            control.controlSize = .small
        }
        modes.selectedSegment = 1
        direction.selectedSegment = 0
        locked.state = .on
        row(source, direction)
        row(modes, button("定位 428 ms", #selector(example)))
        divide()
        heading.font = .systemFont(ofSize: 12, weight: .medium)
        readout.font = .monospacedDigitSystemFont(ofSize: 11, weight: .regular)
        readout.alignment = .right
        row(heading, readout)
        progress.target = self
        progress.action = #selector(scrub)
        progress.isContinuous = true
        progress.setAccessibilityLabel("总时间轴")
        row(progress)
        play.target = self
        play.action = #selector(toggle)
        play.controlSize = .small
        row(button("−0.1%", #selector(previous)), play, button("慢放", #selector(slow)),
            button("倒放", #selector(reverse)), button("+0.1%", #selector(next)))
        for _ in 0..<4 {
            let bar = NSProgressIndicator()
            bar.style = .bar
            bar.controlSize = .small
            bar.isIndeterminate = false
            bar.maxValue = 1
            let label = NSTextField(labelWithString: "—")
            label.font = .monospacedDigitSystemFont(ofSize: 11, weight: .regular)
            label.widthAnchor.constraint(equalToConstant: 117).isActive = true
            tracks.append((bar,label))
            row(label,bar)
        }
        divide()
        for (name,lo,hi,value) in sliders {
            let caption = NSTextField(labelWithString: name)
            caption.font = .systemFont(ofSize: 12)
            let slider = NSSlider(value: value, minValue: lo, maxValue: hi, target: self, action: #selector(change))
            slider.controlSize = .small
            slider.isContinuous = true
            slider.setAccessibilityLabel(name)
            let valueLabel = NSTextField(labelWithString: "")
            valueLabel.font = readout.font
            valueLabel.alignment = .right
            valueLabel.widthAnchor.constraint(equalToConstant: 55).isActive = true
            inputs.append(slider)
            labels.append(valueLabel)
            row(caption, slider, valueLabel)
        }
        divide()
        row(locked, button("恢复默认", #selector(reset)), button("复制状态", #selector(copyState)))
        setContentSize(NSSize(width: 338, height: stack.fittingSize.height + 32))
        if let screen = player.reader.window?.screen {
            setFrameTopLeftPoint(NSPoint(x: screen.visibleFrame.maxX - 360, y: screen.visibleFrame.maxY - 30))
        }
        setFrameAutosaveName("TurnPanel")
    }

    func open(at page: Int) {
        source.selectItem(at: (page - 1) / 2)
        direction.selectedSegment = page + 8 > player.reader.issue.pages ? 1 : 0
        orderFront(nil)
        if !player.active { preview(0) } else { syncReadout() }
    }

    func windowWillClose(_ notification: Notification) {
        if player.inspecting { player.stop() }
        else if player.active && !player.playing && !player.settling { player.play(1) }
    }

    @objc private func change() { preview(player.requestedTime / max(1, player.plan?.length ?? 1)) }

    private func preview(_ fraction: Double) {
        let sign = direction.selectedSegment == 0 ? 1 : -1
        let count = Int(inputs[0].doubleValue.rounded())
        let steps = modes.selectedSegment == 0 ? 1 : count
        let end = modes.selectedSegment == 2 ? (sign > 0 ? player.reader.issue.pages : 1) : startPage + 2*sign*steps
        let target = player.reader.issue.spread(end)
        inputs[0].isEnabled = modes.selectedSegment == 1
        inputs[1].isEnabled = modes.selectedSegment != 0
        for i in inputs.indices {
            let n = inputs[i].doubleValue
            if i <= 2 { inputs[i].doubleValue = n.rounded() }
            labels[i].stringValue = i == 0 ? "\(count)" : i < 3 ? "\(Int(n.rounded())) ms" : String(format: "%.2f",n)
        }
        let settings = TurnSettings(duration: inputs[2].doubleValue, gap: inputs[1].doubleValue,
                                    bend: inputs[3].doubleValue, twist: inputs[4].doubleValue,
                                    shadow: inputs[5].doubleValue, transmission: inputs[6].doubleValue,
                                    seed: locked.state == .on ? 23 : player.settings.seed)
        player.settings = settings
        let plan = TurnPlan(from: startPage, to: target, settings: settings, jump: modes.selectedSegment == 2)
        play.isEnabled = target != startPage
        player.inspect(plan, fraction: fraction)
        syncReadout()
    }

    @objc private func scrub() {
        let f = progress.doubleValue / 1000
        if player.inspecting, let plan = player.plan { player.seek(f * plan.length) } else { preview(f) }
    }

    @objc private func previous() { step(-1) }
    @objc private func next() { step(1) }
    private func step(_ amount: Double) {
        progress.doubleValue = max(0, min(1000, progress.doubleValue.rounded() + amount))
        scrub()
    }

    private func run(_ speed: Double) {
        if !player.active { preview(0) }
        if !player.inspecting && speed < 0 { preview(1) }
        if locked.state == .off && (player.requestedTime == 0 || player.requestedTime == player.plan?.length) {
            player.settings.seed = UInt32.random(in: 1...UInt32.max)
            preview(0)
        }
        player.play(speed)
    }
    @objc private func toggle() {
        if player.playing { player.pause(); syncReadout() }
        else { run(1) }
    }
    @objc private func slow() { run(0.25) }
    @objc private func reverse() { run(-1) }
    @objc private func reset() {
        for i in inputs.indices { inputs[i].doubleValue = sliders[i].3 }
        locked.state = .on
        change()
    }
    @objc private func example() {
        source.selectItem(at: 1)
        direction.selectedSegment = 0
        modes.selectedSegment = 1
        reset()
        player.seek(428)
    }

    func syncReadout() {
        guard isVisible else { return }
        if let failure = player.failure { heading.stringValue = "Metal 不可用"; readout.stringValue = failure; return }
        guard let plan = player.plan else {
            heading.stringValue = "等待翻页"
            readout.stringValue = ""
            play.title = "播放"
            progress.doubleValue = 0
            for (bar,label) in tracks { bar.doubleValue = 0; label.stringValue = "—" }
            return
        }
        let f = player.requestedTime / max(1,plan.length)
        heading.stringValue = "第 \(plan.source) → \(plan.target) 页"
        readout.stringValue = String(format:"%.1f%%    %.1f / %.0f ms", f*100, player.requestedTime, plan.length)
        progress.doubleValue = f * 1000
        play.title = player.playing ? "暂停" : "播放"
        let sheets = plan.sample(player.requestedTime).sheets
        for (i,(bar,label)) in tracks.enumerated() {
            let sheet = i < sheets.count ? sheets[i] : nil
            bar.doubleValue = sheet?.progress ?? 0
            label.stringValue = sheet.map { String(format:"%d–%d   %.1f%%", $0.front, $0.back, 100*$0.progress) } ?? "—"
        }
    }

    @objc private func copyState() {
        guard let plan = player.plan else { return }
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        guard let data = try? encoder.encode(plan.settings) else { return }
        let pose = plan.sample(player.requestedTime).sheets.map { "\($0.front)/\($0.back)=\($0.progress)" }.joined(separator: ", ")
        let timing = plan.flights.map { "\($0.low)→\($0.high) \($0.forward ? "+" : "-") \($0.start) / \($0.duration)" }.joined(separator: ", ")
        let text = "\(player.reader.issue.date) · \(plan.source) → \(plan.target) · \(player.requestedTime) ms · \(pose)\n" +
                   String(decoding: data, as: UTF8.self) + "\n" + timing
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
    }
}
