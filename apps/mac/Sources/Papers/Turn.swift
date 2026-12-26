import Foundation
import simd

struct TurnSettings: Codable, Equatable {
    var duration = 750.0
    var gap = 110.0
    var bend = 3.2
    var twist = 0.5
    var shadow = 0.75
    var transmission = 0.9
    var seed: UInt32 = 23
}

struct SheetPose {
    let low: Int
    let high: Int
    var progress: Double
    var front: Int { low + 1 }
    var back: Int { high }
}

struct TurnSample {
    let left: Int
    let right: Int
    let sheets: [SheetPose]
    var pages: [Int] { [left, right] + sheets.flatMap { [$0.front, $0.back] } }
}

struct TurnPlan {
    struct Flight {
        let low: Int
        let high: Int
        let forward: Bool
        var start: Double
        let duration: Double
        var end: Double { start + duration }

        func pose(at time: Double) -> SheetPose {
            let x = min(1, max(0, (time - start) / duration))
            let eased = x < 0.5 ? 0.5 * pow(2 * x, 1.6) : 1 - 0.5 * pow(2 - 2 * x, 2.4)
            return SheetPose(low: low, high: high, progress: forward ? eased : 1 - eased)
        }
    }

    let source: Int
    let target: Int
    let settings: TurnSettings
    private(set) var flights: [Flight]
    var length: Double { flights.map(\.end).max() ?? 0 }
    var isJump: Bool { flights.contains { $0.high - $0.low > 2 } }

    init(from: Int, to: Int, settings: TurnSettings, jump: Bool = false, current: TurnSample? = nil,
         delay: Double = 0) {
        source = from
        target = to
        self.settings = settings
        let left = current?.left ?? from
        let right = (current?.right ?? from + 1) - 1
        let first = min(left, to)
        let last = max(right, to)
        let count = (last - first) / 2
        let steps = jump && current == nil ? min(count, 3) : count
        let stops = (0...steps).map { first + 2 * Int((Double($0 * count) / Double(max(steps, 1))).rounded()) }
        var active = [Flight]()
        var pending = [(Int,Int)]()
        for (a,b) in zip(stops, stops.dropFirst()) {
            if let sheet = current?.sheets.first(where: { $0.low == a }) {
                let forward = a < to
                let p = forward ? sheet.progress : 1 - sheet.progress
                let x = p < 0.5 ? 0.5 * pow(2*p, 1/1.6) : 1 - 0.5 * pow(2-2*p, 1/2.4)
                active.append(Flight(low: a, high: b, forward: forward, start: -x * settings.duration,
                                     duration: settings.duration))
            } else {
                pending.append((a,b))
            }
        }
        if to < left { pending.reverse() }
        var next = delay
        for (low,high) in pending {
            var ends = active.map(\.end).filter { $0 > next }.sorted()
            if ends.count >= 4 {
                next = ends.removeFirst()
                ends.removeAll { $0 <= next }
            }
            let duration = max(settings.duration * (ends.isEmpty ? 1 : 0.68), (ends.last ?? next) - next + 60)
            active.append(Flight(low: low, high: high, forward: low < to, start: next, duration: duration))
            next += settings.gap
        }
        flights = active.sorted { $0.low < $1.low }
    }

    mutating func deferLaunches(after time: Double, by delay: Double) {
        for i in flights.indices where flights[i].start >= time { flights[i].start += delay }
    }

    func pagesToPrepare(at time: Double, reverse: Bool) -> [Int] {
        var pages = sample(time).pages
        let upcoming = flights.filter { reverse ? $0.end > time - 500 && $0.start < time
                                                 : $0.start < time + 500 && $0.end > time }
                              .sorted { reverse ? $0.end > $1.end : $0.start < $1.start }
        for f in upcoming {
            let exposed = f.forward != reverse ? f.high + 1 : f.low
            for page in [f.low + 1, f.high, exposed] where !pages.contains(page) {
                if pages.count == 12 { return pages }
                pages.append(page)
            }
        }
        return pages
    }

    func sample(_ time: Double) -> TurnSample {
        var left = flights.first?.low ?? target
        var right = left + 1
        var sheets = [SheetPose]()
        for flight in flights {
            var pose = flight.pose(at: time)
            if pose.progress >= 1 {
                left = pose.high
                right = left + 1
            } else if pose.progress > 0 {
                if let prior = sheets.last {
                    pose.progress = min(pose.progress, max(prior.progress * 0.95, prior.progress - 0.004))
                }
                sheets.append(pose)
                right = pose.high + 1
            }
        }
        return TurnSample(left: left, right: right, sheets: sheets)
    }
}

struct TurnVertex {
    var position: SIMD3<Float>
    var normal: SIMD3<Float>
    var uv: SIMD2<Float>
}

enum TurnMesh {
    static let columns = 80
    static let rows = 24
    static let indices: [UInt16] = {
        var result = [UInt16]()
        for y in 0..<rows {
            for x in 0..<columns {
                let i = UInt16(y * (columns + 1) + x)
                let j = i + UInt16(columns + 1)
                result += [i, i+1, j, j, i+1, j+1]
            }
        }
        return result
    }()

    static func vertices(_ sheet: SheetPose, settings: TurnSettings, bias: Float) -> [TurnVertex] {
        var seed = settings.seed &+ UInt32(sheet.low) &* 0x9e3779b9
        func random() -> Float {
            seed = seed &* 1664525 &+ 1013904223
            return Float(seed) / Float(UInt32.max) * 2 - 1
        }
        let t = Float(sheet.progress)
        let lift = sin(.pi * t)
        let lead = cos(.pi * t * t * t)
        let lag = -0.65 + random() * 0.15
        let positive = max(0, lead)
        let bend = Float(settings.bend) * (1 + random() * 0.14) * lift * (positive - lag * (1 - positive))
        let twist = Float(settings.twist) * (1 + random() * 0.45)
        let stride = columns + 1
        var mesh = [TurnVertex]()
        mesh.reserveCapacity(stride * (rows + 1))
        for row in 0...rows {
            let v = Float(row) / Float(rows)
            var p = SIMD3<Float>(0, v * 920, 0.15 + bias)
            for col in 0...columns {
                if col > 0 {
                    let s = (Float(col) - 0.5) / Float(columns)
                    let curl = bend * pow(s, 1.35) * (1 + twist * (1 - 2*v))
                    let angle = min(Float.pi, max(0, .pi * t + curl - 0.4 * lift * exp(-5*s)))
                    p.x += cos(angle) * (728 / Float(columns))
                    p.z += sin(angle) * (728 / Float(columns))
                }
                mesh.append(TurnVertex(position: p, normal: .zero, uv: SIMD2(Float(col)/Float(columns), v)))
            }
        }
        for i in mesh.indices {
            let col = i % stride
            let u = mesh[col == columns ? i : i+1].position - mesh[col == 0 ? i : i-1].position
            let v = mesh[min(i+stride, rows*stride+col)].position - mesh[max(i-stride,col)].position
            mesh[i].normal = simd_normalize(simd_cross(u, v))
        }
        return mesh
    }
}
