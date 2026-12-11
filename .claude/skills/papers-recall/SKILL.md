---
name: papers-recall
description: 执行某一天论文的 Recall 阶段：取出这一批次的全部论文，只看标题和摘要、按 guideline 逐篇判断想看、不想看、待定或无法判断，在本地写成一次运行的记录。用户说「跑某天的 recall」时使用。
argument-hint: <日期 yyyymmdd> [sonnet|opus|haiku] [这一次判断时的额外要求]
arguments: [date]
---

# papers-recall：执行一天的 Recall 阶段

漏斗的第一段：决定这一天的每篇论文值不值得往下读正文。同一天可以运行多次，每次在本地留下一份独立的记录，互不覆盖。上传和后面的阶段不归这个 skill 管。

本次的日期：`$date`。日期为空时先问用户要，形如 `20260604`。

日期后面可以跟模型（`sonnet`、`opus`、`haiku`，默认是 `sonnet`，不套用项目规则里「默认 opus」那一条）和一段额外要求。额外要求会交给判断论文的 subagent。

## 步骤

### 1. 准备

```
uv run --with pydantic "${CLAUDE_SKILL_DIR}/recall.py" prepare $date [--model <模型>] [--extra '<额外要求>']
```

用户给了模型就加 `--model`，给了额外要求就加 `--extra`，额外要求整体用单引号括起来。

- 成功：命令打印一行 JSON，进入第 2 步。
- 失败：把报错告诉用户并停下。报「窗口里没有论文」时，同时把元数据库同步命令给用户，由用户来跑。

```bash
AWS_ACCESS_KEY_ID=$DPC_R2_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY=$DPC_R2_SECRET_ACCESS_KEY \
uvx --from awscli aws s3 sync s3://dailypapers-catalog/catalog data/catalog \
  --endpoint-url https://$DPC_R2_ACCOUNT_ID.r2.cloudflarestorage.com --region auto
```

### 2. 判断

用 Workflow 工具运行 `${CLAUDE_SKILL_DIR}/recall.js`（作为 `scriptPath`），`args` 传上一步打印的那个 JSON 对象，原样传，传对象不传字符串。

- 结束后不论结果如何，进入第 3 步。

### 3. 收尾

```
uv run --with pydantic "${CLAUDE_SKILL_DIR}/recall.py" finish <workdir>
```

`<workdir>` 是第 1 步打印的 JSON 里的 `workdir`。

- 成功：命令打印这次运行的统计和记录所在的目录，进入第 4 步。
- 失败：命令打印一个 JSON 对象，里面的 `chunks` 是没有合格的份，`problems` 是它们各自的问题。把这个对象原样作为 `args` 再运行一次第 2 步的 workflow，然后重新执行本步。同一份连续失败两次就把报错告诉用户并停下。不要手改 subagent 的输出。

### 4. 告诉用户

用中文，简短，内容来自第 3 步的输出：

1. 这一天多少篇，进入 Ranking 的有多少篇、占多大比例，四种判断各多少。
2. 想看的论文按方向怎么分布。一篇论文可以属于多个方向，所以各方向的数量加起来可以大于想看的总数。
3. 待定和不想看各自按原因怎么分布。
4. 无法判断的论文逐篇列出，附原因和 `why`。这些是 guideline 的问题影响了结论的论文，需要用户来修订 guideline。
5. 记录所在的目录。
6. 执行中出过的问题，例如哪一份重跑过。

## 不要做的事

- 不改 `${CLAUDE_SKILL_DIR}/guideline.md` 和 `${CLAUDE_SKILL_DIR}/schema.py`。
- 不上传任何东西。
