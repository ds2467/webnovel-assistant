import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ModuleNav } from "./ModuleNav";

it("test_模块导航_只保留作品创意提示词知识卡四项且顺序固定", () => {
  render(<ModuleNav active="works" onChange={() => {}} />);
  const nav = screen.getByRole("navigation", { name: "功能模块" });
  const items = within(nav).getAllByRole("button").map((button) => button.textContent);
  expect(items).toEqual(["作品", "创意", "提示词", "知识卡"]);
  expect(within(nav).getByRole("button", { name: "作品" })).toHaveAttribute("aria-current", "page");
  expect(within(nav).getByRole("button", { name: "创意" })).not.toHaveAttribute("aria-current");
});

it("test_模块导航_点击切换到对应模块", async () => {
  const onChange = vi.fn();
  render(<ModuleNav active="works" onChange={onChange} />);
  for (const [label, key] of [["创意", "ideas"], ["提示词", "prompts"], ["知识卡", "cards"], ["作品", "works"]] as const) {
    await userEvent.click(screen.getByRole("button", { name: label }));
    expect(onChange).toHaveBeenLastCalledWith(key);
  }
  expect(onChange).toHaveBeenCalledTimes(4);
});
