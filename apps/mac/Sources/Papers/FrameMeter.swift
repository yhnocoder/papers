import AppKit
import Metal

@MainActor
final class FrameMeter: NSView {
    private var run = 0
    private var first = 0.0
    private var last = 0.0
    private var count = 0
    private var intervals = [Double]()
    private var longest = 0.0
    private var waitingSince: Double?
    private var waited = 0.0
    private var refreshed = 0.0
    private var running = false

    init() {
        super.init(frame: NSRect(x: 0, y: 0, width: 260, height: 64))
        isHidden = true
        wantsLayer = true
        layer?.zPosition = 1
        setAccessibilityRole(.staticText)
    }

    required init?(coder: NSCoder) { nil }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    func begin() {
        guard !running else { return }
        run += 1
        running = true
        first = 0
        last = 0
        longest = 0
        refreshed = 0
        waited = 0
        waitingSince = nil
        count = 0
        intervals.removeAll(keepingCapacity: true)
        needsDisplay = true
    }

    func waiting(_ value: Bool) {
        if value {
            if waitingSince == nil { waitingSince = CACurrentMediaTime() }
        } else if let start = waitingSince {
            waited += CACurrentMediaTime() - start
            waitingSince = nil
        }
    }

    func track(_ drawable: CAMetalDrawable) {
        guard running, !isHidden else { return }
        let generation = run
        drawable.addPresentedHandler { [weak self] presented in
            let timestamp = presented.presentedTime
            Task { @MainActor in
                guard let self, self.run == generation else { return }
                self.record(timestamp)
            }
        }
    }

    func record(_ timestamp: Double) {
        guard timestamp > last else { return }
        if count == 0 {
            first = timestamp
        } else {
            let delta = timestamp - last
            longest = max(longest, delta)
            intervals.append(delta)
            if intervals.count > 48 { intervals.removeFirst() }
        }
        last = timestamp
        count += 1
        if !running || last - refreshed >= 0.125 {
            refreshed = last
            needsDisplay = true
        }
    }

    func end() {
        guard running else { return }
        waiting(false)
        running = false
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        NSColor(srgbRed: 0.09, green: 0.085, blue: 0.075, alpha: 0.92).setFill()
        NSBezierPath(roundedRect: bounds, xRadius: 10, yRadius: 10).fill()
        let recent = intervals.suffix(24)
        let fps = running ? Double(recent.count) / max(0.0001, recent.reduce(0,+)) :
                            Double(max(0,count-1)) / max(0.0001, last-first)
        let value = count < 2 ? "— FPS" : String(format: "%.0f FPS", fps)
        let elapsed = waited + (waitingSince.map { CACurrentMediaTime() - $0 } ?? 0)
        let detail = String(format: "最长帧 %.1f ms   等纹理 %.0f ms", longest*1000, elapsed*1000)
        let status = running ? "实时" : "上次平均"
        setAccessibilityLabel("\(status) \(value)  \(detail)")
        func label(_ text: String, _ x: CGFloat, _ y: CGFloat, _ size: CGFloat, _ color: NSColor) {
            (text as NSString).draw(at: CGPoint(x:x,y:y), withAttributes: [
                .font: NSFont.monospacedDigitSystemFont(ofSize:size,weight:.medium), .foregroundColor: color
            ])
        }
        label(value, 12, 31, 16, .white)
        label(status, 12, 11, 10, .lightGray)
        label(detail, 92, 11, 10, .white)
        for (index,delta) in intervals.reversed().enumerated() {
            let height = CGFloat(min(26, delta * 1000 * 0.95))
            let color: NSColor = delta > 0.025 ? .systemOrange : NSColor(srgbRed:0.69,green:0.86,blue:0.71,alpha:1)
            color.setFill()
            NSRect(x: 245-CGFloat(index)*3.2, y: 29, width: 2.3, height: max(1,height)).fill()
        }
    }
}
