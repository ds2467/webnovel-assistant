import { expect, it } from "vitest";
import {
  DIALOG_TOOLS, DIALOG_VISIBLE, ENABLED_TOOLS, RAIL_TOOLS, RELEASE_SCOPE,
  TOOL_TABS, TOOLS_VISIBLE, toolDetail, toolLabel,
} from "./scope";

const SWITCH_KEYS = Object.keys(RELEASE_SCOPE.tools).sort();
const TAB_KEYS = TOOL_TABS.map(([key]) => key);

it("test_子开关与页签定义一一对应_不存在永不可达项", () => {
  expect([...TAB_KEYS].sort()).toEqual(SWITCH_KEYS);
});

it("test_放开项_严格由开关派生且保持定义顺序", () => {
  expect(ENABLED_TOOLS).toEqual(TAB_KEYS.filter((key) => Boolean(RELEASE_SCOPE.tools[key])));
  expect(TOOLS_VISIBLE).toBe(ENABLED_TOOLS.length > 0);
});

it("test_入口文案_每个页签都有独立中文文案", () => {
  const labels = TAB_KEYS.map((key) => toolLabel(key));
  expect(new Set(labels).size).toBe(TAB_KEYS.length);
  expect(labels.every((label) => /[^\x00-\x7F]/.test(label))).toBe(true);
});

it("test_宿主划分_右栏与弹窗互补且互不重叠", () => {
  expect([...RAIL_TOOLS, ...DIALOG_TOOLS].sort()).toEqual([...ENABLED_TOOLS].sort());
  expect(RAIL_TOOLS.filter((key) => DIALOG_TOOLS.includes(key))).toEqual([]);
  expect(DIALOG_VISIBLE).toBe(DIALOG_TOOLS.length > 0);
  expect(TOOL_TABS.every(([, , , host]) => host === "rail" || host === "dialog")).toBe(true);
});

it("test_A组写作中五页签_检索续写审查去味与AI草稿并存于右栏", () => {
  // A 组 = 写作中（右栏助手槽）：检索、续写、审查、去味、AI 草稿。
  // 细纲已合并进左侧栏「大纲与章卡」弹窗，不再占用右栏页签。
  expect(RAIL_TOOLS).toEqual(["materials", "continue", "review", "deflavor", "draft"]);
  expect(DIALOG_TOOLS).not.toContain("draft");
  expect(DIALOG_TOOLS).not.toContain("continue");
  expect(DIALOG_TOOLS).not.toContain("review");
  expect(DIALOG_TOOLS).not.toContain("deflavor");
  expect(ENABLED_TOOLS).not.toContain("outline");
  expect(toolLabel("materials")).toBe("检索");
  expect(toolLabel("continue")).toBe("续写");
  expect(toolLabel("review")).toBe("审查");
  expect(toolLabel("deflavor")).toBe("去味");
  expect(toolLabel("draft")).toBe("AI 草稿");
});

it("test_B组复盘与质检_页签顺序与统一命名", () => {
  // P0-3 B 组顺序：摘要、伏笔、记忆、一致性、对比、审稿、章节体检、风格档案。
  expect(DIALOG_TOOLS).toEqual([
    "summaries", "foreshadows", "memory", "consistency",
    "comparison", "reviewnotes", "checkup", "style",
  ]);
  expect(DIALOG_TOOLS.map(toolLabel)).toEqual([
    "摘要", "伏笔", "记忆", "一致性", "对比", "审稿", "章节体检", "风格档案",
  ]);
  expect(toolDetail("consistency")).toContain("一致性");
  expect(toolDetail("checkup")).toContain("自检");
  expect(toolDetail("materials")).toContain("检索");
});
