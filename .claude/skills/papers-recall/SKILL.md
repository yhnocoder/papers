---
name: papers-recall
description: 执行某一天论文的 recall stage：取出这一批次的全部论文，只看标题和摘要、按兴趣标准逐篇判断想看、待定或不想看，产出当天的结果和一份可读的清单。用户说「跑某天的摘要」时使用。
argument-hint: <日期 yyyymmdd> [sonnet|opus|haiku] [这一次判断时的额外要求]
arguments: [date]
---

# papers-recall：执行一天的摘要阶段

漏斗的第一段：决定这一天的每篇论文值不值得往下读正文。

本次的日期：`$date`。日期为空时先问用户要，形如 `20260604`，拿到后代入下面的命令。

日期后面可以跟模型（`sonnet`、`opus`、`haiku`，默认是 `sonnet`，不套用项目规则里「默认 opus」那一条）和一段额外要求。额外要求会交给判断论文的 subagent 的，主会话可以视情况调整，第 2 步的命令会把它带过去。

## 步骤

### 1. 取论文

```
python3 "${CLAUDE_SKILL_DIR}/recall.py" fetch $date
```

- 成功：进入第 2 步。
- 失败：把报错告诉用户并停下。报「窗口里没有论文」时，同时把元数据库同步命令给用户，由用户来跑。

```bash
AWS_ACCESS_KEY_ID=$DPC_R2_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY=$DPC_R2_SECRET_ACCESS_KEY \
uvx --from awscli aws s3 sync s3://dailypapers-catalog/catalog data/catalog \
  --endpoint-url https://$DPC_R2_ACCOUNT_ID.r2.cloudflarestorage.com --region auto
```

### 2. 准备

```
python3 "${CLAUDE_SKILL_DIR}/recall.py" prepare $ARGUMENTS
```

日期后面的文字里有引号、`$` 这类 shell 特殊字符时，把那段文字整体用单引号括起来再执行。

- 成功：命令打印一行 JSON，进入第 3 步。
- 失败：把报错告诉用户并停下。

### 3. 判断

用 Workflow 工具运行 `${CLAUDE_SKILL_DIR}/recall.js`（作为 `scriptPath`），`args` 传第 2 步打印的那个 JSON 对象，原样传，传对象不传字符串。

- 结束后不论结果如何，进入第 4 步。

### 4. 合并

```
python3 "${CLAUDE_SKILL_DIR}/recall.py" merge $date
```

- 成功：进入第 5 步。
- 失败：命令会列出有问题的份号。在第 2 步的 JSON 里加上 `"only": [<这些份号>]`，再运行一次 workflow，然后重新执行本步。同一份连续失败两次就把报错告诉用户并停下。不要手改 subagent 的输出。

### 5. 生成清单

```
python3 "${CLAUDE_SKILL_DIR}/recall.py" summary $date
```

- 成功：命令打印篇数和清单文件的路径，进入第 6 步。
- 失败：把报错告诉用户并停下。

### 6. 告诉用户

用中文，简短，内容来自第 5 步的输出和清单文件：

1. 这一天多少篇，放行多少篇，其中想看和待定各多少，想看的按方向怎么分布。
2. 清单文件的路径。
3. 清单里「待定」一节的论文逐篇列出，附原因。
4. 执行中出过的问题，例如哪一份重跑过。

workflow 返回的 subagent 报告里有对兴趣标准的意见，不用转述，用户问起再说。

## 不要做的事

- 不改 `${CLAUDE_SKILL_DIR}/guideline.md`。
