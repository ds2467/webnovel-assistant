import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ModalWindow } from "./ModalWindow";

describe("ModalWindow 三按钮窗口控件", () => {
  it("默认提供最小化、最大化、关闭三个按钮，且内容可读", () => {
    render(
      <ModalWindow label="作品设定" title="作品设定" onClose={() => {}}>
        <p>正文内容</p>
      </ModalWindow>,
    );
    expect(screen.getByRole("dialog", { name: "作品设定" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "最小化" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "最大化" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "关闭" })).toBeInTheDocument();
    expect(screen.getByText("正文内容")).toBeInTheDocument();
  });

  it("点击最大化切到还原并铺满，再点还原回到常规尺寸", async () => {
    const user = userEvent.setup();
    render(
      <ModalWindow label="数据与回看" title="数据与回看" panelClassName="s1-panel" onClose={() => {}}>
        <p>工具内容</p>
      </ModalWindow>,
    );
    const panel = screen.getByRole("dialog", { name: "数据与回看" }).firstElementChild as HTMLElement;
    expect(panel.className).not.toContain("is-maximized");

    await user.click(screen.getByRole("button", { name: "最大化" }));
    expect(panel.className).toContain("is-maximized");
    expect(screen.getByRole("button", { name: "还原" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "还原" }));
    expect(panel.className).not.toContain("is-maximized");
  });

  it("点击最小化收起内容，再点还原恢复；最小化时禁用最大化", async () => {
    const user = userEvent.setup();
    render(
      <ModalWindow label="备份与恢复" title="备份与恢复" onClose={() => {}}>
        <p>备份内容</p>
      </ModalWindow>,
    );
    await user.click(screen.getByRole("button", { name: "最小化" }));
    const dialog = screen.getByRole("dialog", { name: "备份与恢复" });
    const panel = dialog.firstElementChild as HTMLElement;
    expect(panel.className).toContain("is-minimized");
    expect(dialog.className).toContain("is-minimized");
    expect(dialog).toHaveAttribute("aria-modal", "false");
    expect(screen.getByRole("button", { name: "最大化" })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "还原" }));
    expect(panel.className).not.toContain("is-minimized");
    expect(screen.getByRole("dialog", { name: "备份与恢复" })).toHaveAttribute("aria-modal", "true");
    expect(screen.getByText("备份内容")).toBeInTheDocument();
  });

  it("关闭按钮触发 onClose", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(
      <ModalWindow label="今日收工" title="今日收工" onClose={onClose}>
        <p>收工内容</p>
      </ModalWindow>,
    );
    await user.click(screen.getByRole("button", { name: "关闭" }));
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("Escape 关闭且 Tab 焦点在弹窗内循环", () => {
    const onClose = vi.fn();
    render(
      <ModalWindow label="数据与回看" title="数据与回看" onClose={onClose}>
        <button type="button">内部操作</button>
      </ModalWindow>,
    );
    const dialog = screen.getByRole("dialog", { name: "数据与回看" });
    const buttons = Array.from(dialog.querySelectorAll<HTMLButtonElement>("button"));
    const first = buttons[0];
    const last = buttons[buttons.length - 1];
    last.focus();
    fireEvent.keyDown(last, { key: "Tab" });
    expect(first).toHaveFocus();
    fireEvent.keyDown(first, { key: "Tab", shiftKey: true });
    expect(last).toHaveFocus();
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(onClose).toHaveBeenCalledOnce();
  });
});
