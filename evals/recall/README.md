# Recall 回归测试

用来检验改 Recall 的 guideline 或换模型以后，判断是变好了还是变坏了。

每个测试集是一份 `<名字>.jsonl`。里面每一行是一篇论文，带着用户确认过的标准答案（`expected`）和依据（`basis`）。

| 测试集 | 内容 |
|---|---|
| `boundaries` | 历次运行中有分歧、或容易判错的边界论文 |
| `sample-20260604` | 从 20260604 分层随机抽的论文，用来检查普通论文没有被改坏 |

## 跑一次

```
uv run evals/recall/evaluate.py prepare <测试集> --model <sonnet|opus>
```

1. 上面这条命令打印一行 JSON，在 Claude Code 里用它作为 args，运行 `.claude/skills/papers-recall/recall.js` 这个 workflow。
2. 跑完后执行 `uv run evals/recall/evaluate.py report <测试集>`。它会打印各项指标，以及和标准答案不一致的论文。

发起 workflow 的那条消息里不要带标注，否则判断论文的 agent 会看到答案。

每次运行的完整记录在 `data/evals/recall/<测试集>/<时间>/` 下，不进 git。

## 指标

| 指标 | 含义 |
|---|---|
| `wrongly_dropped` | 漏放：应该进入 Ranking 却判了不想看，在应该进入的论文里占多少 |
| `wrongly_passed` | 错放：应该判不想看却进入了 Ranking，在应该排除的论文里占多少 |
| `interest_match` | 四种判断和标准答案一致的比例 |
| `reason_match` | 判断一致时，原因也一致的比例（不计标准答案没有指定原因的论文） |
| `direction_overlap` | 两边都判想看时，方向的重合度 |
| `cannot_judge` | 判了无法判断的篇数 |

## Baseline

`baselines/<测试集>/<模型>.json` 是进 git 的参照结果，每个测试集每个模型一份。里面有运行编号、guideline 的指纹、各项指标和每篇的判断。

- 把某次运行存为 baseline：`uv run evals/recall/evaluate.py baseline <测试集> --run <时间>`
- 之后的 `report` 会附上和 baseline 的对比：指标的变化、判断变了的论文，以及两次用的 guideline 是否相同。

## Baseline 结果

由 `baseline` 命令生成，不要手改。

| 测试集 | 模型 | 运行 | guideline | 漏放 | 错放 | 判断一致 | 原因一致 | 方向重合 | 无法判断 |
|---|---|---|---|---|---|---|---|---|---|
| boundaries | opus | 20261211T111020Z | a2bd4c6b8274 | 0.0% | 5.6% | 87.0% | 100.0% | 88.9% | 2 |
| boundaries | sonnet | 20261211T111019Z | a2bd4c6b8274 | 10.7% | 5.6% | 84.8% | 92.3% | 97.6% | 0 |
| sample-20260604 | opus | 20261211T110739Z | a2bd4c6b8274 | 0.0% | 4.5% | 97.4% | 100.0% | 87.3% | 0 |
| sample-20260604 | sonnet | 20261211T110737Z | a2bd4c6b8274 | 0.0% | 4.5% | 92.3% | 100.0% | 87.8% | 0 |
