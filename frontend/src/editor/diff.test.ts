import { describe, expect, it } from "vitest";
import { createTextOperation, toProvenanceOperation } from "./diff";

describe("createTextOperation", () => {
  it("test_emoji替换_返回Unicode码点区间", () => {
    expect(createTextOperation("甲😀乙", "甲😃乙")).toEqual({
      start: 1,
      end: 2,
      text: "😃",
    });
  });

  it("test_中文插入_保留共同前后缀", () => {
    expect(createTextOperation("雨夜来信", "雨夜突起来信")).toEqual({
      start: 2,
      end: 2,
      text: "突起",
    });
  });

  it("test_换行规范化_不提交仅换行差异", () => {
    expect(createTextOperation("第一行\r\n第二行", "第一行\n第二行")).toBeNull();
  });

  it("test_来源操作_使用替换文本码点长度", () => {
    expect(toProvenanceOperation({ start: 2, end: 4, text: "新😀" })).toEqual({
      origin: "human",
      start: 2,
      end: 4,
      newEnd: 4,
    });
  });
});
