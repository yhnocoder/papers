# 过程记录：2612.16829

## 提纲

最重要的一件事：在编程 Agent 的 RLVR 里，加一个「只在单元测试通过时才发放」的 rubric 奖励，可以在不掉 pass@1 的前提下明显改善补丁和工作流程的质量；而且每个维度一句手写的通用标准，在同分布上就和逐题生成、验证的细则差不多。花更多力气写细则，只在补丁维度、换语言换环境时更有用。

讲述顺序：
1. 问题：单测只看功能对错，Agent 留草稿文件、改测试、补丁膨胀、不验证；outcome-only RL 甚至让验证习惯变差。现有 rubric 工作各用一种构造方式，不知道要花多少力气。
2. 做法：奖励公式（correctness gating）；三档 rubric（通用、对照参考轨迹、逐题生成+两步验证）；两类维度（补丁 Hyg/Disc，过程 Verif/PScope）；strict vs average 聚合；模型、数据、judge；评测以无模型启发式为主。
3. 结果：pass@1 不降；补丁维度通用即够；strict 比 average 好及原因；OOD 上高投入更好；过程维度通用最好；成本。
4. judge exploitation 审计：Patch-Task 平均聚合的反例、过程类 run 嘴上说验证更多、Terminal-Bench 宣称成功变多；Kimi K3 交叉评分。
5. 保留意见：Correctness 选在 step 60 而 rubric run 多在 80–100、checkpoint 选择用了 rubric 分；Hyg 增益大半是补丁变小；Proc-Pair pass@1 在表 16 被标显著下降而正文说都在 CI 内；成本数字正文 15% vs 表 12 的 1.4×；补丁类 run 也提升了「检查调用改动代码」，过程 rubric 的独占性打折；Proc-Task 补丁质量变差；单模型单规模；独立 judge 只评三个 checkpoint；启发式未经人工校验。
6. 对读者含义。

删掉的次要事：Table 13 维度选择细节（只一句带过）、Table 14 额外维度、seed 方差细节（一句）、各种第二梯队启发式、Qwen/Laguna 对照。

## 选图

- Fig 1（rubrics-fig1.png）：上半部分给出问题的三个现象和数字（5%、54%、30%、35%），下半部分是三档 rubric 流程，配问题+做法段。亲眼看过。
- Fig 3（patch_heuristics.svg）：补丁启发式，Verified 和 Multilingual 两行，配补丁结果段。渲染看过。
- Fig 4（process_heuristics.svg）：过程启发式，配过程结果段。渲染看过。
- Fig 5（terminal_bench_heuristics.svg）：Terminal-Bench OOD，配泛化段。渲染看过。
- Fig 2（selection_scores.svg）不用：只是 checkpoint 选择，信息量小；看过。

## 数字出处（核对后）

- North Mini Code，30B 总参、3B 激活 MoE：paper.md:194
- SWE-agent，300 轮、128k、2 小时：paper.md:195
- 436 个 Scale-SWE 任务，pass rate 严格在 0–100% 之间：paper.md:200-202
- 学习率 5e-6、100 步：paper.md:207-209
- α=0.6，β=0.4：paper.md:208
- judge DeepSeek-V4-Flash，最多 30 轮工具调用：paper.md:213
- GLM-5.2 参考，Verified 90%：paper.md:214；appendix Table 16 Resolved 90.0
- 无门控预实验：80 步内正确率下降、episode 长度减半：paper.md:119 脚注
- 验证器删掉 9–28%：paper.md:162；Hyg 9%、Disc 24%：appendix.md:67-68
- pybids 例子与被删的两条：appendix.md:42-60
- 通用 rubric 每维单条标准：paper.md:144；appendix.md:20
- pairwise 选参考 agent 最短通过轨迹，匿名随机顺序：paper.md:156
- Patch-Uni 用 strict 聚合，Patch-Pair 用 average：appendix.md:155,164-166
- pass@1 SFT 54→Correctness 62（Verified），38→48（Multilingual）：paper.md:265
- Terminal-Bench 22–29%：paper.md:267
- Verified 草稿文件 29.5→9.1/5.9/5.4：appendix Table 16（appendix.md:322）
- 改测试文件 35.0→9.8/7.7/5.4：appendix.md:328
- 备份文件 11.0→0.8/0.1/0.0：appendix.md:327
- 中位新增行数比 gold +155(SFT)、+8(Correctness)→+0：paper.md:271
- 留出 rubric 分 Hyg 0.93 vs 0.94，Disc 0.97 vs 0.98：paper.md:275；Table 3
- Patch-Task 平均聚合：草稿 21%（20.6），改测试 28%（27.5）：paper.md:279；appendix.md:322,328
- 训练质量奖励 Patch-Task 0.82→0.92，strict 0.40→0.77：Table 4（paper.md:332-333）
- Multilingual：改测试 23%/21% vs Patch-Uni 33%；新增行数 +36(Correctness)、+25(Patch-Uni)→+7、+5：paper.md:290
- Terminal-Bench Patch-Task–strict 草稿 8% vs 18%，写文件 2.5 vs 3.5，强杀进程 7% vs 13%：paper.md:291
- 检查调用改动代码 SFT 63%→Correctness 46%（63.3→46.5），未验证就宣称成功 1%→5%（1.4→5.1）：paper.md:313；appendix.md:387,417
- Proc-Uni 69.8、Proc-Pair 69.6、Proc-Task 64.2：Table 4（paper.md:334-336）
- Multilingual 24%→46%：paper.md:314
- Verif 留出分 0.78 vs 0.66、0.62：paper.md:315
- 补丁类 run 的同一指标：Patch-Task–strict 64.9，Patch-Task 68.8：appendix.md:387
- Proc-Task 草稿 36.1%、改测试 46.0%：appendix.md:322,328
- 成本：judge 轮数 10 vs 13；正文 15%、2×、3×：paper.md:319；Table 12 1.4×/2.0×/3.3×、过程 2.0–2.5×：appendix.md:204-210
- 离线：每题中位 6 次 agent 调用、93 轮、1.0M prompt token、33k 生成 token：appendix.md:212
- 过程 run 验证用词 +0.52 到 +1.76 SD：paper.md:342
- Terminal-Bench 未解出却宣称成功最高 45.2% vs 28.8%：paper.md:342
- Kimi K3 Spearman：Hyg 0.89→0.95（Patch-Task–strict），PScope 0.86→0.91（Proc-Task）：paper.md:354
- 补丁大小对齐后 Hyg +0.117→+0.022，Disc +0.088→+0.075：appendix.md:247-248
- Correctness 选 step 60，rubric run 60–100：appendix Table 10（appendix.md:163-170）；选择分含 rubric 分：paper.md:247
- Proc-Pair pass@1 58.9∗：appendix.md:309；正文「都在 CI 内」：paper.md:266
- 第二个 seed 差异小于档位差异：appendix.md:176
- 局限：同一 judge 产生训练奖励和留出分，独立 judge 只评三个 checkpoint，启发式靠文件名：paper.md:386-387；未经人工校验：appendix.md:266

## 修订记录

1. 改前「也就是 ==correctness gating==（[[correctness-gating]]）」；改后「也就是 [[correctness-gating|correctness gating]]」。依据：同一个词重复标记，术语标记已足够。
2. 改前「值得一提的是，Verified 的提示词里本来就要求改动最小、别动测试，……」；改后「这些要求其实 Verified 的提示词里本来就写了：改动要小，别动测试。……」。依据：taste.md 不用垫词起句，改为写出与上文（这些质量要求）的关系。
3. 改前「需要注意的是，通用档在论文里也是 strict 聚合……」；改后「上一段『通用档就够』的结论也依赖 strict：……」。依据：同上，并写出它为什么出现在这里（限定上一段结论）。出处 appendix.md:164-166。
4. 图注改前「过程 rubric run 普遍偏高，对照档（青绿）最高」；改后「过程对照档（青绿）最高，达 45.2%」。依据：再看图，Proc-Uni、Proc-Task 约 33–35%，补丁逐题档也有约 36–38%，「过程 run 普遍偏高」说满了。
5. 改前「每次判分平均 10 轮」；改后「中位数是 10 轮」。依据：Table 12 是 median（appendix.md:198）。
6. 改前「两个裁判的 Spearman 相关在训练后没有下降」；改后「仍然很高，有的还升了」，并补上推理和第一人称质疑。依据：Patch-Task–strict 的 Disc 从 0.94 到 0.92 有小幅下降（paper.md:350-351），「没有下降」与原文不符；原文是 remain high or increase。
7. 改前「所以主要评测指标……」；改后「因此……」。依据：前一句已用「因为」，避免同类关联词口头禅（小改）。
8. 改前「裁判会不会被钻空子，论文专门做了审计。」；改后「奖励来自裁判，策略就可能钻裁判的空子，论文为此拿训练奖励和无模型启发式对照。」依据：原句「专门做了审计」是任何论文都适用的空话，换成具体做法。
9. 改前「没人比过多花的力气换来了什么」；改后「没有比较过……」。依据：原文说的是 previous works do not examine，「没人」说满了。
10. 改前「三档写法按训练前要投入的力气排序。」；改后加「下文分别叫通用档、对照档和逐题档。」依据：后文反复用这三个简称，第一次出现要交代。

## 再核对（note.md）

逐个数字重新对过上面的出处表，均与原文一致。其中：「各档的 pass@1 都和它在置信区间内」是论文正文的说法（paper.md:266），保留意见第三条写明附录表 16 的 58.9∗ 与之矛盾；「每步时间加 15%、2 倍、3 倍」标明是「正文说」，保留意见第四条给出表 12 的 1.4×、3.3×。Multilingual「24% 升到 46%」来自正文 paper.md:314，图 4 中 Correctness 约 24、Proc-Uni/Proc-Pair 约 46，SFT 约 42，「超过 SFT」成立。

11. 改前「大多数 rubric run 选在第 80 或 100 步，比较里混进了训练步数」；改后「7 个 rubric run 里有 6 个选在第 80 或 100 步，我认为比较里因此混进了训练步数」。依据：数字具体化（appendix.md:163-170，只有 Patch-Pair 选在 60 步），且这是写稿人的推断，用第一人称标明。
