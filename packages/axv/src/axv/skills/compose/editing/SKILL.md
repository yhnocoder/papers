# 写 Featured 和 Interested 的导读，合并新术语

当前目录是这一次的工作目录：

- `papers.md`：这一次要写哪几版导读，每一版有哪些论文，每篇的精读笔记在哪个文件。
- `notes/<id>.md`：精读笔记，第一行是标题，后面是正文。
- `terms.md`：今天各篇笔记新起的术语（没有新术语时没有这个文件）。
- `glossary.md`：术语表的索引，每行是一个术语的 id、中文名和英文名。`glossary.json` 是带解释的全表，要看某个术语的解释时，用 Grep 按 id 查。
- `papers.jsonl`：这一次要做的事，用来核对。
- `.skills/compose/instructions.md`：导读写给谁、写哪几篇、怎么写。
- `.skills/compose/schema.py`：`judged.jsonl` 那一行的格式。

需要的材料都在上面列出的文件里：不读别的文件，不上网查。

## 步骤

1. **读说明。** 完整读 instructions.md、schema.py 和 papers.md。
2. **读笔记。** 用 Read 读 papers.md 列出的每一篇笔记。
3. **写导读。** 按 instructions.md 写出 papers.md 列出的每一版，写到 `guides/<版>.md`，例如 `guides/featured.md`。写完按 instructions.md 的「交稿前」逐段检查和删改。
4. **合并术语。** 有 terms.md 时，按下面的「合并术语」判断哪些术语说的是同一个概念。把结果按 schema.py 写进 `judged.jsonl`，只有一行，id 是 `editing`。

全部写完后运行下面的命令，它会列出不合格的地方：

```
python3 .skills/compose/check.py
```

按它列出的问题修改，然后再运行，直到它输出「合格」。如果开始时 `guides/` 或 `judged.jsonl` 已经存在，先运行这条命令，只改它列出的问题，合格的部分保持原样。

`papers.md`、`papers.jsonl`、`notes/`、`terms.md`、`glossary.md`、`glossary.json` 和 `.skills/` 里的文件是输入，保持原样。

## 合并术语

`terms.md` 列出今天各篇笔记新起的术语。有的新术语和另一个新术语、或者和术语表里已有的词条说的是同一个概念，只是 id 或叫法不同。这一步把它们找出来，合成一条，写进 `judged.jsonl` 的 `same`。

- 只判断是不是同一个概念，不重新判断一个词该不该收进术语表。
- 一组里有术语表已有的词条时，keep 写它的 id；术语表里已有的解释不替换。如果组里某个新术语的解释比术语表里的更准确、更好懂，把那个新术语的 id 写进 better，由读者决定换不换。
- 一组里都是新术语时，keep 从组里挑一个更通用、更好懂的 id。
- 术语表里已有的词条之间不合并。没有要合并的，或者没有 terms.md，`same` 写 `[]`。

导读里标的术语用合并后留下的 id。
