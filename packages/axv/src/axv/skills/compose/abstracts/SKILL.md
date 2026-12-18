# 把论文摘要译成中文

当前目录是这一次的工作目录：

- `papers.jsonl`：要译的论文，每行一篇，有 id、英文标题和英文摘要。
- `.skills/compose/instructions.md`：摘要怎么译。
- `.skills/compose/schema.py`：`judged.jsonl` 每一行的格式。

步骤：

1. 读 instructions.md 和 schema.py。
2. 用 Read 读 papers.jsonl，逐篇把摘要译成中文。
3. 按 schema.py 写 `judged.jsonl`：每篇一行，顺序和 papers.jsonl 相同。

写完后运行下面的命令，它会列出不合格的地方：

```
python3 .skills/compose/check.py
```

按它列出的问题修改，然后再运行，直到它输出「合格」。`papers.jsonl` 和 `.skills/` 里的文件是输入，保持原样。
