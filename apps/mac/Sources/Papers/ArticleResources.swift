import AppKit
import CodeUI
import MarkdownCore
import MarkdownUI

struct ArticleResources: MarkdownResources {
    let math: (any MathTypesetter)?
    let mathPreamble = ""
    var sizes = [String: CGSize]()
    func imageSize(_ src: String) -> CGSize? { sizes[src] }
    func ref(label: String, target: String?) -> MarkdownRefHit? { nil }
    func highlight(lines: [String], language: String) -> [[CodeRun]]? { nil }
}
