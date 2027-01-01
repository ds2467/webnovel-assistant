import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { ModuleNav } from "./ModuleNav";

beforeEach(() => {
  window.localStorage.clear();
});

function moduleItems(nav: HTMLElement) {
  return within(nav).getAllByRole("button").filter((button) => button.classList.contains("module-nav-item"));
}

it("test_模块导航_保留作品创意拆书技能知识卡模型设置六项且模型设置在知识卡下方", () => {
  render(<ModuleNav active="works" onChange={() => {}} />);
  const nav = screen.getByRole("navigation", { name: "功能模块" });
  const items = moduleItems(nav).map((button) => button.textContent);
  expect(items).toEqual(["作品", "创意", "拆书", "技能", "知识卡", "模型设置"]);
  expect(within(nav).getByRole("button", { name: "作品" })).toHaveAttribute("aria-current", "page");
  expect(within(nav).getByRole("button", { name: "创意" })).not.toHaveAttribute("aria-current");
});

it("test_模块导航_点击切换到对应模块", async () => {
  const onChange = vi.fn();
  render(<ModuleNav active="works" onChange={onChange} />);
  for (const [label, key] of [["创意", "ideas"], ["拆书", "analysis"], ["技能", "prompts"], ["知识卡", "cards"], ["模型设置", "settings"], ["作品", "works"]] as const) {
    await userEvent.click(screen.getByRole("button", { name: label }));
    expect(onChange).toHaveBeenLastCalledWith(key);
  }
  expect(onChange).toHaveBeenCalledTimes(6);
});

it("test_侧边栏折叠_默认展开可收起为图标窄条并记住选择", async () => {
  const { unmount } = render(<ModuleNav active="works" onChange={() => {}} />);
  const nav = screen.getByRole("navigation", { name: "功能模块" });
  const toggle = within(nav).getByRole("button", { name: "收起侧边栏" });
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  expect(nav).not.toHaveClass("is-collapsed");

  await userEvent.click(toggle);
  expect(nav).toHaveClass("is-collapsed");
  const expand = within(nav).getByRole("button", { name: "展开侧边栏" });
  expect(expand).toHaveAttribute("aria-expanded", "false");
  expect(window.localStorage.getItem("shimo.nav.collapsed")).toBe("1");
  // 收起后五项入口仍可用（带 aria-label，图标窄条下仍可按名称定位）
  expect(within(nav).getByRole("button", { name: "创意" })).toBeInTheDocument();
  expect(within(nav).getByRole("button", { name: "拆书" })).toBeInTheDocument();

  // 重新挂载（模拟下次启动）沿用已记住的收起状态
  unmount();
  render(<ModuleNav active="works" onChange={() => {}} />);
  const again = screen.getByRole("navigation", { name: "功能模块" });
  expect(again).toHaveClass("is-collapsed");
  await userEvent.click(within(again).getByRole("button", { name: "展开侧边栏" }));
  expect(again).not.toHaveClass("is-collapsed");
  expect(window.localStorage.getItem("shimo.nav.collapsed")).toBe("0");
});

it("test_侧边栏折叠_小屏未选择过时默认收起_已选择则尊重", () => {
  const original = window.matchMedia;
  window.matchMedia = ((query: string) => ({
    matches: query === "(max-width: 1100px)",
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  try {
    const first = render(<ModuleNav active="works" onChange={() => {}} />);
    expect(screen.getByRole("navigation", { name: "功能模块" })).toHaveClass("is-collapsed");
    expect(screen.getByRole("button", { name: "展开侧边栏" })).toHaveAttribute("aria-expanded", "false");
    first.unmount();

    // 用户主动展开过后，小屏也尊重用户的选择
    window.localStorage.setItem("shimo.nav.collapsed", "0");
    render(<ModuleNav active="works" onChange={() => {}} />);
    expect(screen.getByRole("navigation", { name: "功能模块" })).not.toHaveClass("is-collapsed");
  } finally {
    window.matchMedia = original;
  }
});
