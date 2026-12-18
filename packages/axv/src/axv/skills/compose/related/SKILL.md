# 写 Related 的导读

当前目录是这一次的工作目录：

- `papers.md`：Related 这一版的全部论文，每篇有标题、Main text 写的一两句总结和英文摘要。
- `glossary.md`：术语表的索引，每行是一个术语的 id、中文名和英文名。`glossary.json` 是带解释的全表，要看某个术语的解释时，用 Grep 按 id 查。
- `papers.jsonl`：这一次要做的事，用来核对。
- `.skills/compose/instructions.md`：导读写给谁、怎么写。
- `.skills/compose/schema.py`：`judged.jsonl` 那一行的格式。

需要的材料都在上面列出的文件里：不读别的文件，不上网查。

## 步骤

1. **读说明。** 完整读 instructions.md 和 schema.py。
2. **读论文。** 用 Read 读完 papers.md 里的每一篇。
3. **写导读。** 按 instructions.md 写到 `guides/related.md`。写完按 instructions.md 的「交稿前」检查和删改。
4. **交稿。** 按 schema.py 写 `judged.jsonl`，只有一行，id 是 `related`。

写完后运行下面的命令，它会列出不合格的地方：

```
python3 .skills/compose/check.py
```

按它列出的问题修改，然后再运行，直到它输出「合格」。如果开始时 `guides/related.md` 已经存在，先运行这条命令，只改它列出的问题，合格的部分保持原样。

`papers.md`、`papers.jsonl`、`glossary.md`、`glossary.json` 和 `.skills/` 里的文件是输入，保持原样。
