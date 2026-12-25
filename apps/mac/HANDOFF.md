# Papers macOS 精读 Demo 交接

网页版负责浏览，原生版用于个人精读。这个原型验证了中文图文分页、跟手翻页和引用笔记向 Codex 提问。正式版的界面、资料来源和会话保存方式还待决定。

## 从仓库根目录运行

本机验证环境为 Apple Silicon、macOS 27 和 Swift 6.4。构建需要 Xcode 和 `rsvg-convert`（Homebrew 的 `librsvg`）。首次构建需要下载 SwiftPM 锁定的依赖。

```sh
apps/mac/build.sh
open dist/Papers.app
```

脚本默认构建 Release 版，传入 `debug` 可构建调试版。请用脚本打包，单独运行 SwiftPM 可执行文件会缺少随应用分发的笔记、配图和着色器。应用使用本机临时签名，尚未公证。

用 `xcodebuild -showComponent MetalToolchain` 检查离线编译器，缺少时可运行 `xcodebuild -downloadComponent MetalToolchain`。部分环境里 `xcrun metal` 找不到已安装的工具，脚本会优先使用组件报告的路径。找不到编译器时，应用可在运行时编译 `Turn.metal`。

## 五分钟验收

1. 用 ⌘1 打开自蒸馏笔记。点击红色术语查看定义，点击插图放大。拖动页边后往回拖，再用方向键翻页。系统开启“减弱动态效果”时直接换页。
2. 用 ⌘2 切换到奖励标准笔记。按 ⌘F 搜索 `alpha`，用 ⌘G 遍历匹配项。选中公式后按 ⌘J，确认侧栏引用完整公式。也可以拖选正文，点“问 Codex”。
3. 调整字号，检查引用是否仍指向同一段。按 Esc 收起侧栏。切换论文后再切回，检查阅读位置和草稿是否保留。上述操作均不需要发送问题。

```sh
swift test --package-path apps/mac --disable-automatic-resolution
```

三项离线测试使用仓库中的真实一期，覆盖公式原文、术语别名、查找映射，以及两篇笔记在 15–21 pt 下的分页完整性。已另行验证一次真实流式回答。常规回归无需再次请求模型。

## 代码入口和数据边界

- `Issue.swift` 读取打包的 [2026-12-10 样本](../../packages/press/test/fixtures/edition-2026-12-10.json)，只展示两篇 Featured 笔记。配图由 `build.sh` 从仓库样本转换。缺失的两张图按笔记中的数字重绘，见 `Resources/patch.svg` 和 `Resources/process.svg`，图注已标明来源。
- `Publication.swift` 用 better-swift-markdown 的 BlockLayout 排版，再按行和插图边界分页。`NoteIndex.swift` 将可见文字映射到 Markdown 的 UTF-16 区间。改字号、跳转引用和查找都要保持这些区间一致。依赖锁定在 `d262484c`，未修改上游库。公式使用 JavaScriptCore，应用未嵌入 Chromium 或 WebView。
- `Print.swift` 生成书页，`Reader.swift` 管理选区、手势和相邻页缓存。`MetalPage.swift` 计算纸面网格，`Resources/Turn.metal` 绘制正反面及阴影。无法初始化 Metal 时仍可静态阅读。
- `Workspace.swift` 协调阅读器与侧栏。`Discussion.swift` 为每篇笔记分开维护对话，`Codex.swift` 通过标准输入输出连接本机 Codex CLI 的 app-server。需要已登录的 CLI，可用环境变量 `PAPERS_CODEX` 指定可执行文件路径。

仅在主动发送时启动 Codex。首问会把该篇完整笔记、论文标识、所选文字和问题交给 Codex，后续在同一会话中发送新问题和选区。模型没有收到论文 PDF 或插图像素。应用使用临时线程，退出后不恢复对话、草稿或阅读位置。⌘F 的范围是当前笔记，尚未实现跨论文检索。

## 继续开发前

优先明确精读对象是笔记、原论文还是两者对照。这决定了引用应指向哪份资料，以及应向 Codex 提供什么上下文。接入每日更新时，需要用正式 edition 和配图来源替换构建脚本里的固定样本，并验证超高插图、长术语表、空刊和缺图场景。跨版本保存引用还需要关联论文版本与笔记版本，单独保存页码会在重新排版后失效。
