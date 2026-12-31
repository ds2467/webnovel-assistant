import { act, render, screen, waitFor, within } from "@testing-library/react";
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
  workbench: {
    current: null as null | {
      project: { projectId: string; name: string };
      projects?: { projectId: string; name: string }[];
    },
  },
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
    project: { projectId: string; name: string };
    projects?: { projectId: string; name: string }[];
    onSwitchProject?: (projectId: string) => Promise<{ ok: boolean; message?: string }>;
  }) => {
    props.beforeLeaveRef.current = harness.leaveGuard;
    harness.workbench.current = { project: props.project, projects: props.projects };
    return <>
      <button onClick={props.onExitLibrary}>exit-library</button>
      <button onClick={() => void props.onSwitchProject?.("p-2")}>switch-work</button>
      <span data-testid="workbench-project">{props.project.name}</span>
    </>;
  },
}));

vi.mock("./components/CreativeModule", () => ({
  CreativeModule: (props: {
    project: { projectId: string; name: string } | null;
    onContinue?: () => void;
  }) => <div>
    <span data-testid="creative-project">{props.project ? props.project.name : "无作品"}</span>
    {props.onContinue && <button onClick={props.onContinue}>continue-creative</button>}
  </div>,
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
    harness.workbench.current = null;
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
  it("test_工作台内常驻紧凑导航_进入模块保留作品上下文并可返回写作台", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole("button", { name: "open-work" }));

    // P0-1：工作台内常驻全局导航，强制 56px 收起态且不显示展开开关，「作品」高亮。
    let nav = await screen.findByRole("navigation", { name: "功能模块" });
    expect(nav).toHaveClass("is-compact");
    expect(nav).toHaveAttribute("data-compact", "true");
    expect(within(nav).queryByRole("button", { name: /收起侧边栏|展开侧边栏/ })).not.toBeInTheDocument();
    expect(within(nav).getByRole("button", { name: "作品" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("button", { name: "作品" })).toHaveAttribute("title", "作品 · 写作台");

    // 点击「创意」进入模块页：作品上下文保留，模块页可一键返回写作台。
    await user.click(within(nav).getByRole("button", { name: "创意" }));
    expect(await screen.findByTestId("creative-project")).toHaveTextContent("旧梦");
    nav = screen.getByRole("navigation", { name: "功能模块" });
    expect(nav).not.toHaveClass("is-compact");
    expect(within(nav).getByRole("button", { name: "创意" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("button", { name: "作品" })).not.toHaveAttribute("aria-current");

    await user.click(screen.getByRole("button", { name: "continue-creative" }));
    expect(await screen.findByRole("button", { name: "exit-library" })).toBeInTheDocument();
    nav = screen.getByRole("navigation", { name: "功能模块" });
    expect(nav).toHaveClass("is-compact");
    expect(within(nav).getByRole("button", { name: "作品" })).toHaveAttribute("aria-current", "page");
  });

  it("test_工作台内点作品导航不离开当前章节_再点仍停在写作台", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole("button", { name: "open-work" }));
    const nav = await screen.findByRole("navigation", { name: "功能模块" });
    await user.click(within(nav).getByRole("button", { name: "作品" }));
    // 不出现作品库的 open-work 按钮，仍停在当前写作台。
    expect(screen.queryByRole("button", { name: "open-work" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "exit-library" })).toBeInTheDocument();
  });

  it("test_项目切换器拿到书架列表_切换作品经离开守卫并打开新作品", async () => {
    const second: ProjectSummary = {
      projectId: "p-2", name: "新书", root: "E:/library/新书", platform: "无", schemaVersion: 1,
    };
    vi.spyOn(WorkbenchApi.prototype, "listProjects").mockResolvedValue([summary, second]);
    harness.leaveGuard.mockResolvedValue(true);
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole("button", { name: "open-work" }));
    await waitFor(() => expect(harness.workbench.current?.project.projectId).toBe("p-1"));
    expect(harness.workbench.current?.projects?.map((item) => item.projectId)).toEqual(["p-1", "p-2"]);

    await user.click(screen.getByRole("button", { name: "switch-work" }));
    await waitFor(() => expect(harness.workbench.current?.project.projectId).toBe("p-2"));
    expect(harness.leaveGuard).toHaveBeenCalled();
    expect(screen.getByTestId("workbench-project")).toHaveTextContent("新书");
  });
});
