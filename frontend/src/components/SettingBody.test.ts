import { describe, expect, it } from "vitest";
import { cleanInline, parseSettingBody, settingBodyPreview } from "./SettingBody";

describe("设定正文轻量排版解析", () => {
  it("解析标题、表格、列表、引用区块与代码块", () => {
    const blocks = parseSettingBody([
      "### 核心",
      "",
      "| 项 | 内容 |",
      "|---|---|",
      "| 定位 | **落难少主** |",
      "",
      "- 记仇，**嘴硬心软**",
      "- 随身携带断剑",
      "  （含旧部信物）",
      "",
      "> 待补：中后期成长弧线",
      "> | 阶段 | 说明 |",
      "> |---|---|",
      "> | 前期 | 蛰伏 |",
      "",
      "```",
      "第一行",
      "第二行",
      "```",
      "",
      "结尾段落",
    ].join("\n"));

    expect(blocks[0]).toEqual({ kind: "heading", level: 3, text: "核心" });
    expect(blocks[1]).toEqual({
      kind: "table",
      header: ["项", "内容"],
      rows: [["定位", "落难少主"]],
    });
    expect(blocks[2]).toEqual({
      kind: "list",
      ordered: false,
      items: ["记仇，嘴硬心软", "随身携带断剑（含旧部信物）"],
    });
    expect(blocks[3].kind).toBe("quote");
    const quoted = parseSettingBody((blocks[3] as { kind: "quote"; source: string }).source);
    expect(quoted[0]).toEqual({ kind: "paragraph", text: "待补：中后期成长弧线" });
    expect(quoted[1]).toEqual({
      kind: "table",
      header: ["阶段", "说明"],
      rows: [["前期", "蛰伏"]],
    });
    expect(blocks[4]).toEqual({ kind: "pre", lines: ["第一行", "第二行"] });
    expect(blocks[5]).toEqual({ kind: "paragraph", text: "结尾段落" });
  });

  it("合并被硬换行拆开的段落，并清理分隔线", () => {
    const blocks = parseSettingBody("第一句，\n第二句。\n\n---\n\nEnglish line\ncontinues");
    expect(blocks).toEqual([
      { kind: "paragraph", text: "第一句，第二句。" },
      { kind: "paragraph", text: "English line continues" },
    ]);
  });

  it("清理行内 markdown 标记并生成单行摘要", () => {
    expect(cleanInline("**重点** 和 `code` 与 [链接](http://a.b)")).toBe("重点 和 code 与 链接");
    const preview = settingBodyPreview("### 标题\n\n| 项 | 内容 |\n|---|---|\n| 定位 | 少主 |", 100);
    expect(preview).toBe("标题 项 内容 定位 少主");
    expect(settingBodyPreview("一二三四五六七八九十", 4)).toBe("一二三四…");
  });
});