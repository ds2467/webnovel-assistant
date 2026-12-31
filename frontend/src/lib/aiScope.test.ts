import { expect, it } from "vitest";
import { CHAPTER_STATUSES, type ChapterStatus } from "../types";
import { aiScopeLine, AI_SCOPE_NOTE, CHAPTER_STATUS_HINTS } from "./aiScope";

it("test_AI纳入范围说明_四种状态全部有提示且如实说明当前不过滤", () => {
  // P1-6：后端暂不按状态过滤，说明文案必须如实告知「全部纳入」。
  expect(AI_SCOPE_NOTE).toContain("四种章节状态都会进入");
  expect(aiScopeLine()).toContain("全部纳入");
  for (const target of ["检索", "摘要", "记忆", "一致性", "续写"]) {
    expect(aiScopeLine()).toContain(target);
  }
  for (const status of CHAPTER_STATUSES as readonly ChapterStatus[]) {
    expect(CHAPTER_STATUS_HINTS[status]).toContain("AI 上下文");
  }
});
