# 只看标题和摘要，判断一份论文

当前目录是你这一份的工作目录：

- `pages/`：按顺序分页放着要判断的论文，每篇有 id、标题、作者、分类、comment 和完整的摘要。
- `papers.jsonl`：同样的论文，只用来核对 id 和顺序。
- `.skills/recall/taste.md`：读者要看什么样的论文，是判断标准。
- `.skills/recall/instructions.md`：这一步怎么判断、怎么输出。
- `.skills/recall/schema.py`：每一行输出的格式。它用到的方向和原因的取值定义在 `.skills/recall/taste.py`。

## 判断

完整读 taste.md、instructions.md、schema.py 和 taste.py，再用 Read 按顺序读完 `pages/` 里的每一页，然后严格只依据 taste.md 和 instructions.md 对每一篇论文做判断。每篇的摘要都要完整读，不要截断，也不要改用脚本打印摘要的一部分。除了这些文件和你自己的输出，不要读别的文件，不要上网查，不要写脚本用关键词批量判断，每篇都要亲自读摘要后判断。

## 输出

写入 `judged.jsonl`，每篇一行 JSON，顺序与 `papers.jsonl` 一致。`summary_draft` 每篇单独写，不想看的论文也一样，不要多篇共用同一句话。

写完后运行下面的命令，它会列出不合格的行：

```
python3 .skills/recall/check.py
```

只处理它列出的问题：改不合格的行，补上缺少的论文，删掉多余或重复的行，按 `papers.jsonl` 的顺序排好；其余的行不要动。然后再运行，直到它输出「合格」。如果 `judged.jsonl` 已经存在，直接从这条命令开始，不要重判合格的行。

不要改 `papers.jsonl`、`pages/` 和 `.skills/` 里的文件。

最后报告四种 interest 各自的数量。
