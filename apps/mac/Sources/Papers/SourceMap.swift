import CryptoKit
import Foundation

struct SourceMap {
    struct Span: Codable, Equatable {
        let source: String
        let digest: String
        let start: Int
        let end: Int
    }

    private struct Segment {
        let layout: Range<Int>
        let original: Range<Int>
        let atomic: Bool

        func project(_ range: Range<Int>, reverse: Bool) -> Range<Int>? {
            let (from, to) = reverse ? (original, layout) : (layout, original)
            let part = range.clamped(to: from)
            guard !part.isEmpty else { return nil }
            if atomic { return to }
            let offset = to.lowerBound - from.lowerBound
            return (part.lowerBound + offset)..<(part.upperBound + offset)
        }
    }

    let field: String
    let digest: String
    private var segments = [Segment]()

    init(_ field: String, _ source: String) {
        self.field = field
        digest = SHA256.hash(data: Data(source.utf8)).map { String(format: "%02x", $0) }.joined()
    }

    static func identity(_ field: String, _ source: String) -> Self {
        var map = Self(field, source)
        map.add(0..<source.utf16.count, at: 0)
        return map
    }

    mutating func add(_ range: Range<Int>, at offset: Int, atomicLength: Int? = nil) {
        guard !range.isEmpty else { return }
        let original = offset..<(offset + (atomicLength ?? range.count))
        segments.append(Segment(layout: range, original: original, atomic: atomicLength != nil))
    }

    func expandingTerms(_ range: Range<Int>) -> Range<Int> {
        var result = range
        for segment in segments where segment.atomic && segment.layout.overlaps(range) {
            result = min(result.lowerBound, segment.layout.lowerBound)..<max(result.upperBound, segment.layout.upperBound)
        }
        return result
    }

    func spans(_ range: Range<Int>) -> [Span] {
        segments.compactMap { segment in
            guard let r = segment.project(range, reverse: false) else { return nil }
            return Span(source: field, digest: digest, start: r.lowerBound, end: r.upperBound)
        }
    }

    func ranges(_ span: Span) -> [Range<Int>] {
        guard span.source == field, span.digest == digest, span.start >= 0, span.end > span.start else { return [] }
        return segments.compactMap { $0.project(span.start..<span.end, reverse: true) }
    }
}
