import { expect, it } from "vitest";
import {
  appendQuoteToInstruction, clipQuote, computeAnnotationDots, locateQuote,
  paragraphNumberAt, paragraphRangeText, quotePreview, quoteSourceLabel,
} from "./annotation";
import type { ReviewNote } from "../types";

it("test_批注点_同一摘录按出现次序定位且重叠时错开", () => {
  const repeated = "她笑了。\n她走了。\n她笑了。";
  const notes = [
    note({ id: "n-1", quote: "她笑了。" }),
    note({ id: "n-2", quote: "她笑了。" }),
  ];
  const offsets: number[] = [];
  const dots = computeAnnotationDots(repeated, notes, (offset) => {
    offsets.push(offset);
    return 100;
  });
  // 第二条批注落在第二次出现处，而不是与第一条完全重叠。
  expect(offsets).toEqual([0, repeated.indexOf("她笑了。", 1)]);
  expect(dots.map((dot) => dot.noteId)).toEqual(["n-1", "n-2"]);

  const single = computeAnnotationDots("她笑了。", notes, () => 100);
  expect(single).toHaveLength(2);
  expect(single[1].top).toBeGreaterThan(single[0].top);
});

const body = "第一段。\n第二段文字。\n第三段。\n第四段文字。";

const note = (over: Partial<ReviewNote>): ReviewNote => ({
  id: "n-1", chapterId: "c-1", author: "", quote: "第二段文字。", body: "节奏偏慢",
  status: "open", createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:00:00Z",
  ...over,
});

it("test_段落定位_起止段落范围", () => {
  expect(paragraphNumberAt(body, 0)).toBe(1);
  expect(paragraphNumberAt(body, body.indexOf("第二段"))).toBe(2);
  expect(paragraphRangeText(body, 0, 4)).toBe("第 1 段");
  const start = body.indexOf("第二段");
  const end = body.indexOf("第三段。") + 4;
  expect(paragraphRangeText(body, start, end)).toBe("第 2–3 段");
});

it("test_引用来源标注_章节与段落范围", () => {
  const start = body.indexOf("第二段");
  const end = start + "第二段文字。".length;
  expect(quoteSourceLabel(3, "雨夜", body, start, end)).toBe("第 3 章 雨夜 · 第 2 段");
  expect(quoteSourceLabel(undefined, "雨夜", body, 0, 4)).toBe("雨夜 · 第 1 段");
});

it("test_引用裁剪_按后端上限截断", () => {
  expect(clipQuote("  短句  ")).toBe("短句");
  const long = "字".repeat(1200);
  const clipped = clipQuote(long, 1000);
  expect(clipped.length).toBe(1000);
  expect(clipped.endsWith("…")).toBe(true);
});

it("test_引用拼进生成要求_保留原要求并附来源", () => {
  expect(appendQuoteToInstruction("", { source: "第 2 章 雨夜 · 第 1 段", text: "选段" }))
    .toBe("【引用 第 2 章 雨夜 · 第 1 段】选段");
  expect(appendQuoteToInstruction("收住情绪", { source: "第 2 章 · 第 1 段", text: "选段" }))
    .toBe("收住情绪\n\n【引用 第 2 章 · 第 1 段】选段");
  expect(appendQuoteToInstruction("收住情绪", null)).toBe("收住情绪");
});

it("test_批注定位_摘录查找与边缘点计算", () => {
  expect(locateQuote(body, "第三段")).toBe(body.indexOf("第三段"));
  expect(locateQuote(body, "不存在的句子")).toBe(-1);
  const dots = computeAnnotationDots(body, [
    note({ id: "n-1" }),
    note({ id: "n-2", quote: "已改掉的句子" }),
    note({ id: "n-3", status: "resolved" }),
    note({ id: "n-4", quote: "第四段文字。" }),
  ], (offset) => offset * 2);
  expect(dots.map((dot) => dot.noteId)).toEqual(["n-1", "n-4"]);
  expect(dots[0].top).toBe(body.indexOf("第二段") * 2);
  // 布局不可用（measure 返回 null）时跳过，不产生错误定位。
  expect(computeAnnotationDots(body, [note({})], () => null)).toEqual([]);
});

it("test_摘录预览_压缩空白并截断", () => {
  expect(quotePreview("  第一行\n第二行  ")).toBe("第一行 第二行");
  expect(quotePreview("字".repeat(100), 10).length).toBe(10);
});
