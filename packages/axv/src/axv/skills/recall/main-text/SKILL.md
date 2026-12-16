# 读正文，判断一份论文的范围和档位

当前目录是你这一份的工作目录：

- `papers.md`：按顺序列出这一份要判断的论文，每篇的标题、正文和附录所在的文件，以及摘要筛选留下的问题。
- `papers/`：每篇论文一个目录，`paper.md` 是正文，`appendix.md` 是附录（有的论文没有）。
- `papers.jsonl`：同样的论文，用来核对 id 和顺序。
- `.skills/recall/taste.md`：读者要看什么样的论文，是判断标准。
- `.skills/recall/instructions.md`：这一步怎么判断、怎么输出。
- `.skills/recall/schema.py`：每一行输出的格式。它用到的方向和原因的取值定义在 `.skills/recall/taste.py`。

## 判断

先完整读 taste.md、instructions.md、schema.py 和 taste.py，再读 `papers.md`。然后按顺序一篇一篇判断：用 Read 读完这一篇的 `paper.md`，文件长的用 offset 和 limit 分段读，直到读完；读完正文仍然判断不出时，再读附录。

判断只依据 taste.md、instructions.md 和你亲自读到的正文。需要的材料都在上面列出的文件里：不读别的文件，不上网查；正文用 Read 亲自读，不写脚本处理。

## 输出

每判断完一篇，就把这一篇的结果作为一行 JSON 追加到 `judged.jsonl`，再读下一篇。顺序与 `papers.jsonl` 一致。每篇的 `summary` 和 `why` 都针对这一篇单独写，筛掉的论文也一样。

全部写完后运行下面的命令，它会列出不合格的行：

```
python3 .skills/recall/check.py
```

按它列出的问题修改：改不合格的行，补上缺少的论文，删掉多余或重复的行，按 `papers.jsonl` 的顺序排好；合格的行保持原样。然后再运行，直到它输出「合格」。如果开始时 `judged.jsonl` 已经存在，先运行这条命令，只判断它列出的缺少的论文和不合格的行，合格的行保持原样。

`papers.md`、`papers.jsonl`、`papers/` 和 `.skills/` 里的文件是输入，保持原样。

最后报告三个档位各自的篇数，以及提名为 Featured 候选的篇数。
