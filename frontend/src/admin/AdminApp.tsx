import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  AdminApiError,
  createAdminUser,
  createInvitation,
  getAdminAudit,
  getAdminOverview,
  getCentralConfig,
  getCentralMe,
  getRegistrationSettings,
  listAdminUsers,
  listInvitations,
  loginCentralAdmin,
  logoutCentralAdmin,
  resetAdminUserPassword,
  revokeInvitation,
  saveRegistrationSettings,
  exchangeAdminTicket,
  setupCentralAdmin,
  updateAdminUser,
} from "../api/centralAdmin";
import type { CentralAuthConfig, CentralUserView, RegistrationMode } from "../types/auth";
import type {
  AdminAuditView,
  AdminOverview,
  AdminUserView,
  InvitationView,
  RegistrationSettingsView,
} from "../types/admin";
import { AiAdminPanel } from "./AiAdminPanel";
import { formatNumber, formatTime } from "./format";
import { LoginAuditPanel } from "./LoginAuditPanel";

const CSRF_STORAGE_KEY = "shimo_admin_csrf";

type Phase = "loading" | "setup" | "login" | "ready";
type ViewKey = "overview" | "users" | "ai" | "invitations" | "settings" | "logins" | "audit";

const VIEW_LABELS: Record<ViewKey, string> = {
  overview: "数据概览",
  users: "账号管理",
  ai: "AI 模型",
  invitations: "邀请码",
  settings: "注册设置",
  logins: "登录记录",
  audit: "操作日志",
};

const ROLE_LABELS: Record<string, string> = { admin: "管理员", user: "普通用户" };
const STATUS_LABELS: Record<string, string> = { active: "正常", disabled: "已停用" };
const SIGNUP_LABELS: Record<string, string> = {
  admin: "后台开号",
  invite: "邀请码注册",
  open: "自助注册",
};
const INVITATION_STATUS_LABELS: Record<string, string> = {
  active: "可用",
  used: "已用完",
  revoked: "已撤销",
  expired: "已过期",
};
const AUDIT_ACTION_LABELS: Record<string, string> = {
  "user.create": "新建账号",
  "user.update": "修改账号",
  "user.reset_password": "重置密码",
  "invitation.create": "创建邀请码",
  "invitation.revoke": "撤销邀请码",
  "settings.registration": "修改注册设置",
  "model.channel.create": "新建模型通道",
  "model.channel.update": "修改模型通道",
  "model.channel.disable": "停用模型通道",
  "model.grant.approve": "通过模型申请",
  "model.grant.reject": "拒绝模型申请",
  "model.grant.update": "调整模型授权",
  "model.request.create": "提交模型申请",
  "model.request.reopen": "重新提交模型申请",
};
const REGISTRATION_LABELS: Record<RegistrationMode, string> = {
  invite: "邀请码注册",
  open: "开放自助注册",
  closed: "关闭注册",
};

function readCsrf(): string {
  try {
    return sessionStorage.getItem(CSRF_STORAGE_KEY) || "";
  } catch {
    return "";
  }
}

function writeCsrf(value: string): void {
  try {
    if (value) sessionStorage.setItem(CSRF_STORAGE_KEY, value);
    else sessionStorage.removeItem(CSRF_STORAGE_KEY);
  } catch {
    // ignore storage failures
  }
}

function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return "操作失败，请稍后重试";
}


export default function AdminApp() {
  const [phase, setPhase] = useState<Phase>("loading");
  const [config, setConfig] = useState<CentralAuthConfig | null>(null);
  const [user, setUser] = useState<CentralUserView | null>(null);
  const [csrf, setCsrf] = useState("");
  const [view, setView] = useState<ViewKey>("overview");
  const [aiUserFilter, setAiUserFilter] = useState("");
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [users, setUsers] = useState<AdminUserView[]>([]);
  const [invitations, setInvitations] = useState<InvitationView[]>([]);
  const [settings, setSettings] = useState<RegistrationSettingsView | null>(null);
  const [audit, setAudit] = useState<AdminAuditView[]>([]);
  const [auditLoadingMore, setAuditLoadingMore] = useState(false);
  const [loadingData, setLoadingData] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  // auth forms
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const fail = useCallback((e: unknown) => {
    if (e instanceof AdminApiError && (e.status === 401 || e.status === 403)) {
      writeCsrf("");
      setCsrf("");
      setUser(null);
      setPhase("login");
      setError(e.status === 403 ? "需要管理员账号才能访问后台" : "登录已失效，请重新登录");
      return;
    }
    setError(errorMessage(e));
  }, []);

  const refreshData = useCallback(async () => {
    setLoadingData(true);
    try {
      const [nextOverview, nextUsers, nextInvitations, nextSettings, nextAudit] = await Promise.all([
        getAdminOverview(),
        listAdminUsers(),
        listInvitations(),
        getRegistrationSettings(),
        getAdminAudit(100),
      ]);
      setOverview(nextOverview);
      setUsers(nextUsers);
      setInvitations(nextInvitations);
      setSettings(nextSettings);
      setAudit(nextAudit);
    } catch (e) {
      fail(e);
    } finally {
      setLoadingData(false);
    }
  }, [fail]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const cfg = await getCentralConfig();
        if (cancelled) return;
        setConfig(cfg);
        // 只有中心服务明确允许时才展示管理员初始化；独立版始终不开放。
        if (!cfg.initialized && cfg.setupAllowed === true) {
          setPhase("setup");
          return;
        }
        const ticket = new URLSearchParams(window.location.search).get("ticket");
        if (ticket) {
          // Strip the one-time ticket from the URL immediately so it cannot be
          // replayed from history, screenshots or referrer headers.
          const cleanUrl = new URL(window.location.href);
          cleanUrl.searchParams.delete("ticket");
          window.history.replaceState({}, "", cleanUrl.pathname + cleanUrl.search + cleanUrl.hash);
          try {
            const session = await exchangeAdminTicket(ticket);
            if (cancelled) return;
            if (session.user.role !== "admin") {
              throw new Error("当前账号不是管理员");
            }
            writeCsrf(session.csrfToken);
            setCsrf(session.csrfToken);
            setUser(session.user);
            setPhase("ready");
            return;
          } catch (caught) {
            if (cancelled) return;
            writeCsrf("");
            setError(errorMessage(caught));
          }
        }
        const savedCsrf = readCsrf();
        if (!savedCsrf) {
          setPhase("login");
          return;
        }
        try {
          const me = await getCentralMe();
          if (cancelled) return;
          if (me.role !== "admin") {
            writeCsrf("");
            setPhase("login");
            setError("当前账号不是管理员");
            return;
          }
          setCsrf(savedCsrf);
          setUser(me);
          setPhase("ready");
        } catch {
          if (cancelled) return;
          writeCsrf("");
          setPhase("login");
        }
      } catch (e) {
        if (cancelled) return;
        setPhase("login");
        setError(errorMessage(e));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (phase !== "ready" || !csrf) return;
    void refreshData();
  }, [phase, csrf, refreshData]);

  async function handleSetupSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (password !== confirmPassword) {
      setError("两次输入的密码不一致");
      return;
    }
    setBusy(true);
    try {
      const session = await setupCentralAdmin({ username, displayName, password });
      writeCsrf(session.csrfToken);
      setCsrf(session.csrfToken);
      setUser(session.user);
      setPassword("");
      setConfirmPassword("");
      setConfig({
        initialized: true,
        registrationMode: config?.registrationMode || "invite",
        setupAllowed: config?.setupAllowed ?? true,
      });
      setPhase("ready");
      setNotice("管理员账号已创建");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function handleLoginSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setNotice("");
    setBusy(true);
    try {
      const session = await loginCentralAdmin({ username, password });
      if (session.user.role !== "admin") {
        try {
          await logoutCentralAdmin(session.csrfToken);
        } catch {
          // ignore cleanup failure
        }
        setError("仅管理员账号可进入后台");
        return;
      }
      writeCsrf(session.csrfToken);
      setCsrf(session.csrfToken);
      setUser(session.user);
      setPassword("");
      setPhase("ready");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function handleLogout() {
    const current = csrf;
    writeCsrf("");
    setCsrf("");
    setUser(null);
    setPhase("login");
    setNotice("");
    setError("");
    if (current) {
      try {
        await logoutCentralAdmin(current);
      } catch {
        // cookie may already be gone
      }
    }
  }

  async function runAction(action: () => Promise<unknown>, successText = ""): Promise<boolean> {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      if (successText) setNotice(successText);
      await refreshData();
      return true;
    } catch (e) {
      fail(e);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function loadMoreAudit() {
    setAuditLoadingMore(true);
    try {
      const next = await getAdminAudit(100, audit.length);
      setAudit((current) => [...current, ...next]);
    } catch (e) {
      fail(e);
    } finally {
      setAuditLoadingMore(false);
    }
  }

  if (phase === "loading") {
    return (
      <div className="admin-auth-page">
        <div className="admin-auth-card">
          <h1>拾墨 · 管理后台</h1>
          <p className="admin-muted">正在检查登录状态…</p>
        </div>
      </div>
    );
  }

  if (phase === "setup" || phase === "login") {
    const isSetup = phase === "setup";
    const setupUnavailable = !isSetup && config !== null
      && !config.initialized && config.setupAllowed !== true;
    return (
      <div className="admin-auth-page">
        <form className="admin-auth-card" onSubmit={isSetup ? handleSetupSubmit : handleLoginSubmit}>
          <div className="admin-brand-mini">拾墨</div>
          <h1>{isSetup ? "初始化管理员账号" : "拾墨 · 管理后台"}</h1>
          <p className="admin-muted">
            {isSetup
              ? "首次使用需要先创建管理员账号，之后可在后台开通其他作者账号。"
              : setupUnavailable
                ? "尚未创建管理员账号。独立版不开放管理员注册，普通用户请直接在客户端注册使用。"
                : "使用管理员账号登录，管理账号、邀请码与注册设置。"}
          </p>
          {error && <div className="admin-alert admin-alert-error" role="alert">{error}</div>}
          <label htmlFor="admin-username">用户名</label>
          <input
            id="admin-username"
            value={username}
            autoComplete="username"
            onChange={(event) => setUsername(event.target.value)}
            required
          />
          {isSetup && (
            <>
              <label htmlFor="admin-display-name">笔名 / 显示名</label>
              <input
                id="admin-display-name"
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                required
              />
            </>
          )}
          <label htmlFor="admin-password">密码</label>
          <input
            id="admin-password"
            type="password"
            value={password}
            autoComplete={isSetup ? "new-password" : "current-password"}
            onChange={(event) => setPassword(event.target.value)}
            required
            minLength={isSetup ? 8 : 1}
          />
          {isSetup && (
            <>
              <label htmlFor="admin-confirm-password">确认密码</label>
              <input
                id="admin-confirm-password"
                type="password"
                value={confirmPassword}
                autoComplete="new-password"
                onChange={(event) => setConfirmPassword(event.target.value)}
                required
                minLength={8}
              />
            </>
          )}
          <button type="submit" className="admin-btn admin-btn-primary admin-btn-block" disabled={busy}>
            {busy ? "请稍候…" : isSetup ? "创建管理员账号" : "登录"}
          </button>
        </form>
      </div>
    );
  }

  return (
    <div className="admin-shell">
      <header className="admin-header">
        <div className="admin-brand">
          <span className="admin-brand-mark">拾墨</span>
          <span className="admin-brand-sub">管理后台</span>
        </div>
        <nav className="admin-tabs" aria-label="后台导航">
          {(Object.keys(VIEW_LABELS) as ViewKey[]).map((key) => (
            <button
              key={key}
              type="button"
              className={`admin-tab${view === key ? " is-active" : ""}`}
              onClick={() => setView(key)}
            >
              {VIEW_LABELS[key]}
            </button>
          ))}
        </nav>
        <div className="admin-header-user">
          <span>{user?.displayName || user?.username}</span>
          <button type="button" className="admin-btn" onClick={() => void handleLogout()}>
            退出登录
          </button>
        </div>
      </header>

      <main className="admin-main">
        {error && <div className="admin-alert admin-alert-error" role="alert">{error}</div>}
        {notice && <div className="admin-alert admin-alert-info" role="status">{notice}</div>}

        {view === "overview" && (
          <OverviewPanel overview={overview} loading={loadingData} onRefresh={() => void refreshData()} />
        )}
        {view === "users" && (
          <UsersPanel
            users={users}
            currentUserId={user?.id || ""}
            csrf={csrf}
            busy={busy}
            onRefresh={refreshData}
            runAction={runAction}
            fail={fail}
            setNotice={setNotice}
            onOpenAi={(userId) => {
              setAiUserFilter(userId);
              setView("ai");
            }}
          />
        )}
        {view === "ai" && (
          <AiAdminPanel
            key={aiUserFilter}
            csrf={csrf}
            busy={busy}
            users={users}
            initialUserId={aiUserFilter}
            runAction={runAction}
            fail={fail}
          />
        )}
        {view === "invitations" && (
          <InvitationsPanel
            invitations={invitations}
            csrf={csrf}
            busy={busy}
            runAction={runAction}
            setNotice={setNotice}
          />
        )}
        {view === "settings" && (
          <SettingsPanel
            settings={settings}
            csrf={csrf}
            busy={busy}
            runAction={runAction}
          />
        )}
        {view === "logins" && <LoginAuditPanel />}
        {view === "audit" && (
          <AuditPanel
            audit={audit}
            loading={loadingData}
            loadingMore={auditLoadingMore}
            onLoadMore={() => void loadMoreAudit()}
          />
        )}
      </main>
    </div>
  );
}

function OverviewPanel({
  overview,
  loading,
  onRefresh,
}: {
  overview: AdminOverview | null;
  loading: boolean;
  onRefresh: () => void;
}) {
  if (!overview) {
    return <p className="admin-muted">{loading ? "正在加载数据概览…" : "暂无概览数据"}</p>;
  }
  const cards: Array<{ label: string; value: string; hint?: string }> = [
    { label: "账号总数", value: formatNumber(overview.accountTotal) },
    { label: "启用账号", value: formatNumber(overview.accountActive) },
    { label: "今日新增账号", value: formatNumber(overview.accountNewToday) },
    { label: "今日活跃账号", value: formatNumber(overview.activeToday), hint: "今日有登录或操作" },
    { label: "近 7 日活跃", value: formatNumber(overview.activeLast7Days) },
    { label: "已上报统计账号", value: formatNumber(overview.reportedAccountCount) },
    { label: "离线账号", value: formatNumber(overview.staleAccountCount), hint: "超过 24 小时未上报" },
    { label: "作品总数", value: formatNumber(overview.workTotal), hint: "来自客户端上报" },
    { label: "章节总数", value: formatNumber(overview.chapterTotal), hint: "来自客户端上报" },
    { label: "累计字数", value: formatNumber(overview.wordTotal), hint: "来自客户端上报" },
    { label: "今日写作字数", value: formatNumber(overview.todayWordTotal), hint: "来自客户端上报" },
    { label: "今日 AI 调用", value: formatNumber(overview.aiCallsToday), hint: "中心 AI 网关计量" },
    { label: "本月 AI 调用", value: formatNumber(overview.aiCallsMonth) },
    {
      label: "本月 AI 失败率",
      value: overview.aiCallsMonth > 0
        ? `${((overview.aiFailedMonth / overview.aiCallsMonth) * 100).toFixed(1)}%`
        : "0.0%",
      hint: `失败 ${formatNumber(overview.aiFailedMonth)} 次`,
    },
    { label: "本月 AI Token", value: formatNumber(overview.aiTokensMonth) },
    { label: "今日 AI 预估费用", value: `¥${overview.aiCostToday.toFixed(4)}` },
    { label: "本月 AI 预估费用", value: `¥${overview.aiCostMonth.toFixed(4)}` },
    { label: "近 7 日 AI 预估费用", value: `¥${overview.aiCost7Days.toFixed(4)}` },
  ];
  return (
    <section>
      <div className="admin-section-head">
        <div>
          <h2>数据概览</h2>
          <p className="admin-muted">
            后台只汇总客户端上报的数字统计与中心 AI 用量计量，不包含作品正文与提示词；最近上报时间：{formatTime(overview.lastReportedAt)}
          </p>
        </div>
        <button type="button" className="admin-btn" onClick={onRefresh} disabled={loading}>
          {loading ? "刷新中…" : "刷新数据"}
        </button>
      </div>
      <div className="admin-stat-grid">
        {cards.map((card) => (
          <div className="admin-stat-card" key={card.label}>
            <div className="admin-stat-label">{card.label}</div>
            <div className="admin-stat-value">{card.value}</div>
            {card.hint && <div className="admin-stat-hint">{card.hint}</div>}
          </div>
        ))}
      </div>
      <p className="admin-muted admin-server-time">服务器时间：{formatTime(overview.serverTime)}</p>
    </section>
  );
}

function UsersPanel({
  users,
  currentUserId,
  csrf,
  busy,
  onRefresh,
  runAction,
  fail,
  setNotice,
  onOpenAi,
}: {
  users: AdminUserView[];
  currentUserId: string;
  csrf: string;
  busy: boolean;
  onRefresh: () => Promise<void>;
  runAction: (action: () => Promise<unknown>, successText?: string) => Promise<boolean>;
  fail: (error: unknown) => void;
  setNotice: (text: string) => void;
  onOpenAi: (userId: string) => void;
}) {
  const [showCreate, setShowCreate] = useState(false);
  const [newUsername, setNewUsername] = useState("");
  const [newDisplayName, setNewDisplayName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<"user" | "admin">("user");
  const [newMustChange, setNewMustChange] = useState(true);
  const [editingId, setEditingId] = useState("");
  const [editDisplayName, setEditDisplayName] = useState("");
  const [editRole, setEditRole] = useState<"user" | "admin">("user");
  const [editStatus, setEditStatus] = useState<"active" | "disabled">("active");
  const [resettingId, setResettingId] = useState("");

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    const ok = await runAction(
      () => createAdminUser(csrf, {
        username: newUsername.trim(),
        displayName: newDisplayName.trim(),
        password: newPassword,
        role: newRole,
        mustChangePassword: newMustChange,
      }),
      `账号 ${newUsername.trim()} 已创建`,
    );
    if (ok) {
      setNewUsername("");
      setNewDisplayName("");
      setNewPassword("");
      setNewRole("user");
      setNewMustChange(true);
      setShowCreate(false);
    }
  }

  async function handleToggleStatus(item: AdminUserView) {
    const nextStatus = item.user.status === "active" ? "disabled" : "active";
    if (
      nextStatus === "disabled"
      && !window.confirm(`确认停用账号 ${item.user.username}？停用后该账号将立即无法继续登录和调用 AI。`)
    ) {
      return;
    }
    await runAction(
      () => updateAdminUser(csrf, item.user.id, { status: nextStatus }),
      `账号 ${item.user.username} 已${nextStatus === "disabled" ? "停用" : "启用"}`,
    );
  }

  async function handleResetPassword(item: AdminUserView) {
    if (!window.confirm(`确认重置 ${item.user.username} 的密码？将生成临时密码并要求首次登录修改。`)) {
      return;
    }
    setResettingId(item.user.id);
    try {
      const result = await resetAdminUserPassword(csrf, item.user.id);
      setNotice(`已重置 ${item.user.username} 的密码，临时密码：${result.temporaryPassword}（请转交本人）`);
      await onRefresh();
    } catch (e) {
      fail(e);
    } finally {
      setResettingId("");
    }
  }

  function startEdit(item: AdminUserView) {
    setEditingId(item.user.id);
    setEditDisplayName(item.user.displayName);
    setEditRole(item.user.role);
    setEditStatus(item.user.status);
  }

  async function saveEdit(item: AdminUserView) {
    const ok = await runAction(
      () => updateAdminUser(csrf, item.user.id, {
        displayName: editDisplayName.trim(),
        role: editRole,
        status: editStatus,
      }),
      "账号信息已更新",
    );
    if (ok) setEditingId("");
  }

  return (
    <section>
      <div className="admin-section-head">
        <div>
          <h2>账号管理</h2>
          <p className="admin-muted">
            开号后作者可在各自电脑上登录；管理员无法查看其他作者的作品正文。统计数字来自客户端上报。
          </p>
        </div>
        <div className="admin-actions-row">
          <button type="button" className="admin-btn admin-btn-primary" onClick={() => setShowCreate((v) => !v)}>
            {showCreate ? "收起" : "新建账号"}
          </button>
          <button type="button" className="admin-btn" onClick={() => void onRefresh()} disabled={busy}>
            刷新
          </button>
        </div>
      </div>

      {showCreate && (
        <form className="admin-card admin-form-grid" onSubmit={handleCreate}>
          <div>
            <label htmlFor="new-username">用户名</label>
            <input
              id="new-username"
              value={newUsername}
              onChange={(event) => setNewUsername(event.target.value)}
              required
              minLength={3}
              maxLength={32}
            />
          </div>
          <div>
            <label htmlFor="new-display-name">显示名 / 笔名</label>
            <input
              id="new-display-name"
              value={newDisplayName}
              onChange={(event) => setNewDisplayName(event.target.value)}
              required
              maxLength={50}
            />
          </div>
          <div>
            <label htmlFor="new-user-password">初始密码</label>
            <input
              id="new-user-password"
              type="password"
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
              required
              minLength={8}
              maxLength={128}
            />
          </div>
          <div>
            <label htmlFor="new-user-role">角色</label>
            <select
              id="new-user-role"
              value={newRole}
              onChange={(event) => setNewRole(event.target.value as "user" | "admin")}
            >
              <option value="user">普通用户</option>
              <option value="admin">管理员</option>
            </select>
          </div>
          <label className="admin-check admin-form-span">
            <input
              type="checkbox"
              checked={newMustChange}
              onChange={(event) => setNewMustChange(event.target.checked)}
            />
            首次登录强制修改密码（推荐）
          </label>
          <div className="admin-form-span admin-actions-row">
            <button type="submit" className="admin-btn admin-btn-primary" disabled={busy}>
              创建账号
            </button>
            <button type="button" className="admin-btn" onClick={() => setShowCreate(false)}>
              取消
            </button>
          </div>
        </form>
      )}

      <div className="admin-table-wrap">
        <table className="admin-table">
          <thead>
            <tr>
              <th>账号</th>
              <th>角色 / 状态</th>
              <th>来源</th>
              <th>作品 / 章节</th>
              <th>累计字数 / 今日</th>
              <th>已开通 AI 模型</th>
              <th>最近上报</th>
              <th>最近登录</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {users.length === 0 && (
              <tr>
                <td colSpan={9} className="admin-empty">还没有账号</td>
              </tr>
            )}
            {users.map((item) => {
              const u = item.user;
              const stats = item.stats;
              const editing = editingId === u.id;
              return (
                <tr key={u.id}>
                  <td>
                    {editing ? (
                      <input
                        aria-label="修改显示名"
                        value={editDisplayName}
                        onChange={(event) => setEditDisplayName(event.target.value)}
                      />
                    ) : (
                      <>
                        <div className="admin-cell-strong">{u.displayName}</div>
                        <div className="admin-muted">@{u.username}{u.id === currentUserId ? "（我）" : ""}</div>
                        <div className="admin-muted admin-small">创建于 {formatTime(u.createdAt)}</div>
                      </>
                    )}
                  </td>
                  <td>
                    {editing ? (
                      <div className="admin-edit-stack">
                        <select
                          aria-label="修改角色"
                          value={editRole}
                          onChange={(event) => setEditRole(event.target.value as "user" | "admin")}
                        >
                          <option value="user">普通用户</option>
                          <option value="admin">管理员</option>
                        </select>
                        <select
                          aria-label="修改状态"
                          value={editStatus}
                          onChange={(event) => setEditStatus(event.target.value as "active" | "disabled")}
                        >
                          <option value="active">正常</option>
                          <option value="disabled">已停用</option>
                        </select>
                      </div>
                    ) : (
                      <>
                        <span className={`admin-badge ${u.role === "admin" ? "is-admin" : ""}`}>
                          {ROLE_LABELS[u.role] || u.role}
                        </span>
                        <span className={`admin-badge ${u.status === "active" ? "is-ok" : "is-danger"}`}>
                          {STATUS_LABELS[u.status] || u.status}
                        </span>
                        {u.mustChangePassword && <div className="admin-muted admin-small">待改密</div>}
                      </>
                    )}
                  </td>
                  <td>{SIGNUP_LABELS[u.signupSource] || u.signupSource}</td>
                  <td>
                    {stats ? `${formatNumber(stats.workCount)} / ${formatNumber(stats.chapterCount)}` : "未上报"}
                  </td>
                  <td>
                    {stats ? `${formatNumber(stats.totalWords)} / ${formatNumber(stats.todayWords)}` : "未上报"}
                  </td>
                  <td>
                    <button type="button" className="admin-btn admin-btn-sm"
                      onClick={() => onOpenAi(u.id)}>
                      {item.activeModelCount} 个 · 模型与用量
                    </button>
                  </td>
                  <td>
                    {stats ? (
                      <>
                        <div>{formatTime(stats.reportedAt)}</div>
                        {stats.clientVersion && (
                          <div className="admin-muted admin-small">v{stats.clientVersion}</div>
                        )}
                      </>
                    ) : "—"}
                  </td>
                  <td>{formatTime(u.lastLoginAt)}</td>
                  <td>
                    <div className="admin-row-actions">
                      {editing ? (
                        <>
                          <button type="button" className="admin-btn admin-btn-primary admin-btn-sm" disabled={busy} onClick={() => void saveEdit(item)}>
                            保存
                          </button>
                          <button type="button" className="admin-btn admin-btn-sm" onClick={() => setEditingId("")}>
                            取消
                          </button>
                        </>
                      ) : (
                        <>
                          <button type="button" className="admin-btn admin-btn-sm" onClick={() => startEdit(item)}>
                            编辑
                          </button>
                          <button type="button" className="admin-btn admin-btn-sm" disabled={busy} onClick={() => void handleToggleStatus(item)}>
                            {u.status === "active" ? "停用" : "启用"}
                          </button>
                          <button type="button" className="admin-btn admin-btn-sm" disabled={busy || resettingId === u.id} onClick={() => void handleResetPassword(item)}>
                            {resettingId === u.id ? "重置中…" : "重置密码"}
                          </button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function InvitationsPanel({
  invitations,
  csrf,
  busy,
  runAction,
  setNotice,
}: {
  invitations: InvitationView[];
  csrf: string;
  busy: boolean;
  runAction: (action: () => Promise<unknown>, successText?: string) => Promise<boolean>;
  setNotice: (text: string) => void;
}) {
  const [note, setNote] = useState("");
  const [maxUses, setMaxUses] = useState(1);
  const [expiresDays, setExpiresDays] = useState("");

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    let expiresAt: string | null = null;
    const days = Number(expiresDays);
    if (expiresDays.trim() && Number.isFinite(days) && days > 0) {
      expiresAt = new Date(Date.now() + days * 24 * 3600 * 1000).toISOString();
    }
    const ok = await runAction(
      () => createInvitation(csrf, { note: note.trim(), maxUses: Number(maxUses) || 1, expiresAt }),
      "邀请码已创建",
    );
    if (ok) {
      setNote("");
      setMaxUses(1);
      setExpiresDays("");
    }
  }

  async function copyCode(code: string) {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(code);
        setNotice(`邀请码 ${code} 已复制`);
        return;
      }
    } catch {
      // fall through
    }
    setNotice(`邀请码：${code}`);
  }

  return (
    <section>
      <div className="admin-section-head">
        <div>
          <h2>邀请码管理</h2>
          <p className="admin-muted">邀请码撤销或过期后立即无法用于注册。</p>
        </div>
      </div>
      <form className="admin-card admin-form-grid" onSubmit={handleCreate}>
        <div>
          <label htmlFor="invite-note">备注</label>
          <input
            id="invite-note"
            value={note}
            maxLength={100}
            placeholder="例如：给某位作者"
            onChange={(event) => setNote(event.target.value)}
          />
        </div>
        <div>
          <label htmlFor="invite-max-uses">可使用次数</label>
          <input
            id="invite-max-uses"
            type="number"
            min={1}
            max={100}
            value={maxUses}
            onChange={(event) => setMaxUses(Number(event.target.value))}
          />
        </div>
        <div>
          <label htmlFor="invite-expires">有效天数（留空为不过期）</label>
          <input
            id="invite-expires"
            type="number"
            min={1}
            value={expiresDays}
            placeholder="例如 7"
            onChange={(event) => setExpiresDays(event.target.value)}
          />
        </div>
        <div className="admin-form-span">
          <button type="submit" className="admin-btn admin-btn-primary" disabled={busy}>
            创建邀请码
          </button>
        </div>
      </form>
      <div className="admin-table-wrap">
        <table className="admin-table">
          <thead>
            <tr>
              <th>邀请码</th>
              <th>备注</th>
              <th>状态</th>
              <th>使用情况</th>
              <th>过期时间</th>
              <th>创建时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {invitations.length === 0 && (
              <tr>
                <td colSpan={7} className="admin-empty">还没有邀请码</td>
              </tr>
            )}
            {invitations.map((invitation) => (
              <tr key={invitation.id}>
                <td>
                  <button type="button" className="admin-code" onClick={() => void copyCode(invitation.code)} title="点击复制">
                    {invitation.code}
                  </button>
                </td>
                <td>{invitation.note || "—"}</td>
                <td>
                  <span className={`admin-badge ${invitation.status === "active" ? "is-ok" : "is-muted"}`}>
                    {INVITATION_STATUS_LABELS[invitation.status] || invitation.status}
                  </span>
                </td>
                <td>{invitation.usedCount} / {invitation.maxUses}</td>
                <td>{formatTime(invitation.expiresAt)}</td>
                <td>{formatTime(invitation.createdAt)}</td>
                <td>
                  {invitation.status === "active" ? (
                    <button
                      type="button"
                      className="admin-btn admin-btn-sm admin-btn-danger"
                      disabled={busy}
                      onClick={() => void runAction(() => revokeInvitation(csrf, invitation.id), "邀请码已撤销")}
                    >
                      撤销
                    </button>
                  ) : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function SettingsPanel({
  settings,
  csrf,
  busy,
  runAction,
}: {
  settings: RegistrationSettingsView | null;
  csrf: string;
  busy: boolean;
  runAction: (action: () => Promise<unknown>, successText?: string) => Promise<boolean>;
}) {
  const [mode, setMode] = useState<RegistrationMode>(settings?.registrationMode || "invite");
  useEffect(() => {
    if (settings) setMode(settings.registrationMode);
  }, [settings]);

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    await runAction(() => saveRegistrationSettings(csrf, mode), "注册设置已保存");
  }

  return (
    <section>
      <div className="admin-section-head">
        <div>
          <h2>注册设置</h2>
          <p className="admin-muted">控制作者能否自助注册。已有账号登录不受影响。</p>
        </div>
      </div>
      <form className="admin-card" onSubmit={handleSave}>
        {(["invite", "open", "closed"] as RegistrationMode[]).map((value) => (
          <label key={value} className="admin-radio-row">
            <input
              type="radio"
              name="registration-mode"
              value={value}
              checked={mode === value}
              onChange={() => setMode(value)}
            />
            <span>
              <strong>{REGISTRATION_LABELS[value]}</strong>
              <span className="admin-muted">
                {value === "invite" && "需要管理员生成的邀请码才能注册（推荐）"}
                {value === "open" && "任何人都可以自助注册账号"}
                {value === "closed" && "关闭注册，仅管理员可在后台开号"}
              </span>
            </span>
          </label>
        ))}
        <button type="submit" className="admin-btn admin-btn-primary" disabled={busy}>
          保存设置
        </button>
      </form>
    </section>
  );
}

function AuditPanel({
  audit,
  loading,
  loadingMore,
  onLoadMore,
}: {
  audit: AdminAuditView[];
  loading: boolean;
  loadingMore: boolean;
  onLoadMore: () => void;
}) {
  return (
    <section>
      <div className="admin-section-head">
        <div>
          <h2>操作日志</h2>
          <p className="admin-muted">记录管理员开号、改密、邀请码、模型授权与注册设置等关键操作。</p>
        </div>
      </div>
      <div className="admin-table-wrap">
        <table className="admin-table">
          <thead>
            <tr>
              <th>时间</th>
              <th>操作人</th>
              <th>操作</th>
              <th>对象</th>
              <th>详情</th>
            </tr>
          </thead>
          <tbody>
            {audit.length === 0 && (
              <tr>
                <td colSpan={5} className="admin-empty">{loading ? "加载中…" : "暂无操作记录"}</td>
              </tr>
            )}
            {audit.map((entry) => (
              <tr key={entry.id}>
                <td>{formatTime(entry.createdAt)}</td>
                <td>{entry.actorUsername || entry.actorId || "—"}</td>
                <td>{AUDIT_ACTION_LABELS[entry.action] || entry.action}</td>
                <td>{entry.targetType ? `${entry.targetType}${entry.targetId ? ` · ${entry.targetId}` : ""}` : "—"}</td>
                <td>{entry.detail || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {audit.length > 0 && audit.length % 100 === 0 && (
        <div className="admin-actions-row admin-pagination">
          <button
            type="button"
            className="admin-btn admin-btn-sm"
            disabled={loadingMore}
            onClick={onLoadMore}
          >
            {loadingMore ? "正在加载…" : "加载更早记录"}
          </button>
        </div>
      )}
    </section>
  );
}