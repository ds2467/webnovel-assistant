import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { autoLoginAccount, getAuthStatus, loginAccount, logoutAccount } from "./api/auth";
import { WorkbenchApi } from "./api/client";
import App from "./App";
import type { ProjectSummary, SessionInfo } from "./types";
import type { LocalAuthStatus } from "./types/auth";

const harness = vi.hoisted(() => ({
  leaveGuard: vi.fn<() => Promise<boolean>>(),
  deleteResult: { current: null as null | { ok: boolean; message?: string } },
  importResult: { current: null as null | { ok: boolean; message?: string } },
  api: { current: null as null | { session: SessionInfo | null } },
}));

vi.mock("./api/auth", () => ({
  getAuthStatus: vi.fn().mockResolvedValue({
    appMode: "personal",
    authenticated: true,
    user: null,
    initialized: true,
    registrationMode: "invite",
    setupAllowed: true,
    centralUrl: "",
    centralAvailable: true,
    clientVersion: "2.0.0",
    minClientVersion: "2.0.0",
    clientSupported: true,
    upgradeMessage: "",
  } satisfies LocalAuthStatus),
  logoutAccount: vi.fn(),
  autoLoginAccount: vi.fn(),
  loginAccount: vi.fn(),
  registerAccount: vi.fn(),
  setupAdmin: vi.fn(),
  changeAccountPassword: vi.fn(),
  getAdminTicket: vi.fn(),
}));

vi.mock("./components/UpdateGate", () => ({ UpdateGate: () => null }));

vi.mock("./components/Workbench", () => ({
  Workbench: (props: {
    beforeLeaveRef: { current: (() => Promise<boolean>) | null };
    onExitLibrary: () => void;
  }) => {
    props.beforeLeaveRef.current = harness.leaveGuard;
    return <button onClick={props.onExitLibrary}>exit-library</button>;
  },
}));

vi.mock("./components/WorksModule", () => ({
  WorksModule: (props: {
    projects: ProjectSummary[];
    onOpenWork: (summary: ProjectSummary) => Promise<{ ok: boolean }>;
    onDeleteWork: (
      summary: ProjectSummary,
      options: { deleteFiles: boolean; confirmName: string },
    ) => Promise<{ ok: boolean; message?: string }>;
    onImportTxt: (
      root: string,
      name: string,
      payload: { filename: string; content: string },
    ) => Promise<{ ok: boolean; message?: string }>;
  }) => (
    <>
      <button disabled={!props.projects.length} onClick={() => void props.onOpenWork(props.projects[0])}>
        {props.projects.length ? "open-work" : "loading-work"}
      </button>
      <button onClick={async () => {
        harness.deleteResult.current = await props.onDeleteWork(props.projects[0], {
          deleteFiles: true,
          confirmName: "旧梦",
        });
      }}>delete-work</button>
      <button onClick={async () => {
        harness.importResult.current = await props.onImportTxt("E:/new-book", "新书", {
          filename: "new.txt",
          content: "第一章\n正文",
        });
      }}>import-work</button>
    </>
  ),
}));

const summary: ProjectSummary = {
  projectId: "p-1",
  name: "旧梦",
  root: "E:/library/旧梦",
  platform: "无",
  schemaVersion: 1,
};

const session: SessionInfo = {
  projectId: "p-1",
  pageToken: "page",
  csrfToken: "csrf",
  readOnly: false,
  readOnlyReasons: [],
  recoveryCandidates: 0,
};

describe("App", () => {
  beforeEach(() => {
    window.pywebview = {
      api: {
        get_bootstrap: vi.fn().mockResolvedValue({ startupToken: "startup", csrfToken: "csrf" }),
        select_directory: vi.fn(),
        open_external: vi.fn(),
        quit_for_update: vi.fn(),
      },
    };
    vi.spyOn(WorkbenchApi.prototype, "getPreferences").mockResolvedValue({
      navCollapsed: null,
      railWidths: {},
    });
    vi.spyOn(WorkbenchApi.prototype, "listProjects").mockResolvedValue([summary]);
    vi.spyOn(WorkbenchApi.prototype, "createProject").mockImplementation(async (root) => (
      root === summary.root ? summary : { ...summary, projectId: "p-2", name: "新书", root }
    ));
    vi.spyOn(WorkbenchApi.prototype, "openSession").mockImplementation(
      async function (this: WorkbenchApi, projectId: string) {
        const next = { ...session, projectId };
        this.session = next;
        harness.api.current = this;
        return next;
      },
    );
    vi.spyOn(WorkbenchApi.prototype, "deleteProject").mockResolvedValue();
    harness.leaveGuard.mockResolvedValue(false);
    harness.deleteResult.current = null;
    harness.importResult.current = null;
    harness.api.current = null;
  });

  afterEach(() => {
    vi.clearAllMocks();
    delete window.pywebview;
  });

  it("test_删除当前作品_安全离开失败时阻止删除", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole("button", { name: "open-work" }));
    await user.click(await screen.findByRole("button", { name: "exit-library" }));

    await user.click(await screen.findByRole("button", { name: "delete-work" }));

    await waitFor(() => expect(harness.deleteResult.current?.ok).toBe(false));
    expect(harness.leaveGuard).toHaveBeenCalledTimes(1);
    expect(WorkbenchApi.prototype.deleteProject).not.toHaveBeenCalled();
    expect(harness.deleteResult.current?.message).toContain("尚未安全保存");
  });

  it("test_导入失败_恢复原作品会话令牌", async () => {
    vi.spyOn(WorkbenchApi.prototype, "importDocument").mockRejectedValue(new Error("import failed"));
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole("button", { name: "open-work" }));
    await user.click(await screen.findByRole("button", { name: "exit-library" }));
    expect(harness.api.current?.session?.projectId).toBe("p-1");
    harness.leaveGuard.mockResolvedValue(true);

    await user.click(await screen.findByRole("button", { name: "import-work" }));

    await waitFor(() => expect(harness.importResult.current?.ok).toBe(false));
    expect(harness.api.current?.session?.projectId).toBe("p-1");
  });

  it("test_启动存在自动登录cookie_自动进入工作台", async () => {
    vi.mocked(getAuthStatus).mockResolvedValueOnce({
      appMode: "client",
      authenticated: false,
      user: null,
      initialized: true,
      registrationMode: "invite",
      setupAllowed: false,
      centralUrl: "http://127.0.0.1:8000",
      centralAvailable: true,
      clientVersion: "2.0.0",
      minClientVersion: "2.0.0",
      clientSupported: true,
      upgradeMessage: "",
      autoLoginAvailable: true,
    });
    vi.mocked(autoLoginAccount).mockResolvedValueOnce({
      id: "u-1", username: "author", displayName: "石三", role: "user",
      status: "active", mustChangePassword: false, signupSource: "open",
      createdAt: "2026-12-24T00:00:00+00:00", lastLoginAt: null,
    });
    render(<App />);

    expect(await screen.findByRole("button", { name: "open-work" })).toBeInTheDocument();
    expect(autoLoginAccount).toHaveBeenCalledWith({
      startupToken: "startup", csrfToken: "csrf",
    });
    expect(screen.queryByRole("heading", { name: "登录拾墨" })).not.toBeInTheDocument();
  });

  it("test_自动登录失败_停在账号密码登录页且不重试", async () => {
    vi.mocked(getAuthStatus).mockResolvedValueOnce({
      appMode: "client",
      authenticated: false,
      user: null,
      initialized: true,
      registrationMode: "invite",
      setupAllowed: false,
      centralUrl: "http://127.0.0.1:8000",
      centralAvailable: true,
      clientVersion: "2.0.0",
      minClientVersion: "2.0.0",
      clientSupported: true,
      upgradeMessage: "",
      autoLoginAvailable: true,
    });
    vi.mocked(autoLoginAccount).mockRejectedValueOnce(new Error("自动登录失败"));
    render(<App />);

    expect(await screen.findByRole("heading", { name: "登录拾墨" })).toBeInTheDocument();
    expect(screen.getByLabelText("用户名")).toBeInTheDocument();
    expect(screen.getByLabelText("密码")).toBeInTheDocument();
    expect(autoLoginAccount).toHaveBeenCalledTimes(1);
  });

  it("test_会话失效进入登录页_使用cookie自动登录一次", async () => {
    const clientUser = {
      id: "u-1", username: "author", displayName: "石三", role: "user" as const,
      status: "active" as const, mustChangePassword: false, signupSource: "open" as const,
      createdAt: "2026-12-24T00:00:00+00:00", lastLoginAt: null,
    };
    vi.mocked(getAuthStatus).mockResolvedValueOnce({
      appMode: "client",
      authenticated: true,
      user: clientUser,
      initialized: true,
      registrationMode: "invite",
      setupAllowed: false,
      centralUrl: "http://127.0.0.1:8000",
      centralAvailable: true,
      clientVersion: "2.0.0",
      minClientVersion: "2.0.0",
      clientSupported: true,
      upgradeMessage: "",
      autoLoginAvailable: true,
    });
    render(<App />);
    expect(await screen.findByRole("button", { name: "open-work" })).toBeInTheDocument();

    vi.mocked(autoLoginAccount).mockResolvedValueOnce(clientUser);
    await act(async () => {
      window.dispatchEvent(new Event("shimo-unauthorized"));
    });

    await waitFor(() => expect(autoLoginAccount).toHaveBeenCalledTimes(1));
    expect(await screen.findByRole("button", { name: "open-work" })).toBeInTheDocument();
  });

  it("test_自动登录失败后手动登录_恢复cookie自动登录能力", async () => {
    const clientUser = {
      id: "u-1", username: "author", displayName: "石三", role: "user" as const,
      status: "active" as const, mustChangePassword: false, signupSource: "open" as const,
      createdAt: "2026-12-24T00:00:00+00:00", lastLoginAt: null,
    };
    vi.mocked(getAuthStatus).mockResolvedValueOnce({
      appMode: "client",
      authenticated: false,
      user: null,
      initialized: true,
      registrationMode: "invite",
      setupAllowed: false,
      centralUrl: "http://127.0.0.1:8000",
      centralAvailable: true,
      clientVersion: "2.0.0",
      minClientVersion: "2.0.0",
      clientSupported: true,
      upgradeMessage: "",
      autoLoginAvailable: true,
    });
    vi.mocked(autoLoginAccount).mockRejectedValueOnce(new Error("自动登录失败"));
    vi.mocked(loginAccount).mockResolvedValueOnce(clientUser);
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByRole("heading", { name: "登录拾墨" })).toBeInTheDocument();
    await user.type(screen.getByLabelText("用户名"), "author");
    await user.type(screen.getByLabelText("密码"), "password123");
    await user.click(screen.getByRole("button", { name: "登录" }));
    expect(await screen.findByRole("button", { name: "open-work" })).toBeInTheDocument();
    expect(autoLoginAccount).toHaveBeenCalledTimes(1);

    // 手动登录成功后后端已重新写入自动登录 cookie，本会话后续会话失效应能自动恢复。
    vi.mocked(autoLoginAccount).mockResolvedValueOnce(clientUser);
    await act(async () => {
      window.dispatchEvent(new Event("shimo-unauthorized"));
    });
    await waitFor(() => expect(autoLoginAccount).toHaveBeenCalledTimes(2));
    expect(await screen.findByRole("button", { name: "open-work" })).toBeInTheDocument();
  });

  it("test_退出登录请求失败_冷却期过后也不会自动登回", async () => {
    const forcedUser = {
      id: "u-1", username: "author", displayName: "石三", role: "user" as const,
      status: "active" as const, mustChangePassword: true, signupSource: "open" as const,
      createdAt: "2026-12-24T00:00:00+00:00", lastLoginAt: null,
    };
    const now = vi.spyOn(Date, "now").mockReturnValue(1_000_000);
    try {
      vi.mocked(getAuthStatus).mockResolvedValueOnce({
        appMode: "client",
        authenticated: true,
        user: forcedUser,
        initialized: true,
        registrationMode: "invite",
        setupAllowed: false,
        centralUrl: "http://127.0.0.1:8000",
        centralAvailable: false,
        clientVersion: "2.0.0",
        minClientVersion: "2.0.0",
        clientSupported: true,
        upgradeMessage: "",
        autoLoginAvailable: true,
      });
      vi.mocked(logoutAccount).mockRejectedValueOnce(new Error("本地服务不可用"));
      const user = userEvent.setup();
      render(<App />);

      await user.click(await screen.findByRole("button", { name: "退出登录" }));
      expect(await screen.findByRole("heading", { name: "无法连接中心服务" })).toBeInTheDocument();
      expect(logoutAccount).toHaveBeenCalledTimes(1);

      // 退出失败后 cookie 可能仍在；超过 30 秒冷却再刷新状态，也不应把刚退出的账号自动登回。
      now.mockReturnValue(1_000_000 + 31_000);
      vi.mocked(getAuthStatus).mockResolvedValueOnce({
        appMode: "client",
        authenticated: false,
        user: null,
        initialized: true,
        registrationMode: "invite",
        setupAllowed: false,
        centralUrl: "http://127.0.0.1:8000",
        centralAvailable: true,
        clientVersion: "2.0.0",
        minClientVersion: "2.0.0",
        clientSupported: true,
        upgradeMessage: "",
        autoLoginAvailable: true,
      });
      await user.click(screen.getByRole("button", { name: "重新连接" }));
      expect(await screen.findByRole("heading", { name: "登录拾墨" })).toBeInTheDocument();
      await act(async () => { await Promise.resolve(); });
      expect(autoLoginAccount).not.toHaveBeenCalled();
    } finally {
      now.mockRestore();
    }
  });
});
