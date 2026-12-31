import type { ChapterStatus } from "../types";

/**
 * P1-6：把「章节状态 → AI 输入范围」显性化。
 *
 * 诚实边界：后端（检索 / 摘要 / 记忆 / 一致性 / 续写上下文）目前
 * 不按章节状态过滤输入——四种状态都会进入 AI 上下文。这里先如实
 * 明示规则，待后端补齐按状态的索引/抽取范围逻辑后，只需更新本文件
 * 的说明与 `aiScopeTargetsFor`，UI 会自动跟随。
 */

export const AI_SCOPE_TARGETS = ["检索", "摘要", "记忆", "一致性", "续写"] as const;

export const AI_SCOPE_NOTE =
  "目前四种章节状态都会进入 AI 上下文；状态用于整理与筛选，不改变 AI 读取范围。";

export const CHAPTER_STATUS_HINTS: Record<ChapterStatus, string> = {
  "草稿": "仍在打磨的章节，内容会进入 AI 上下文（检索 · 摘要 · 记忆 · 一致性 · 续写）",
  "修改中": "正在修订的章节，内容会进入 AI 上下文（检索 · 摘要 · 记忆 · 一致性 · 续写）",
  "定稿": "已定稿章节，内容会进入 AI 上下文（检索 · 摘要 · 记忆 · 一致性 · 续写）",
  "已发布": "已发布章节，内容会进入 AI 上下文（检索 · 摘要 · 记忆 · 一致性 · 续写）",
};

/** 编辑器标题旁的一行说明：当前纳入的 AI 目标。 */
export function aiScopeLine(): string {
  return `AI 上下文 · ${AI_SCOPE_TARGETS.join(" · ")}：全部纳入`;
}
