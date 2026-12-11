export const meta = {
  name: 'papers-recall',
  description: '摘要阶段：每份论文一个 subagent，只凭 guideline.md 逐篇判断',
  phases: [{ title: '判断', detail: '每份论文一个 subagent，互不通信' }],
}

const { workdir, chunks, model, only, extra } = args || {}
if (typeof workdir !== 'string' || !workdir.startsWith('/')) throw new Error('args.workdir 必须是绝对路径')
if (!Number.isInteger(chunks) || chunks < 1) throw new Error('args.chunks 必须是正整数')
if (!['sonnet', 'opus', 'haiku'].includes(model)) throw new Error('args.model 必须是 sonnet、opus 或 haiku')
const everyChunk = Array.from({ length: chunks }, (_, index) => index + 1)
if (only !== undefined && !(Array.isArray(only) && only.length && only.every((number) => everyChunk.includes(number)))) {
  throw new Error('args.only 必须是份号的非空数组')
}

if (extra !== undefined && (typeof extra !== 'string' || !extra.trim())) throw new Error('args.extra 必须是非空字符串')
const extraRequest = extra ? `\n\n用户对这一次的额外要求：${extra}\n它和 guideline.md 冲突时，以这条要求为准；它没有提到的地方，仍然按 guideline.md 判断。` : ''

const taskFor = (number) => `目录 ${workdir}/ 里有一份标准文档 guideline.md 和一份论文文件 papers_${number}.jsonl（每行一篇，含 id、title、authors、cats、comments、abstract）。

任务：完整读 guideline.md，然后严格只依据它，对 papers_${number}.jsonl 里的每一篇论文做判断。不要读这个目录之外的任何文件，不要上网查，不要写脚本用关键词批量判断，每篇都要亲自读摘要后判断。

输出：写入同目录的 judged_${number}.jsonl，每篇一行 JSON，顺序与输入一致，字段和取值按 guideline.md「判断什么」一节：
- id：原样
- interest："want"（想看）/ "unsure"（待定）/ "no"（不想看）
- reason：想看时为 null；不想看时填 "unrelated"（不相关）/ "narrow"（不够通用）/ "weak"（贡献弱）；待定时填 "conflict"（两条规则冲突）/ "uncovered"（没有方向能装下）/ "target"（看不出对象是否在范围内）/ "impact"（看不出有没有启示）/ "generality"（看不出是否通用）/ "substance"（看不出有没有实质）
- direction："模型" / "效率" / "行为与评测" / "Agent" / "生成" / "检索与推荐" / "旁支" 之一，没有则为 null
- summary_draft：一句中文，只说这篇论文具体在做什么，不带判断。每篇单独写，不想看的论文也一样，不要多篇共用同一句话
- why：一句中文，说明为什么是这个结论。待定是因为两条规则冲突时，写明夹在哪几样之间

完成后自检：行数与输入相同、id 一一对应且无重复、取值合法。最后向我报告：三种 interest 的数量，以及你在使用这份文档时遇到的模糊、冲突或缺失之处（只说文档本身的问题，简明列出，最多 6 条，按影响大小排序）。${extraRequest}`

phase('判断')
const numbers = only || everyChunk
const reports = await parallel(
  numbers.map((number) => () => agent(taskFor(number), { model, label: `第 ${number} 份`, phase: '判断' })),
)
const unfinished = numbers.filter((_, index) => !reports[index])
if (unfinished.length) log(`没有完成的份：${unfinished.join('、')}`)
return { model, unfinished, reports: numbers.map((number, index) => ({ chunk: number, report: reports[index] })) }
