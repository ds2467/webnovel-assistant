import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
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
});
