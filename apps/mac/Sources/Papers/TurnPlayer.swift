import AppKit
import MetalKit

@MainActor
final class TurnPlayer: NSObject {
    unowned let reader: Reader
    private var layer = CAMetalLayer()
    private var raster: TurnRaster?
    private var renderer: TurnRenderer?
    private var link: CADisplayLink?
    private var loading = Set<Int>()
    private var generation = 0
    private(set) var concealedSpread: ClosedRange<Int>?
    private var waiting = [Int]()
    private var keep = Set<Int>()
    private var lastTick = 0.0
    private var rate = 0.0
    private var lastReadout = 0.0
    private var size: CGSize = .zero
    private var scale: CGFloat = 1
    private var lastLaunch = -Double.infinity
    private var pending: Double?
    private var nextTarget: Int?
    private(set) var plan: TurnPlan?
    private(set) var time = 0.0
    var requestedTime: Double { pending ?? time }
    private(set) var inspecting = false
    private(set) var settling = false
    private(set) var failure: String?
    var panel: TurnPanel?
    var active: Bool { plan != nil }
    var playing: Bool { rate != 0 }
    var settings = TurnSettings()

    init(reader: Reader) {
        self.reader = reader
        super.init()
        configureLayer()
    }

    private func configureLayer() {
        layer.pixelFormat = .bgra8Unorm
        layer.colorspace = CGColorSpace(name: CGColorSpace.sRGB)
        layer.isOpaque = false
        layer.actions = ["position": NSNull(), "bounds": NSNull(), "hidden": NSNull(), "sublayers": NSNull()]
    }

    private func alignTextures() {
        let next = TurnRaster(reader.geometry, backing: reader.window?.backingScaleFactor ?? 1)
        guard next != raster else { return }
        let replacing = raster != nil
        raster = next
        generation += 1
        loading.removeAll()
        waiting.removeAll()
        renderer?.clearPages()
        if replacing { discardSurface() }
    }

    func discardSurface() {
        guard layer.superlayer == nil, !layer.bounds.isEmpty else { return }
        layer = CAMetalLayer()
        configureLayer()
        layer.device = renderer?.device
    }

    func warm(_ page: Int) {
        guard failure == nil, !active else { return }
        do {
            if renderer == nil {
                renderer = try TurnRenderer()
                layer.device = renderer?.device
            }
            alignTextures()
            renderer?.trim(around: page)
            let pages = [0, 2, -2, 4, -4].flatMap { [page + $0, page + $0 + 1] }
            request(pages.filter { (1...reader.issue.pages).contains($0) })
        } catch { fail(error) }
    }

    func changeIssue(concealing spread: Int? = nil) {
        stop()
        discardSurface()
        concealedSpread = spread.map { $0...($0 + 1) }
        generation += 1
        loading.removeAll()
        renderer?.clearPages()
        panel?.close()
        panel = nil
    }

    func uncover() {
        guard let spread = concealedSpread else { return }
        concealedSpread = nil
        invalidate(Set(spread))
    }

    func invalidate(_ pages: Set<Int>) {
        for page in pages { renderer?.discard(page) }
    }

    private func fail(_ error: Error) {
        failure = String(describing: error)
        NSLog("Turn: %@", failure!)
        let target = nextTarget ?? plan?.target
        let preview = inspecting
        stop()
        if let target, !preview { reader.land(target) }
        panel?.syncReadout()
    }

    private func request(_ pages: [Int]) {
        alignTextures()
        guard let renderer else { return }
        var needed = pages
        if let plan, !inspecting {
            let step = plan.target >= plan.source ? 2 : -2
            for offset in [step, step*2, -step, -step*2] {
                let n = plan.target + offset
                guard n >= 1, n + 1 <= reader.issue.pages else { continue }
                for index in [n,n+1] where needed.count < 14 && !needed.contains(index) {
                    needed.append(index)
                }
            }
        }
        keep = Set(needed)
        waiting = needed.filter { !renderer.has($0) && !loading.contains($0) }
        fillQueue()
    }

    private func fillQueue() {
        guard let renderer, let raster, failure == nil else { return }
        while loading.count < 3 && !waiting.isEmpty {
            let page = waiting.removeFirst()
            loading.insert(page)
            let ribbons = reader.ribbons(on: page)
            let concealed = concealedSpread?.contains(page) == true
            Task { [weak self, issue = reader.issue, generation] in
                do {
                    let texture = try await renderer.loader.load(page, issue: issue, raster: raster, concealed: concealed, ribbons: ribbons)
                    guard let self, self.generation == generation else { return }
                    loading.remove(page)
                    if keep.contains(page) {
                        if concealed == (concealedSpread?.contains(page) == true), reader.ribbons(on: page) == ribbons {
                            renderer.install(texture, page: page, keeping: keep)
                        } else {
                            waiting.insert(page, at: 0)
                        }
                    }
                    if let pending { show(pending) }
                    fillQueue()
                } catch {
                    if self?.generation == generation { self?.fail(error) }
                }
            }
        }
    }

    func stop() {
        pause()
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        layer.removeFromSuperlayer()
        CATransaction.commit()
        plan = nil
        nextTarget = nil
        inspecting = false
        settling = false
        pending = nil
        waiting = []
        keep = []
        lastLaunch = -.infinity
        panel?.syncReadout()
    }

    func resized() {
        guard active, size != reader.bounds.size || scale != reader.window?.backingScaleFactor else { return }
        if inspecting { show(requestedTime) } else { stop() }
    }

    func turn(from: Int, to: Int) -> Bool {
        guard renderer != nil, failure == nil, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else {
            stop()
            return false
        }
        if inspecting { stop() }
        if settling { plan = nil; settling = false }
        guard from != to else { return active }
        let jump = abs(from-to) > 6
        let sample = plan?.sample(time)
        if let plan, jump || plan.isJump || nextTarget != nil {
            nextTarget = to == plan.target ? nil : to
            return true
        }
        let delay = max(0, settings.gap - (CACurrentMediaTime() - lastLaunch) * 1000)
        let next = TurnPlan(from: from, to: to, settings: settings, jump: jump, current: sample, delay: delay)
        plan = next
        time = 0
        if next.flights.isEmpty {
            stop()
            return false
        }
        size = reader.bounds.size
        scale = reader.window?.backingScaleFactor ?? 1
        pending = nil
        play(1)
        return true
    }

    func inspect(_ preview: TurnPlan, fraction: Double) {
        guard renderer != nil, failure == nil else { return }
        pause()
        inspecting = true
        settling = false
        plan = preview
        show(preview.length * fraction)
    }

    func pause() {
        link?.invalidate()
        link = nil
        reader.meter.end()
        rate = 0
        lastTick = 0
    }

    func play(_ speed: Double) {
        guard let plan else { return }
        if inspecting && (speed > 0 && requestedTime >= plan.length || speed < 0 && requestedTime <= 0) {
            show(speed > 0 ? 0 : plan.length)
        }
        reader.meter.begin()
        rate = speed
        request(plan.pagesToPrepare(at: requestedTime, reverse: speed < 0))
        lastTick = 0
        if link == nil {
            let display = reader.displayLink(target: self, selector: #selector(tick(_:)))
            if let screen = reader.window?.screen, screen.maximumFramesPerSecond > 60 {
                let maximum = Float(screen.maximumFramesPerSecond)
                display.preferredFrameRateRange = CAFrameRateRange(minimum: 60, maximum: maximum, preferred: maximum)
            }
            display.add(to: .main, forMode: .common)
            link = display
        }
        panel?.syncReadout()
    }

    @objc private func tick(_ sender: CADisplayLink) {
        guard let plan, pending == nil else { lastTick = 0; return }
        let now = sender.targetTimestamp
        let dt = lastTick == 0 ? sender.duration : max(0, min(0.05, now-lastTick))
        lastTick = now
        let next = min(plan.length, max(0, time + dt * 1000 * rate))
        var delayed = false
        if !inspecting, let renderer, plan.flights.contains(where: { $0.start >= time && $0.start < next }),
           !plan.sample(next).pages.allSatisfy({ renderer.has($0) }), !plan.sample(time).sheets.isEmpty {
            self.plan?.deferLaunches(after: time, by: next - time)
            delayed = true
        }
        show(next, delayed: delayed)
        if pending == nil && (rate > 0 && next >= plan.length || rate < 0 && next == 0) {
            pause()
            if !inspecting {
                if let destination = nextTarget {
                    self.plan = nil
                    nextTarget = nil
                    if turn(from: plan.target, to: destination) { return }
                    reader.land(destination)
                    return
                }
                settling = true
                reader.land(plan.target)
            }
            panel?.syncReadout()
        }
    }

    func seek(_ ms: Double) {
        guard let plan, inspecting else { return }
        pause()
        show(min(plan.length, max(0, ms)))
    }

    private func show(_ ms: Double, delayed: Bool = false) {
        guard let plan, let renderer, let host = reader.layer, let window = reader.window else { return }
        size = reader.bounds.size
        scale = window.backingScaleFactor
        let sample = plan.sample(ms)
        request(plan.pagesToPrepare(at: ms, reverse: rate < 0))
        guard sample.pages.allSatisfy({ renderer.has($0) }) else {
            if playing { reader.meter.waiting(true) }
            pending = ms
            panel?.syncReadout()
            return
        }
        reader.meter.waiting(delayed)
        pending = nil
        let pixels = CGSize(width: (size.width*scale).rounded(), height: (size.height*scale).rounded())
        if layer.superlayer !== host || layer.drawableSize != pixels || layer.frame != reader.bounds {
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            if layer.superlayer !== host { host.addSublayer(layer) }
            layer.frame = reader.bounds
            layer.contentsScale = scale
            layer.drawableSize = pixels
            CATransaction.commit()
        }
        guard let raster, let drawable = layer.nextDrawable() else { return }
        reader.meter.track(drawable)
        do {
            try renderer.draw(sample, settings: plan.settings, geometry: reader.geometry, raster: raster,
                              into: drawable.texture, drawable: drawable)
            if !inspecting && plan.flights.contains(where: { $0.start >= time && $0.start < ms }) {
                lastLaunch = CACurrentMediaTime()
            }
            time = ms
            if panel?.isVisible == true && (!playing || CACurrentMediaTime() - lastReadout >= 1.0 / 30) {
                lastReadout = CACurrentMediaTime()
                panel?.syncReadout()
            }
        } catch { fail(error) }
    }
}
