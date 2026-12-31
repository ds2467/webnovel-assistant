import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { RailTab } from "../useAssistantRail";
import { AssistantActionBar } from "./AssistantActionBar";

const tabs: readonly RailTab[] = ["materials", "continue", "review", "deflavor", "draft"];

it("test_顶部动作条_五枚药丸按固定顺序渲染且只有当前工作面选中", () => {
  render(<AssistantActionBar tabs={tabs} active="review" open onSelect={() => {}} />);
  const bar = screen.getByRole("tablist", { name: "AI 动作" });
  expect(within(bar).getAllByRole("tab").map((el) => el.textContent))
    .toEqual(["检索", "续写", "审查", "去味", "AI 草稿"]);
  expect(within(bar).getByRole("tab", { name: "审查" })).toHaveAttribute("aria-selected", "true");
  expect(within(bar).getByRole("tab", { name: "审查" })).toHaveAttribute("aria-controls", "assistant-rail-panel");
  for (const label of ["检索", "续写", "去味", "AI 草稿"]) {
    expect(within(bar).getByRole("tab", { name: label })).toHaveAttribute("aria-selected", "false");
  }
  expect(within(bar).queryByRole("tab", { name: "细纲" })).not.toBeInTheDocument();
});

it("test_顶部动作条_点击药丸请求切换对应工作面", async () => {
  const onSelect = vi.fn();
  render(<AssistantActionBar tabs={tabs} active="materials" open onSelect={onSelect} />);
  for (const [label, tab] of [["续写", "continue"], ["审查", "review"],
    ["去味", "deflavor"], ["AI 草稿", "draft"], ["检索", "materials"]] as const) {
    await userEvent.click(screen.getByRole("tab", { name: label }));
    expect(onSelect).toHaveBeenLastCalledWith(tab);
  }
  expect(onSelect).toHaveBeenCalledTimes(5);
});

it("test_右栏收起_药丸保留但都不显示选中态", async () => {
  const onSelect = vi.fn();
  render(<AssistantActionBar tabs={tabs} active="continue" open={false} onSelect={onSelect} />);
  for (const tab of screen.getAllByRole("tab")) {
    expect(tab).toHaveAttribute("aria-selected", "false");
    expect(tab.className).not.toContain("is-active");
  }
  // 焦点仍在当前工作面药丸上，点击即重新展开右栏并回到该工作面。
  expect(screen.getByRole("tab", { name: "续写" })).toHaveAttribute("tabindex", "0");
  await userEvent.click(screen.getByRole("tab", { name: "续写" }));
  expect(onSelect).toHaveBeenCalledWith("continue");
});

it("test_方向键_在当前工作面左右切换并移动焦点", () => {
  const onSelect = vi.fn();
  render(<AssistantActionBar tabs={tabs} active="materials" open onSelect={onSelect} />);
  const bar = screen.getByRole("tablist", { name: "AI 动作" });
  const first = screen.getByRole("tab", { name: "检索" });
  first.focus();
  fireEvent.keyDown(bar, { key: "ArrowRight" });
  expect(onSelect).toHaveBeenLastCalledWith("continue");
  expect(screen.getByRole("tab", { name: "续写" })).toHaveFocus();
  fireEvent.keyDown(bar, { key: "ArrowLeft" });
  expect(onSelect).toHaveBeenLastCalledWith("draft");
  expect(screen.getByRole("tab", { name: "AI 草稿" })).toHaveFocus();
});

it("test_无可用动作_不渲染顶栏", () => {
  const { container } = render(<AssistantActionBar tabs={[]} active="materials" open onSelect={() => {}} />);
  expect(container).toBeEmptyDOMElement();
  expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
});
