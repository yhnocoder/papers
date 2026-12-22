# papers

开始工作前读取仓库根目录的 [CLAUDE.md](CLAUDE.md)。它是两端共用的项目说明，项目流程、决策分工、开发、测试和文风规则都适用于 Codex 和子任务。

仅在用户显式调用 `$dev-lead` 后，主会话才按 [.agents/skills/dev-lead/SKILL.md](.agents/skills/dev-lead/SKILL.md) 协作。启用期间按该文件的分工委派任务，为独立子任务按表选择模型和推理强度。子任务只执行收到的委派，不接管主会话。
