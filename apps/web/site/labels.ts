import type { Direction, Tier } from "@papers/press";

export const TIER_NAME: Record<Tier, string> = { featured: "Featured", interested: "Interested", related: "Related", out: "Dropped" };

export const DIRECTION_NAME: Record<Direction, string> = {
  model: "模型",
  efficiency: "效率",
  behavior: "行为与评测",
  agent: "Agent",
  retrieval: "检索与推荐",
  safety: "安全",
  other: "其他",
};

export const DROP_GROUP_NAME = {
  field: "对象不是大模型或检索推荐",
  audience: "成果给别的行业或学科用",
  genre: "观点和愿景文章",
  direction: "不在关注的方向里",
  generality: "离开所用的任务就没有意义",
  undecided: "下不了结论",
  feedback: "按反馈移出",
} as const;

export type DropGroup = keyof typeof DROP_GROUP_NAME;

export const STEP_NAME = { abstract: "摘要筛掉", main_text: "正文筛掉" } as const;

export const WEEK = "日一二三四五六";
