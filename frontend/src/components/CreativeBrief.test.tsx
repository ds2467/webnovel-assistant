import { useState } from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import {
  CreativeBriefPanel, EMPTY_CREATIVE_BRIEF, briefReferenceSelection, briefToPayload,
  type CreativeBriefValue,
} from "./CreativeBriefPanel";
import { parseOutlineCandidate } from "./OutlineGenerator";

describe("creative brief payload", () => {
  it("keeps backward-compatible instruction-only payloads and omits empty extras", () => {
    expect(briefToPayload({ ...EMPTY_CREATIVE_BRIEF, instruction: "  写快一点  " }))
      .toEqual({ instruction: "写快一点" });
  });

  it("serializes structured fields and selected knowledge cards", () => {
    const payload = briefToPayload({
      ...EMPTY_CREATIVE_BRIEF,
      instruction: "",
      templateTitle: "规则怪谈模板",
      templateContent: "先列规则",
      genre: "悬疑",
      style: "克制",
      premise: "雾港",
      coreDirective1: "三章内反转",
      coreDirective2: "每卷揭一条规则",
      extraNotes: "不要全知视角",
      knowledgeCardIds: ["card-1"],
    });
    expect(payload).toMatchObject({
      genre: "悬疑",
      templateTitle: "规则怪谈模板",
      coreDirective1: "三章内反转",
      knowledgeCardIds: ["card-1"],
    });
    expect(payload.instruction).toBe("");
  });

  it("serializes memo and setting-entry selection, omitting untouched defaults", () => {
    expect(briefToPayload(EMPTY_CREATIVE_BRIEF)).toEqual({ instruction: "" });
    expect(briefReferenceSelection(EMPTY_CREATIVE_BRIEF)).toBeUndefined();

    const brief = {
      ...EMPTY_CREATIVE_BRIEF,
      includeMemo: false,
      referenceEntryIds: ["s-char-1"],
    };
    expect(briefToPayload(brief)).toMatchObject({
      includeMemo: false,
      referenceEntryIds: ["s-char-1"],
    });
    expect(briefReferenceSelection(brief)).toEqual({
      includeMemo: false,
      referenceEntryIds: ["s-char-1"],
    });
    expect(briefToPayload({ ...EMPTY_CREATIVE_BRIEF, referenceEntryIds: [] }))
      .toMatchObject({ referenceEntryIds: [] });
  });
});

describe("parseOutlineCandidate", () => {
  it("parses volumes and chapters with summaries", () => {
    const outline = parseOutlineCandidate(
      "### 第一卷 雾起：主角得到怀表\n第1章 停摆：怀表第一次倒转\n第2章 追猎\n第二卷 潮落\n第3章 真相：身份暴露",
    );
    expect(outline).not.toBeNull();
    expect(outline?.volumes).toHaveLength(2);
    expect(outline?.volumes[0].title).toBe("雾起");
    expect(outline?.volumes[0].summary).toBe("主角得到怀表");
    expect(outline?.volumes[0].chapters).toEqual([
      { title: "停摆", summary: "怀表第一次倒转" },
      { title: "追猎", summary: "" },
    ]);
    expect(outline?.volumes[1].title).toBe("潮落");
    expect(outline?.volumes[1].chapters[0]).toEqual({ title: "真相", summary: "身份暴露" });
  });

  it("creates a default volume when chapters appear without a volume heading", () => {
    const outline = parseOutlineCandidate("第1章 雨夜：主角醒来\n第2章 追踪");
    expect(outline?.volumes).toHaveLength(1);
    expect(outline?.volumes[0].chapters).toHaveLength(2);
  });

  it("returns null for unstructured prose", () => {
    expect(parseOutlineCandidate("这是一个关于怀表和雾港的故事，没有章节结构。")).toBeNull();
  });
});

describe("CreativeBriefPanel memo and entry selectors", () => {
  it("loads project memo + term/character cards and toggles explicit selection", async () => {
    const api = {
      listPrompts: vi.fn().mockResolvedValue([]),
      listKnowledgeCards: vi.fn().mockResolvedValue([]),
      getMemo: vi.fn().mockResolvedValue({ content: "第三章前别暴露女主", sourceHash: "m" }),
      getBible: vi.fn().mockResolvedValue({
        sourceHash: "b",
        entries: [
          { id: "s-lore", type: "worldview", name: "雾港", aliases: [], fields: {}, refs: [], body: "终年大雾" },
          { id: "s-char", type: "character", name: "沈砚", aliases: [], fields: {}, refs: [], body: "冷静捕快" },
        ],
      }),
    } as unknown as WorkbenchApi;
    let latest: CreativeBriefValue = EMPTY_CREATIVE_BRIEF;
    function Harness() {
      const [value, setValue] = useState(EMPTY_CREATIVE_BRIEF);
      return (
        <CreativeBriefPanel
          api={api}
          value={value}
          onChange={(next) => { latest = next; setValue(next); }}
          instructionAria="测试要求"
          projectId="p-1"
        />
      );
    }
    render(<Harness />);
    const memo = await screen.findByLabelText("关联备忘录") as HTMLInputElement;
    await waitFor(() => expect(memo.disabled).toBe(false));
    expect(memo.checked).toBe(true);
    await userEvent.click(memo);
    expect(latest.includeMemo).toBe(false);

    await waitFor(() => (
      expect(screen.getByRole("button", { name: "选择词条卡（2）" })).toBeInTheDocument()
    ));
    await userEvent.click(screen.getByRole("button", { name: "选择词条卡（2）" }));
    expect(screen.getByLabelText("关联词条卡 雾港")).toBeChecked();
    expect(screen.getByLabelText("关联角色卡 沈砚")).toBeChecked();
    await userEvent.click(screen.getByLabelText("关联角色卡 沈砚"));
    expect(latest.referenceEntryIds).toEqual(["s-lore"]);
    await userEvent.click(screen.getByRole("button", { name: "清空" }));
    expect(latest.referenceEntryIds).toEqual([]);
  });
});