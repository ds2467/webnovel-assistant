import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { resetAppearanceCache } from "../lib/appearance";
import { resetAllShortcuts, resolveShortcut, formatBinding } from "../lib/shortcuts";
import { AppearanceDialog } from "./AppearanceDialog";

beforeEach(() => {
  localStorage.clear();
  resetAppearanceCache();
  resetAllShortcuts();
  delete document.documentElement.dataset.theme;
  delete document.documentElement.dataset.density;
  delete document.documentElement.dataset.uiScale;
});

it("test_外观设置_切换主题密度与界面字号即写到根元素", async () => {
  render(<AppearanceDialog open onClose={vi.fn()} />);
  expect(screen.getByRole("dialog", { name: "外观与快捷键" })).toBeInTheDocument();
  const themeGroup = screen.getByRole("group", { name: "主题" });
  expect(within(themeGroup).getByRole("button", { name: /纸张/ })).toHaveAttribute("aria-pressed", "true");

  await userEvent.click(within(themeGroup).getByRole("button", { name: /夜读/ }));
  expect(document.documentElement.dataset.theme).toBe("night");
  expect(within(themeGroup).getByRole("button", { name: /夜读/ })).toHaveAttribute("aria-pressed", "true");

  await userEvent.click(within(screen.getByRole("group", { name: "界面密度" })).getByRole("button", { name: "紧凑" }));
  expect(document.documentElement.dataset.density).toBe("compact");

  await userEvent.click(within(screen.getByRole("group", { name: "界面字号" })).getByRole("button", { name: "大" }));
  expect(document.documentElement.dataset.uiScale).toBe("lg");
});

it("test_快捷键设置_录制新组合键并生效", async () => {
  render(<AppearanceDialog open onClose={vi.fn()} />);
  const record = screen.getByRole("button", { name: "修改快捷键：今日页 / 回到正文" });
  expect(record).toHaveTextContent("Ctrl J");

  await userEvent.click(record);
  expect(record).toHaveTextContent("按下新组合键…");
  fireEvent.keyDown(window, { key: "l", ctrlKey: true });

  expect(formatBinding(resolveShortcut("today"))).toBe("Ctrl L");
  expect(record).toHaveTextContent("Ctrl L");
  expect(screen.getByRole("status")).toHaveTextContent("今日页 / 回到正文");
  // 出现「恢复默认」入口，点击后回到 Ctrl J。
  await userEvent.click(screen.getByRole("button", { name: "恢复默认快捷键：今日页 / 回到正文" }));
  expect(record).toHaveTextContent("Ctrl J");
});

it("test_快捷键设置_冲突时不保存并给出提示", async () => {
  render(<AppearanceDialog open onClose={vi.fn()} />);
  const record = screen.getByRole("button", { name: "修改快捷键：今日页 / 回到正文" });
  await userEvent.click(record);
  // Ctrl Shift F 已是「专注写作」的默认绑定。
  fireEvent.keyDown(window, { key: "F", ctrlKey: true, shiftKey: true });
  expect(screen.getByRole("alert")).toHaveTextContent("专注写作");
  expect(formatBinding(resolveShortcut("today"))).toBe("Ctrl J");
  // 仍在录制态，Esc 取消。
  expect(record).toHaveTextContent("按下新组合键…");
  fireEvent.keyDown(window, { key: "Escape" });
  expect(record).toHaveTextContent("Ctrl J");
});

it("test_外观设置_全部恢复默认外观", async () => {
  render(<AppearanceDialog open onClose={vi.fn()} />);
  await userEvent.click(screen.getByRole("button", { name: /夜读/ }));
  await userEvent.click(screen.getByRole("button", { name: "恢复默认外观" }));
  expect(document.documentElement.dataset.theme).toBe("paper");
  expect(document.documentElement.dataset.density).toBe("comfortable");
  expect(document.documentElement.dataset.uiScale).toBe("md");
});
