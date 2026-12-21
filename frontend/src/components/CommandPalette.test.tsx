import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { CommandPalette, type CommandItem } from "./CommandPalette";

const runSave = vi.fn();
const runFocus = vi.fn();

const commands: CommandItem[] = [
  { id: "save", label: "保存正文", detail: "立即保存当前章节", shortcut: "Ctrl S", run: runSave },
  { id: "focus", label: "进入专注写作", detail: "隐藏侧栏", hint: "码字", shortcut: "Ctrl Shift F", run: runFocus },
  { id: "next", label: "下一章", disabled: true, run: vi.fn() },
];

it("test_命令面板_按名称或说明过滤并键盘执行", async () => {
  const onClose = vi.fn();
  render(<CommandPalette open commands={commands} onClose={onClose} />);
  const input = screen.getByLabelText("搜索命令");
  await userEvent.type(input, "专注");
  expect(screen.queryByText("保存正文")).not.toBeInTheDocument();
  expect(screen.getByText("进入专注写作")).toBeInTheDocument();

  await userEvent.keyboard("{Enter}");
  expect(runFocus).toHaveBeenCalledTimes(1);
  expect(onClose).toHaveBeenCalledTimes(1);
});

it("test_命令面板_方向键选择_Esc关闭_禁用项不可执行", async () => {
  const onClose = vi.fn();
  render(<CommandPalette open commands={commands} onClose={onClose} />);
  await waitFor(() => expect(screen.getByLabelText("搜索命令")).toHaveFocus());
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "ArrowDown" });
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "ArrowUp" });
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "ArrowUp" });
  // Wraps to the last command, which is disabled and must not run.
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Enter" });
  expect(runSave).not.toHaveBeenCalled();
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(onClose).toHaveBeenCalledTimes(1);
});

it("test_命令面板_无匹配时显示空状态", async () => {
  render(<CommandPalette open commands={commands} onClose={vi.fn()} />);
  await userEvent.type(screen.getByLabelText("搜索命令"), "不存在的命令");
  expect(screen.getByText("没有匹配的命令")).toBeInTheDocument();
});