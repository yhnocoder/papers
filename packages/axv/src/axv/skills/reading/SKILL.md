# 为一篇论文写精读笔记

当前目录是你这一篇的工作目录：

- `papers.md`：这篇论文的标题、档位，正文和附录所在的文件，以及能用的图和每张图的引用地址。
- `papers/<id>/`：`paper.md` 是正文，`appendix.md` 是附录（有的论文没有），`figures/` 里是论文的图（从 PDF 转出的论文没有）。
- `papers.jsonl`：这篇论文的 id 和档位，用来核对。
- `glossary.md`：术语表的索引，每行是一个术语的 id、中文名和英文名。`glossary.json` 是带解释的全表，要看某个术语的解释时，用 Grep 按 id 查。
- `.skills/reading/taste.md`：读者是谁、笔记由什么组成、怎样写。
- `.skills/reading/instructions.md`：这一档的用途、篇幅、配图和公式。
- `.skills/reading/reader.md`：试读者的说明，试读那一步交给试读者。
- `.skills/reading/revising.md`：修订清单。
- `.skills/reading/schema.py`：`judged.jsonl` 那一行的格式。

需要的材料都在上面列出的文件里：不读别的文件，不上网查；正文用 Read 亲自读，不写脚本处理。

## 步骤

1. **读说明和正文。** 先完整读 taste.md、instructions.md、schema.py 和 papers.md。再用 Read 读完正文，文件长的用 offset 和 limit 分段读，直到读完；附录里有正文缺的细节时再读附录。
2. **列提纲。** 想好这篇最重要的是哪一件事，按 taste.md 的讲述顺序，定下要讲哪些、删掉哪些次要的事，写进 `process.md`。
3. **选图。** 从 papers.md 列出的图里，按正文里的图注挑出候选，每张候选都要亲眼看过：SVG 先运行 `python3 .skills/reading/render.py <文件>`，渲染成同名加 `.png` 的图片，再用 Read 打开这张 PNG；PNG、JPG 直接用 Read 打开。自己画的示意图也这样渲染、查看。
4. **写稿。** 照 taste.md 和 instructions.md 写出标题和正文，存到 `drafts/draft.md`。同时按 schema.py 写好 `judged.jsonl`：这篇的 id，以及稿子里标出、但术语表里没有的术语。
5. **核对。** 对照原文逐个核对稿子里的数字和事实，在 process.md 里记下每个数字的出处（文件和行号），改掉核对出的问题。
6. **试读。** 你读过论文，会不自觉地用记忆补上稿子里缺的推理，所以要请一个没读过论文的人试读。运行 `python3 .skills/reading/reader.py`，它会把稿子、配图和术语解释准备进 `reader/`，并打印交给试读者的任务；它报错时按提示改好再运行。然后用 Agent 工具启动一个子 agent，model 设为 `sonnet`，把打印出的任务原样交给它，不要再告诉它论文内容、你的提纲或你对稿子的看法。它会把试读报告写到 `drafts/reader-report.md`。
7. **修订。** 读 revising.md 和试读报告，把稿子当成别人写的，逐句修订，结果写到 `note.md`。修订的每一处，以及试读报告每一条怎么处理，都在 process.md 里写明。修订中新标出或删掉了术语的，同时更新 judged.jsonl 的 terms。
8. **再核对。** 修订后，重新对照原文核对 note.md 里的每个数字。
9. **核对 judged.jsonl。** 确认 judged.jsonl 的 terms 和 note.md 一致：note.md 里标出、但术语表里没有的术语都在 terms 里，terms 里的每个术语 note.md 都标出了。

## 输出

- `note.md`：第一行是 `# 标题`，空一行后是正文。正文里需要小标题时用 `##`，写法见 taste.md。
- `figures/`：自己画的示意图（SVG）和渲染出的 PNG。不画图就不用建。
- `judged.jsonl`：一行 JSON，格式见 schema.py。
- `drafts/draft.md`：修订前的稿子。
- `reader/`：reader.py 为试读者准备的稿子、配图和术语解释。
- `drafts/reader-report.md`：试读者写的试读报告。
- `process.md`：提纲、每个数字的出处、每张图的选用理由、修订的每一处改动、试读报告每一条的处理。

全部写完后运行下面的命令，它会列出不合格的地方：

```
python3 .skills/reading/check.py
```

按它列出的问题修改，然后再运行，直到它输出「合格」。如果开始时 `note.md` 或 `judged.jsonl` 已经存在，先运行这条命令，只改它列出的问题，合格的部分保持原样。

`papers.md`、`papers.jsonl`、`glossary.md`、`glossary.json`、`papers/` 和 `.skills/` 里的文件是输入，保持原样；渲染论文的图时在 `papers/<id>/figures/` 里生成的 PNG 除外。
