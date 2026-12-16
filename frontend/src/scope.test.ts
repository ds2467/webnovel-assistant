import { expect, it } from "vitest";
import {
  DIALOG_TOOLS, DIALOG_VISIBLE, ENABLED_TOOLS, RAIL_TOOLS, RELEASE_SCOPE,
  TOOL_TABS, TOOLS_VISIBLE, toolLabel,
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

it("test_助手槽六页签_查续写审查细纲去味与AI助手并存于右栏", () => {
  // 规划硬约束：右栏 = AI 主场。「查」「续写」「审查」「细纲」「去味」「AI 助手」六页签并存，
  // 草稿与 AI 动作不进「数据与回看」弹窗，兑现“打字不弹窗、AI 建议一律进右栏”。
  expect(RAIL_TOOLS).toEqual(["materials", "continue", "review", "outline", "deflavor", "draft"]);
  expect(DIALOG_TOOLS).not.toContain("draft");
  expect(DIALOG_TOOLS).not.toContain("continue");
  expect(DIALOG_TOOLS).not.toContain("review");
  expect(DIALOG_TOOLS).not.toContain("outline");
  expect(DIALOG_TOOLS).not.toContain("deflavor");
  expect(toolLabel("materials")).toBe("查");
  expect(toolLabel("continue")).toBe("续写");
  expect(toolLabel("review")).toBe("审查");
  expect(toolLabel("outline")).toBe("细纲");
  expect(toolLabel("deflavor")).toBe("去味");
  expect(toolLabel("draft")).toBe("AI 助手");
});
