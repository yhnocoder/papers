# papers

arXiv 每天新增上千篇论文，和一个研究者手头工作真正有关的往往只有几篇。一篇篇翻标题，一天就没了；只看热门榜单，又容易错过冷门但切中要害的那篇。

这个项目让 agent 把当天的论文从头到尾过一遍：先粗筛，再读正文细分，挑出最值得读的几篇写成精读笔记、全文译成中文，最后编成一期网页。读者每天只需要读这一期。

## 一天的论文怎么变成一期

![流程](assets/flow.svg)

每一步都比上一步读得更细，所以留下的论文也更少。粗的一步先放掉明显无关的大多数，细的一步才把时间花在剩下的论文上：

| 阶段 | 做什么 | 每天剩下 |
|---|---|---|
| Catalog | 收下当天新论文的元数据，去掉已撤稿的 | 700–1000+ |
| Recall · Abstract | 只看标题和摘要，宽松地筛掉不在范围里的 | 约 150 |
| Recall · Main text | 读正文，再筛一遍；留下的分成 Interested 和 Related | 120–150 |
| Curate | 从 Interested 里挑出 Featured | Featured 0–3，Interested 20–40 |
| Reading | 为 Featured 和 Interested 写精读笔记 | 同上 |
| Translate | 把 Featured 全文译成中文，和 Reading 同时进行 | Featured 0–3 |
| Compose | 写今日导读，组装成当天的一期 | 同上 |

一期里的论文分三版，区别在于值得读者为它花多少时间：

- **Featured**：读完会让读者改掉自己工作里的某个做法或判断。每天最多三篇，有长笔记，也有中文全译。没有够格的就空着，不凑数。
- **Interested**：值得读一篇完整的笔记，但不至于改变读者的做法。
- **Related**：在读者关心的范围里，看一两句总结就够了。

「范围」和「够格」的标准写在各步的 `taste.md` 里，换一份 taste，就是给另一位读者筛论文。

精读笔记写完后，还要交给一个没读过这篇论文的「试读者」去读。试读者指出哪里读不懂，写笔记的 agent 再据此修改。论文读得越熟，越容易漏掉读者需要的那一步推理，所以这一步专门请一个不熟的人来读。

读者觉得哪篇分错了档，可以直接调档（网页上的入口还在做）。调档后只重写受影响的导读，再重新组装这一期，不用重跑前面的步骤。

## 怎么跑

需要 [uv](https://docs.astral.sh/uv/)。agent 由 [agentrun](https://github.com/yhnocoder/agentrun) 在沙箱里启动 Claude Code 来跑；翻译用 [tongtu](https://github.com/yhnocoder/tongtu)。

```sh
cp packages/axv/axv.example.toml axv.toml   # 按注释改设置
alias axv="uv run --project packages/axv axv"

axv catalog pull                   # 取来论文元数据的本地副本
axv recall run 2026-12-10          # Abstract，然后 Main text
axv curate 2026-12-10
axv reading 2026-12-10             # 这两步互不依赖，可以同时跑
axv translate 2026-12-10
axv compose 2026-12-10

axv status                         # 看哪些运行在跑、跑到哪了
```

每一步默认接着同一天最近一次的上一步结果往下做，用 `--from` 可以指定接哪一次。中途停下的运行用 `--resume` 接着跑。

## 仓库里有什么

- `packages/axv/`：上面这些命令。`src/axv/skills/` 里是交给各步 agent 的说明。
- `evals/`：Recall 和 Curate 的标准集，修改筛选标准后用来确认没有改坏。
- `.github/workflows/`：从 arXiv 收割元数据放进 catalog，以及代码检查。
- `packages/web/`：网页的前后端，部署成一个 Cloudflare Worker。后端目前只做一件事：每天 06:30 UTC 通过 GitHub 启动收割，08:30 UTC 再启动一次，补上前一次的失败。
