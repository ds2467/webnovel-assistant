import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type { CentralUserView } from "../types/auth";
import type { AdminAuditView, AdminOverview, AdminUserView, InvitationView } from "../types/admin";

vi.mock("../api/centralAdmin", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/centralAdmin")>();
  return {
    ...actual,
    getCentralConfig: vi.fn(),
    setupCentralAdmin: vi.fn(),
    loginCentralAdmin: vi.fn(),
    logoutCentralAdmin: vi.fn(),
    getCentralMe: vi.fn(),
    listAdminUsers: vi.fn(),
    createAdminUser: vi.fn(),
    updateAdminUser: vi.fn(),
    resetAdminUserPassword: vi.fn(),
    getAdminOverview: vi.fn(),
    getAdminAudit: vi.fn(),
    getAdminLoginAudit: vi.fn(),
    listInvitations: vi.fn(),
    createInvitation: vi.fn(),
    revokeInvitation: vi.fn(),
    getRegistrationSettings: vi.fn(),
    saveRegistrationSettings: vi.fn(),
  };
});

import {
  createAdminUser,
  createInvitation,
  getAdminAudit,
  getAdminLoginAudit,
  getAdminOverview,
  getCentralConfig,
  getCentralMe,
  getRegistrationSettings,
  listAdminUsers,
  listInvitations,
  loginCentralAdmin,
  logoutCentralAdmin,
  revokeInvitation,
  saveRegistrationSettings,
  setupCentralAdmin,
  updateAdminUser,
} from "../api/centralAdmin";
import AdminApp from "./AdminApp";

const adminUser: CentralUserView = {
  id: "u-admin",
  username: "author",
  displayName: "石三",
  role: "admin",
  status: "active",
  mustChangePassword: false,
  signupSource: "admin",
  createdAt: "2026-12-20T08:00:00+00:00",
  lastLoginAt: "2026-12-23T08:00:00+00:00",
};

const writerUser: CentralUserView = {
  id: "u-writer",
  username: "writer1",
  displayName: "作者一号",
  role: "user",
  status: "active",
  mustChangePassword: false,
  signupSource: "invite",
  createdAt: "2026-12-21T08:00:00+00:00",
  lastLoginAt: null,
};

const session = {
  token: "central-token",
  csrfToken: "central-csrf",
  expiresAt: "2026-12-30T08:00:00+00:00",
  user: adminUser,
};

const overview: AdminOverview = {
  accountTotal: 2,
  accountActive: 2,
  accountNewToday: 1,
  activeToday: 1,
  activeLast7Days: 2,
  workTotal: 4,
  chapterTotal: 20,
  wordTotal: 52000,
  todayWordTotal: 3200,
  reportedAccountCount: 1,
  staleAccountCount: 1,
  lastReportedAt: "2026-12-23T09:30:00+00:00",
  serverTime: "2026-12-23T10:00:00+00:00",
  aiCallsToday: 3,
  aiCallsMonth: 45,
  aiFailedMonth: 2,
  aiTokensMonth: 123456,
  aiCostToday: 0.0123,
  aiCostMonth: 0.4567,
  aiCost7Days: 0.321,
};

const adminUserView: AdminUserView = {
  user: adminUser,
  activeModelCount: 2,
  stats: {
    userId: "u-admin",
    workCount: 2,
    chapterCount: 12,
    totalWords: 40000,
    todayWords: 2000,
    clientVersion: "2.0.0",
    reportedAt: "2026-12-23T09:30:00+00:00",
  },
};

const writerUserView: AdminUserView = {
  user: writerUser,
  activeModelCount: 0,
  stats: {
    userId: "u-writer",
    workCount: 2,
    chapterCount: 8,
    totalWords: 12000,
    todayWords: 1200,
    clientVersion: "2.0.0",
    reportedAt: "2026-12-22T09:30:00+00:00",
  },
};

const invitation: InvitationView = {
  id: "inv-1",
  code: "SHIMO-INVITE-1",
  createdBy: "u-admin",
  expiresAt: null,
  maxUses: 3,
  usedCount: 1,
  status: "active",
  note: "给新作者",
  createdAt: "2026-12-22T08:00:00+00:00",
};

const auditEntry: AdminAuditView = {
  id: 1,
  actorId: "u-admin",
  actorUsername: "author",
  action: "invitation.create",
  targetType: "invitation",
  targetId: "inv-1",
  detail: "maxUses=3",
  createdAt: "2026-12-22T08:00:00+00:00",
};

function mockReadyData() {
  vi.mocked(getCentralConfig).mockResolvedValue({ initialized: true, registrationMode: "invite", setupAllowed: true });
  vi.mocked(getCentralMe).mockResolvedValue(adminUser);
  vi.mocked(loginCentralAdmin).mockResolvedValue(session);
  vi.mocked(logoutCentralAdmin).mockResolvedValue({ loggedOut: true });
  vi.mocked(getAdminOverview).mockResolvedValue(overview);
  vi.mocked(listAdminUsers).mockResolvedValue([adminUserView, writerUserView]);
  vi.mocked(listInvitations).mockResolvedValue([invitation]);
  vi.mocked(getRegistrationSettings).mockResolvedValue({ registrationMode: "invite" });
  vi.mocked(getAdminAudit).mockResolvedValue([auditEntry]);
  vi.mocked(getAdminLoginAudit).mockResolvedValue({
    items: [
      {
        id: 1,
        username: "writer1",
        userId: "u-writer",
        ok: true,
        reason: "login",
        ip: "192.168.1.20",
        createdAt: "2026-12-23T09:00:00+00:00",
      },
      {
        id: 2,
        username: "writer1",
        userId: "u-writer",
        ok: false,
        reason: "bad_credentials",
        ip: "192.168.1.20",
        createdAt: "2026-12-23T08:59:00+00:00",
      },
    ],
    total: 2,
    limit: 50,
    offset: 0,
  });
  vi.mocked(updateAdminUser).mockResolvedValue({ ...writerUser, status: "disabled" });
  vi.mocked(createAdminUser).mockResolvedValue({ ...writerUser, username: "writer2" });
  vi.mocked(createInvitation).mockResolvedValue({ ...invitation, id: "inv-2", code: "SHIMO-INVITE-2" });
  vi.mocked(revokeInvitation).mockResolvedValue({ id: "inv-1", status: "revoked" });
  vi.mocked(saveRegistrationSettings).mockResolvedValue({ registrationMode: "open" });
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.spyOn(window, "confirm").mockReturnValue(true);
  sessionStorage.clear();
  mockReadyData();
});

it("test_首次初始化管理员后进入概览并展示上报数字", async () => {
  vi.mocked(getCentralConfig).mockResolvedValue({ initialized: false, registrationMode: "invite", setupAllowed: true });
  vi.mocked(setupCentralAdmin).mockResolvedValue(session);
  render(<AdminApp />);

  expect(await screen.findByRole("heading", { name: "初始化管理员账号" })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("用户名"), "author");
  await userEvent.type(screen.getByLabelText("笔名 / 显示名"), "石三");
  await userEvent.type(screen.getByLabelText("密码"), "strong-pass-1");
  await userEvent.type(screen.getByLabelText("确认密码"), "strong-pass-1");
  await userEvent.click(screen.getByRole("button", { name: "创建管理员账号" }));

  expect(setupCentralAdmin).toHaveBeenCalledWith({
    username: "author",
    displayName: "石三",
    password: "strong-pass-1",
  });
  expect(await screen.findByRole("heading", { name: "数据概览" })).toBeInTheDocument();
  expect(screen.getByText("作品总数")).toBeInTheDocument();
  expect(screen.getByText("52,000")).toBeInTheDocument();
  expect(screen.getByText(/后台只汇总客户端上报的数字统计/)).toBeInTheDocument();
  expect(sessionStorage.getItem("shimo_admin_csrf")).toBe("central-csrf");
});

it("test_管理员登录后管理账号与统计并停用账号", async () => {
  render(<AdminApp />);
  await screen.findByLabelText("用户名");
  expect(screen.getByRole("heading", { name: "拾墨 · 管理后台" })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("用户名"), "author");
  await userEvent.type(screen.getByLabelText("密码"), "strong-pass-1");
  await userEvent.click(screen.getByRole("button", { name: "登录" }));

  expect(await screen.findByRole("heading", { name: "数据概览" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "账号管理" }));
  expect(await screen.findByText("作者一号")).toBeInTheDocument();
  expect(screen.getByText("2 / 8")).toBeInTheDocument();
  expect(screen.getByText("12,000 / 1,200")).toBeInTheDocument();

  const disableButtons = screen.getAllByRole("button", { name: "停用" });
  await userEvent.click(disableButtons[1]);
  expect(updateAdminUser).toHaveBeenCalledWith("central-csrf", "u-writer", { status: "disabled" });
  expect(await screen.findByRole("status")).toHaveTextContent("账号 writer1 已停用");
});

it("test_管理员新建账号并撤销邀请码", async () => {
  sessionStorage.setItem("shimo_admin_csrf", "central-csrf");
  render(<AdminApp />);
  expect(await screen.findByRole("heading", { name: "数据概览" })).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "账号管理" }));
  await userEvent.click(await screen.findByRole("button", { name: "新建账号" }));
  await userEvent.type(screen.getByLabelText("用户名"), "writer2");
  await userEvent.type(screen.getByLabelText("显示名 / 笔名"), "作者二号");
  await userEvent.type(screen.getByLabelText("初始密码"), "initial-pass-2");
  await userEvent.click(screen.getByRole("button", { name: "创建账号" }));
  expect(createAdminUser).toHaveBeenCalledWith("central-csrf", {
    username: "writer2",
    displayName: "作者二号",
    password: "initial-pass-2",
    role: "user",
    mustChangePassword: true,
  });

  await userEvent.click(screen.getByRole("button", { name: "邀请码" }));
  expect(await screen.findByText("SHIMO-INVITE-1")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("备注"), "第二位作者");
  await userEvent.click(screen.getByRole("button", { name: "创建邀请码" }));
  expect(createInvitation).toHaveBeenCalledWith("central-csrf", {
    note: "第二位作者",
    maxUses: 1,
    expiresAt: null,
  });

  await userEvent.click(await screen.findByRole("button", { name: "撤销" }));
  expect(revokeInvitation).toHaveBeenCalledWith("central-csrf", "inv-1");
});

it("test_修改注册设置与查看操作日志", async () => {
  sessionStorage.setItem("shimo_admin_csrf", "central-csrf");
  render(<AdminApp />);
  expect(await screen.findByRole("heading", { name: "数据概览" })).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "注册设置" }));
  await userEvent.click(await screen.findByLabelText(/开放自助注册/));
  await userEvent.click(screen.getByRole("button", { name: "保存设置" }));
  expect(saveRegistrationSettings).toHaveBeenCalledWith("central-csrf", "open");

  await userEvent.click(screen.getByRole("button", { name: "操作日志" }));
  expect(await screen.findByText("创建邀请码")).toBeInTheDocument();
  expect(screen.getByText("author")).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "登录记录" }));
  expect(await screen.findByText("登录成功")).toBeInTheDocument();
  expect(screen.getByText("用户名或密码错误")).toBeInTheDocument();
  expect(getAdminLoginAudit).toHaveBeenCalledWith({
    username: "",
    ok: "",
    start: "",
    end: "",
    limit: 50,
    offset: 0,
  });
});

it("test_普通账号登录后台被拒绝", async () => {
  vi.mocked(loginCentralAdmin).mockResolvedValue({ ...session, user: writerUser, csrfToken: "writer-csrf" });
  render(<AdminApp />);
  await screen.findByLabelText("用户名");
  expect(screen.getByRole("heading", { name: "拾墨 · 管理后台" })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("用户名"), "writer1");
  await userEvent.type(screen.getByLabelText("密码"), "initial-pass-1");
  await userEvent.click(screen.getByRole("button", { name: "登录" }));

  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("仅管理员账号可进入后台"));
  expect(logoutCentralAdmin).toHaveBeenCalledWith("writer-csrf");
  expect(sessionStorage.getItem("shimo_admin_csrf")).toBeNull();
  expect(screen.queryByRole("heading", { name: "数据概览" })).not.toBeInTheDocument();
});

it("test_独立版未初始化_管理后台不展示创建管理员表单", async () => {
  vi.mocked(getCentralConfig).mockResolvedValue({
    initialized: false,
    registrationMode: "open",
    setupAllowed: false,
  });
  render(<AdminApp />);

  expect(await screen.findByText(/独立版不开放管理员注册/)).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "拾墨 · 管理后台" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "初始化管理员账号" })).not.toBeInTheDocument();
});
