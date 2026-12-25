import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { ShortcutHelp } from "./ShortcutHelp";

it("test_快捷键角落按钮_点击展开_点外部或Esc收起", async () => {
  render(<ShortcutHelp />);
  const toggle = screen.getByRole("button", { name: "快捷键说明" });
  expect(screen.queryByRole("dialog", { name: "快捷键说明" })).not.toBeInTheDocument();

  await userEvent.click(toggle);
  const panel = screen.getByRole("dialog", { name: "快捷键说明" });
  expect(panel).toHaveTextContent("立即保存");
  expect(panel).toHaveTextContent("30 秒空闲自动保存");

  await userEvent.click(document.body);
  expect(screen.queryByRole("dialog", { name: "快捷键说明" })).not.toBeInTheDocument();

  await userEvent.click(toggle);
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("dialog", { name: "快捷键说明" })).not.toBeInTheDocument();
});