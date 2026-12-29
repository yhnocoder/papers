import AppKit
import MarkdownUI
import Synchronization

struct TypesetFonts: @unchecked Sendable {
    static let shared = Result { try TypesetFonts() }

    let roman: CTFontDescriptor
    let headline: CTFontDescriptor
    let indexFont: NSFont
    let italic: CTFontDescriptor
    let bylineFont: NSFont
    let folioFont: NSFont
    let figureFont: NSFont
    let family: String

    private struct Faces: @unchecked Sendable {
        let descriptors: [CTFontDescriptor]
    }

    private static func load(_ files: [URL]) -> [[CTFontDescriptor]] {
        let result = Mutex(Array(repeating: Faces(descriptors: []), count: files.count))
        DispatchQueue.concurrentPerform(iterations: files.count) { index in
            let faces = CTFontManagerCreateFontDescriptorsFromURL(files[index] as CFURL) as? [CTFontDescriptor] ?? []
            result.withLock { $0[index] = Faces(descriptors: faces) }
        }
        return result.withLock { $0 }.map(\.descriptors)
    }

    private init() throws {
        let fonts = try FileManager.default.contentsOfDirectory(at: asset("Serif"), includingPropertiesForKeys: nil)
        var weights = [Double: [URL]]()
        for weight in [400, 600, 700, 900] {
            weights[Double(weight)] = fonts.filter { $0.lastPathComponent.hasSuffix("-\(weight)-normal.woff2") }
                .sorted { $0.lastPathComponent < $1.lastPathComponent }
        }
        func faces(_ url: URL) -> [CTFontDescriptor] {
            CTFontManagerCreateFontDescriptorsFromURL(url as CFURL) as? [CTFontDescriptor] ?? []
        }
        func face(_ descriptors: [CTFontDescriptor], _ style: String) throws -> CTFontDescriptor {
            guard let match = descriptors.first(where: {
                CTFontDescriptorCopyAttribute($0, kCTFontStyleNameAttribute) as? String == style
            }) else { throw CocoaError(.fileReadCorruptFile) }
            return match
        }
        func cascade(_ primary: CTFontDescriptor, _ others: [CTFontDescriptor]) -> CTFontDescriptor {
            CTFontDescriptorCreateCopyWithAttributes(primary, [kCTFontCascadeListAttribute: others] as CFDictionary)
        }
        func serif(_ weight: Int) throws -> CTFontDescriptor {
            let files = weights[Double(weight)] ?? []
            guard let latin = files.first(where: { $0.lastPathComponent.contains("-latin-") }),
                  let primary = faces(latin).first else { throw CocoaError(.fileReadCorruptFile) }
            return cascade(primary, Self.load(files.filter { $0 != latin }).flatMap { $0 })
        }
        headline = try serif(700)
        indexFont = CTFontCreateWithFontDescriptor(try serif(600), 13.5, nil)
        italic = try face(faces(asset("NewsreaderItalic.woff2")), "Italic")
        let sans = try FileManager.default.contentsOfDirectory(at: asset("Sans"), includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "woff2" }.sorted { $0.lastPathComponent < $1.lastPathComponent }
        let sansFaces = Self.load(sans)
        let primary = faces(asset("Sans/noto-sans-sc-latin-wght-normal.woff2"))
        func sansDescriptor(_ style: String) throws -> CTFontDescriptor {
            try cascade(face(primary, style), sansFaces.map { try face($0, style) })
        }
        let regular = try sansDescriptor("Regular")
        bylineFont = CTFontCreateWithFontDescriptor(regular, 12, nil)
        folioFont = CTFontCreateWithFontDescriptor(regular, 11, nil)
        figureFont = CTFontCreateWithFontDescriptor(try sansDescriptor("Medium"), 12, nil)
        let roman = asset("Newsreader.woff2")
        let reader = try face(faces(roman), "Regular")
        self.roman = reader
        family = CTFontCopyFamilyName(CTFontCreateWithFontDescriptor(reader, 14.5, nil)) as String
        MarkdownFonts.register([roman, asset("NewsreaderItalic.woff2")])
        MarkdownFonts.addChunkedFamily("Noto Serif SC", weights: weights)
    }
}
