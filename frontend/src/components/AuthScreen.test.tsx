import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type { CentralUserView, LocalAuthStatus } from "../types/auth";

vi.mock("../api/auth", () => ({
  setupAdmin: vi.fn(),
  loginAccount: vi.fn(),
  registerAccount: vi.fn(),
  logoutAccount: vi.fn(),
  changeAccountPassword: vi.fn(),
}));

import { loginAccount, registerAccount, setupAdmin } from "../api/auth";
import { OPEN_UPDATE_EVENT } from "../lib/updateEvents";
import { AuthScreen } from "./AuthScreen";

const bootstrap = { startupToken: "startup", csrfToken: "csrf" };
const user: CentralUserView = {
  id: "u-1",
  username: "author",
  displayName: "石三",
  role: "admin",
  status: "active",
  mustChangePassword: false,
  signupSource: "admin",
  createdAt: "2026-12-23T00:00:00+00:00",
  lastLoginAt: null,
};

function makeStatus(patch: Partial<LocalAuthStatus> = {}): LocalAuthStatus {
  return {
    appMode: "client",
    authenticated: false,
    user: null,
    initialized: true,
    registrationMode: "invite",
    setupAllowed: true,
    centralUrl: "http://central.test",
    centralAvailable: true,
    clientVersion: "2.0.0",
    minClientVersion: "2.0.0",
    clientSupported: true,
    upgradeMessage: "",
    ...patch,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
});

it("test_版本过低_展示升级提示并阻止登录操作", () => {
  render(
    <AuthScreen
      bootstrap={bootstrap}
      status={makeStatus({
        clientSupported: false,
        clientVersion: "1.9.0",
        minClientVersion: "2.0.0",
        upgradeMessage: "当前客户端版本 1.9.0 过低，中心服务要求至少 2.0.0，请升级客户端后再登录",
      })}
      onAuthenticated={() => {}}
      onRetryStatus={() => {}}
    />,
  );

  expect(screen.getByRole("heading", { name: "客户端版本过低" })).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent("中心服务要求至少 2.0.0");
  expect(screen.getByRole("button", { name: "已升级，重新检测" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "登录" })).not.toBeInTheDocument();
});

it("test_版本过低页_提供检查更新入口", async () => {
  const listener = vi.fn();
  window.addEventListener(OPEN_UPDATE_EVENT, listener);
  try {
    render(
      <AuthScreen
        bootstrap={bootstrap}
        status={makeStatus({
          clientSupported: false,
          clientVersion: "1.9.0",
          minClientVersion: "2.0.0",
          upgradeMessage: "请升级客户端后再登录",
        })}
        onAuthenticated={() => {}}
        onRetryStatus={() => {}}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "检查更新" }));
    expect(listener).toHaveBeenCalledTimes(1);
  } finally {
    window.removeEventListener(OPEN_UPDATE_EVENT, listener);
  }
});

it("test_登录页_默认展示登录并可切换到邀请码注册", async () => {
  const onAuthenticated = vi.fn();
  vi.mocked(loginAccount).mockResolvedValue(user);
  vi.mocked(registerAccount).mockResolvedValue(user);
  render(<AuthScreen bootstrap={bootstrap} status={makeStatus()} onAuthenticated={onAuthenticated} onRetryStatus={() => {}} />);

  expect(screen.getByRole("heading", { name: "登录拾墨" })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("用户名"), "author");
  await userEvent.type(screen.getByLabelText("密码"), "strong-pass-1");
  await userEvent.click(screen.getByRole("button", { name: "登录" }));
  expect(loginAccount).toHaveBeenCalledWith(bootstrap, { username: "author", password: "strong-pass-1" });
  expect(onAuthenticated).toHaveBeenCalledWith(user);

  await userEvent.click(screen.getByRole("button", { name: "使用邀请码注册" }));
  expect(screen.getByRole("heading", { name: "注册账号" })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("邀请码"), "ABC123");
  await userEvent.clear(screen.getByLabelText("用户名"));
  await userEvent.type(screen.getByLabelText("用户名"), "newauthor");
  await userEvent.type(screen.getByLabelText("显示名"), "新作者");
  await userEvent.type(screen.getByLabelText("密码"), "invite-pass-1");
  await userEvent.type(screen.getByLabelText("确认密码"), "invite-pass-1");
  await userEvent.click(screen.getByRole("button", { name: "注册并登录" }));
  expect(registerAccount).toHaveBeenCalledWith(bootstrap, {
    username: "newauthor",
    displayName: "新作者",
    password: "invite-pass-1",
    inviteCode: "ABC123",
  });
});

it("test_首次初始化_展示创建管理员表单并校验密码一致", async () => {
  const onAuthenticated = vi.fn();
  vi.mocked(setupAdmin).mockResolvedValue(user);
  render(
    <AuthScreen
      bootstrap={bootstrap}
      status={makeStatus({ initialized: false })}
      onAuthenticated={onAuthenticated}
      onRetryStatus={() => {}}
    />,
  );
  expect(screen.getByRole("heading", { name: "创建初始管理员" })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("用户名"), "author");
  await userEvent.type(screen.getByLabelText("显示名"), "石三");
  await userEvent.type(screen.getByLabelText("密码"), "strong-pass-1");
  await userEvent.type(screen.getByLabelText("确认密码"), "different-pass");
  await userEvent.click(screen.getByRole("button", { name: "创建管理员并进入" }));
  expect(screen.getByRole("alert")).toHaveTextContent("两次输入的密码不一致");
  expect(setupAdmin).not.toHaveBeenCalled();

  await userEvent.clear(screen.getByLabelText("确认密码"));
  await userEvent.type(screen.getByLabelText("确认密码"), "strong-pass-1");
  await userEvent.click(screen.getByRole("button", { name: "创建管理员并进入" }));
  expect(setupAdmin).toHaveBeenCalledWith(bootstrap, {
    username: "author",
    displayName: "石三",
    password: "strong-pass-1",
  });
  expect(onAuthenticated).toHaveBeenCalledWith(user);
});

it("test_中心服务不可用_展示重试入口", async () => {
  const onRetryStatus = vi.fn();
  render(
    <AuthScreen
      bootstrap={bootstrap}
      status={makeStatus({ centralAvailable: false })}
      onAuthenticated={() => {}}
      onRetryStatus={onRetryStatus}
    />,
  );
  expect(screen.getByRole("heading", { name: "无法连接中心服务" })).toBeInTheDocument();
  expect(screen.getByText(/http:\/\/central\.test/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "重新连接" }));
  expect(onRetryStatus).toHaveBeenCalled();
});

it("test_独立版首次使用_不展示创建管理员而默认注册普通用户", async () => {
  const onAuthenticated = vi.fn();
  const normalUser: CentralUserView = { ...user, role: "user", signupSource: "open" };
  vi.mocked(registerAccount).mockResolvedValue(normalUser);
  render(
    <AuthScreen
      bootstrap={bootstrap}
      status={makeStatus({
        initialized: false,
        registrationMode: "open",
        setupAllowed: false,
      })}
      onAuthenticated={onAuthenticated}
      onRetryStatus={() => {}}
    />,
  );

  expect(screen.getByRole("heading", { name: "注册账号" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "创建初始管理员" })).not.toBeInTheDocument();
  expect(screen.queryByLabelText("邀请码")).not.toBeInTheDocument();

  await userEvent.type(screen.getByLabelText("用户名"), "reader");
  await userEvent.type(screen.getByLabelText("显示名"), "普通作者");
  await userEvent.type(screen.getByLabelText("密码"), "reader-pass-1");
  await userEvent.type(screen.getByLabelText("确认密码"), "reader-pass-1");
  await userEvent.click(screen.getByRole("button", { name: "注册并登录" }));

  expect(setupAdmin).not.toHaveBeenCalled();
  expect(registerAccount).toHaveBeenCalledWith(bootstrap, {
    username: "reader",
    displayName: "普通作者",
    password: "reader-pass-1",
  });
  expect(onAuthenticated).toHaveBeenCalledWith(normalUser);
});
