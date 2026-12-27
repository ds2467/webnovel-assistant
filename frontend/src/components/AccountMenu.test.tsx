import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type { CentralUserView } from "../types/auth";
import type { ShellBridge } from "../shell";

vi.mock("../api/auth", () => ({
  changeAccountPassword: vi.fn(),
  logoutAccount: vi.fn(),
  getAdminTicket: vi.fn(),
}));

import { changeAccountPassword, getAdminTicket } from "../api/auth";
import { OPEN_UPDATE_EVENT } from "../lib/updateEvents";
import { AccountMenu, ForcedPasswordScreen } from "./AccountMenu";

const bootstrap = { startupToken: "startup", csrfToken: "csrf" };
const user: CentralUserView = {
  id: "u-1",
  username: "writer",
  displayName: "石三",
  role: "admin",
  status: "active",
  mustChangePassword: false,
  signupSource: "admin",
  createdAt: "2026-12-23T00:00:00+00:00",
  lastLoginAt: null,
};

beforeEach(() => {
  vi.clearAllMocks();
});

it("test_账号菜单_点击页面其他位置或按Esc自动收起", async () => {
  render(<AccountMenu bootstrap={bootstrap} user={user} onUpdated={() => {}} onLogout={() => {}} />);
  const chip = screen.getByRole("button", { name: /石三/ });
  await userEvent.click(chip);
  expect(screen.getByRole("menu")).toBeInTheDocument();

  await userEvent.click(document.body);
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();

  await userEvent.click(chip);
  expect(screen.getByRole("menu")).toBeInTheDocument();
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
});

it("test_账号菜单_展示账号标识并可退出登录", async () => {
  const onLogout = vi.fn();
  render(<AccountMenu bootstrap={bootstrap} user={user} onUpdated={() => {}} onLogout={onLogout} />);
  const chip = screen.getByRole("button", { name: /石三/ });
  expect(chip).toHaveTextContent("管理员");
  await userEvent.click(chip);
  expect(screen.getByText("writer")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("menuitem", { name: "退出登录" }));
  expect(onLogout).toHaveBeenCalled();
});

it("test_账号菜单_打开改密弹窗并提交新密码", async () => {
  const updated = { ...user, mustChangePassword: false };
  const onUpdated = vi.fn();
  vi.mocked(changeAccountPassword).mockResolvedValue(updated);
  render(<AccountMenu bootstrap={bootstrap} user={user} onUpdated={onUpdated} onLogout={() => {}} />);
  await userEvent.click(screen.getByRole("button", { name: /石三/ }));
  await userEvent.click(screen.getByRole("menuitem", { name: "修改密码" }));
  expect(screen.getByRole("dialog")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("当前密码"), "old-pass-1");
  await userEvent.type(screen.getByLabelText("新密码"), "new-pass-1");
  await userEvent.type(screen.getByLabelText("确认新密码"), "new-pass-1");
  await userEvent.click(screen.getByRole("button", { name: "确认修改" }));
  expect(changeAccountPassword).toHaveBeenCalledWith(bootstrap, {
    oldPassword: "old-pass-1",
    newPassword: "new-pass-1",
  });
  expect(onUpdated).toHaveBeenCalledWith(updated);
});

it("test_账号菜单_管理员进入后台使用一次性票据免二次登录", async () => {
  const openSpy = vi.spyOn(window, "open").mockReturnValue(null);
  vi.mocked(getAdminTicket).mockResolvedValue({ ticket: "one-time-ticket", expiresIn: 120 });

  render(
    <AccountMenu
      bootstrap={bootstrap}
      user={user}
      centralUrl="http://127.0.0.1:8000/"
      onUpdated={() => {}}
      onLogout={() => {}}
    />,
  );
  await userEvent.click(screen.getByRole("button", { name: /石三/ }));
  await userEvent.click(screen.getByRole("menuitem", { name: "管理后台" }));

  expect(getAdminTicket).toHaveBeenCalledWith(bootstrap);
  await waitFor(() => {
    expect(openSpy).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/admin?ticket=one-time-ticket",
      "_blank",
      "noopener,noreferrer",
    );
  });
  expect(openSpy).not.toHaveBeenCalledWith("about:blank", "_blank");
  openSpy.mockRestore();
});

it("test_账号菜单_桌面壳通过原生桥接打开后台避免about弹窗", async () => {
  const openSpy = vi.spyOn(window, "open").mockReturnValue(null);
  const shell = { openExternal: vi.fn().mockResolvedValue(true) } as unknown as ShellBridge;
  vi.mocked(getAdminTicket).mockResolvedValue({ ticket: "one-time-ticket", expiresIn: 120 });

  render(
    <AccountMenu
      bootstrap={bootstrap}
      user={user}
      shell={shell}
      centralUrl="http://127.0.0.1:8000/"
      onUpdated={() => {}}
      onLogout={() => {}}
    />,
  );
  await userEvent.click(screen.getByRole("button", { name: /石三/ }));
  await userEvent.click(screen.getByRole("menuitem", { name: "管理后台" }));

  await waitFor(() => {
    expect(shell.openExternal).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/admin?ticket=one-time-ticket",
    );
  });
  expect(openSpy).not.toHaveBeenCalled();
  openSpy.mockRestore();
});

it("test_账号菜单_点击检查更新触发全局更新检查事件", async () => {
  const listener = vi.fn();
  window.addEventListener(OPEN_UPDATE_EVENT, listener);
  try {
    render(<AccountMenu bootstrap={bootstrap} user={user} onUpdated={() => {}} onLogout={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: /石三/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "检查更新" }));
    expect(listener).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  } finally {
    window.removeEventListener(OPEN_UPDATE_EVENT, listener);
  }
});

it("test_强制改密页_提交后回调更新用户并可退出", async () => {
  const updated = { ...user, mustChangePassword: false };
  const onChanged = vi.fn();
  const onLogout = vi.fn();
  vi.mocked(changeAccountPassword).mockResolvedValue(updated);
  render(
    <ForcedPasswordScreen bootstrap={bootstrap} user={user} onChanged={onChanged} onLogout={onLogout} />,
  );
  expect(screen.getByRole("heading", { name: "首次登录请修改密码" })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("当前密码"), "old-pass-1");
  await userEvent.type(screen.getByLabelText("新密码"), "new-pass-1");
  await userEvent.type(screen.getByLabelText("确认新密码"), "new-pass-1");
  await userEvent.click(screen.getByRole("button", { name: "确认修改" }));
  expect(onChanged).toHaveBeenCalledWith(updated);

  await userEvent.click(screen.getByRole("button", { name: "退出登录" }));
  expect(onLogout).toHaveBeenCalled();
});

it("test_普通用户账号菜单_不显示管理员标识与管理后台入口", async () => {
  const writer = { ...user, role: "user" as const, signupSource: "open" as const };
  render(
    <AccountMenu
      bootstrap={bootstrap}
      user={writer}
      centralUrl="http://127.0.0.1:8000"
      onUpdated={() => {}}
      onLogout={() => {}}
    />,
  );
  const chip = screen.getByRole("button", { name: /石三/ });
  expect(chip).not.toHaveTextContent("管理员");
  await userEvent.click(chip);
  expect(screen.queryByRole("menuitem", { name: "管理后台" })).not.toBeInTheDocument();
  expect(screen.getByRole("menuitem", { name: "退出登录" })).toBeInTheDocument();
});
