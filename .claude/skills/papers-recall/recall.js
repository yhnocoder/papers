export const meta = {
  name: 'papers-recall',
  description: 'Recall 阶段：每份论文一个 subagent，只凭 guideline.md 逐篇判断',
  phases: [{ title: '判断', detail: '每份论文一个 subagent，互不通信' }],
}

const { workdir, chunks, model, check, extra } = args || {}
const isAbsolutePath = (value) => typeof value === 'string' && value.startsWith('/')
if (!isAbsolutePath(workdir)) throw new Error('args.workdir 必须是绝对路径')
if (!(Array.isArray(chunks) && chunks.length && chunks.every(isAbsolutePath))) throw new Error('args.chunks 必须是绝对路径的非空数组')
if (!['sonnet', 'opus', 'haiku'].includes(model)) throw new Error('args.model 必须是 sonnet、opus 或 haiku')
if (typeof check !== 'string' || !check.trim()) throw new Error('args.check 必须是检查命令')
if (extra !== undefined && (typeof extra !== 'string' || !extra.trim())) throw new Error('args.extra 必须是非空字符串')

const extraRequest = extra ? `\n\n用户对这一次的额外要求：${extra}\n它和 guideline.md 冲突时，以这条要求为准；它没有提到的地方，仍然按 guideline.md 判断。` : ''

const taskFor = (chunk) => `目录 ${chunk}/pages/ 里按顺序分页放着要判断的论文，每篇有 id、标题、作者、分类、comment 和完整的摘要；${chunk}/papers.jsonl 是同样的论文，只用来核对 id 和顺序。判断标准是 ${workdir}/guideline.md，每一行输出的格式定义在 ${workdir}/schema.py。

任务：完整读 guideline.md 和 schema.py，再用 Read 按顺序读完 pages/ 里的每一页，然后严格只依据 guideline.md，对每一篇论文做判断。每篇的摘要都要完整读，不要截断，也不要改用脚本打印摘要的一部分。除了这些文件和你自己的输出，不要读别的文件，不要上网查，不要写脚本用关键词批量判断，每篇都要亲自读摘要后判断。

输出：写入 ${chunk}/judged.jsonl，每篇一行 JSON，顺序与 papers.jsonl 一致。summary_draft 每篇单独写，不想看的论文也一样，不要多篇共用同一句话。

写完后运行下面的命令，它会列出不合格的行：

${check} ${chunk}

只处理它列出的问题：改不合格的行，补上缺少的论文，删掉多余或重复的行，按 papers.jsonl 的顺序排好；其余的行不要动。然后再运行，直到它输出「合格」。如果 judged.jsonl 已经存在，直接从这条命令开始，不要重判合格的行。

最后向我报告四种 interest 各自的数量。${extraRequest}`

phase('判断')
const reports = await parallel(
  chunks.map((chunk) => () => agent(taskFor(chunk), { model, label: chunk.split('/').pop(), phase: '判断' })),
)
const unfinished = chunks.filter((_, index) => !reports[index])
if (unfinished.length) log(`没有完成的份：${unfinished.join('、')}`)
return { model, unfinished, reports: chunks.map((chunk, index) => ({ chunk, report: reports[index] })) }
