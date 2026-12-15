# 从 Interested 里找出够 Featured 的论文

当前目录是你这一份的工作目录：

- `papers.md`：按顺序列出这一份的论文，每篇的标题、摘要、前一步写的总结和理由，以及正文和附录所在的文件。
- `papers/`：每篇论文一个目录，`paper.md` 是正文，`appendix.md` 是附录（有的论文没有）。
- `papers.jsonl`：同样的论文，只用来核对 id 和顺序。
- `.skills/recall/instructions.md`：这一步怎么判断、怎么输出，是判断标准。
- `.skills/recall/taste.md`：读者关心哪些方向，用来了解读者。
- `.skills/recall/schema.py`：每一行输出的格式。

## 判断

完整读 instructions.md、taste.md 和 schema.py，再完整读 `papers.md`。按 instructions.md 先挑出可能够 Featured 的论文，再用 Read 读完它们的 `paper.md`，文件长的用 offset 和 limit 分段读，直到读完；附录只在读完正文仍然判断不出时才读。严格只依据 instructions.md 判断。除了这些文件和你自己的输出，不要读别的文件，不要上网查，不要写脚本处理正文，挑出的每篇都要亲自读正文后判断。

## 输出

写入 `judged.jsonl`，每篇一行 JSON，顺序与 `papers.jsonl` 一致，没挑出来的论文也要有一行。

写完后运行下面的命令，它会列出不合格的行：

```
python3 .skills/recall/check.py
```

只处理它列出的问题：改不合格的行，补上缺少的论文，删掉多余或重复的行，按 `papers.jsonl` 的顺序排好；其余的行不要动。然后再运行，直到它输出「合格」。如果 `judged.jsonl` 已经存在，先运行这条命令，只处理它列出的问题，不要重判合格的行。

不要改 `papers.md`、`papers.jsonl`、`papers/` 和 `.skills/` 里的文件。

最后报告挑出了哪几篇，各读了哪几篇的正文。
