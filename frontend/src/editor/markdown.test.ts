import { describe, expect, it } from "vitest";
import { parseInline, parseMarkdown } from "./markdown";

describe("inline markdown", () => {
  it("tokenizes strong, em, code and strikethrough", () => {
    expect(parseInline("这是**重点**和*斜体*以及`代码`和~~删除~~。")).toEqual([
      { type: "text", text: "这是" },
      { type: "strong", text: "重点" },
      { type: "text", text: "和" },
      { type: "em", text: "斜体" },
      { type: "text", text: "以及" },
      { type: "code", text: "代码" },
      { type: "text", text: "和" },
      { type: "del", text: "删除" },
      { type: "text", text: "。" },
    ]);
    expect(parseInline("`**x**`")).toEqual([{ type: "code", text: "**x**" }]);
    expect(parseInline("__粗__ 与 _斜_")).toEqual([
      { type: "strong", text: "粗" },
      { type: "text", text: " 与 " },
      { type: "em", text: "斜" },
    ]);
  });

  it("keeps unmatched markers as literal text", () => {
    expect(parseInline("**未闭合")).toEqual([{ type: "text", text: "**未闭合" }]);
    expect(parseInline("")).toEqual([]);
  });
});

describe("block markdown", () => {
  it("parses headings, paragraphs, lists, quotes, code fences and rules", () => {
    const source = [
      "# 雨夜",
      "",
      "第一段 **加粗**",
      "第二段",
      "- 线索一",
      "- 线索二",
      "1. 一步",
      "2. 两步",
      "> 引用一",
      "> 引用二",
      "```js",
      "const a = 1;",
      "<tag>",
      "```",
      "---",
    ].join("\n");
    expect(parseMarkdown(source)).toEqual([
      { kind: "heading", level: 1, text: "雨夜" },
      { kind: "paragraph", text: "第一段 **加粗**" },
      { kind: "paragraph", text: "第二段" },
      { kind: "list", ordered: false, items: ["线索一", "线索二"] },
      { kind: "list", ordered: true, items: ["一步", "两步"] },
      { kind: "quote", text: "引用一\n引用二" },
      { kind: "code", lang: "js", text: "const a = 1;\n<tag>" },
      { kind: "rule" },
    ]);
  });

  it("handles empty input, unclosed fences and heading depth", () => {
    expect(parseMarkdown("")).toEqual([]);
    expect(parseMarkdown("###### 深标题\n#### 四级")).toEqual([
      { kind: "heading", level: 6, text: "深标题" },
      { kind: "heading", level: 4, text: "四级" },
    ]);
    expect(parseMarkdown("```\n未闭合代码")).toEqual([
      { kind: "code", lang: "", text: "未闭合代码" },
    ]);
    expect(parseMarkdown("纯文本一行\n纯文本二行")).toEqual([
      { kind: "paragraph", text: "纯文本一行" },
      { kind: "paragraph", text: "纯文本二行" },
    ]);
  });
});
