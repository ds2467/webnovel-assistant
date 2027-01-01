import { useEffect, useRef, useState } from "react";
import { ApiError, WorkbenchApi } from "./api/client";
import { autoLoginAccount, getAuthStatus, logoutAccount } from "./api/auth";
import { AccountMenu, ForcedPasswordScreen } from "./components/AccountMenu";
import { AnalysisModule } from "./components/AnalysisModule";
import { AuthScreen } from "./components/AuthScreen";
import { CreativeModule } from "./components/CreativeModule";
import { KnowledgeModule } from "./components/KnowledgeModule";
import { ModelSettingsModule } from "./components/ModelSettingsModule";
import { ModuleNav, type StudioModule } from "./components/ModuleNav";
import type { OpenWorkResult } from "./components/NewWorkDialog";
import { PromptModule } from "./components/PromptModule";
import { UpdateGate } from "./components/UpdateGate";
import { Workbench } from "./components/Workbench";
import { WorksModule } from "./components/WorksModule";
import {
  clearPreferenceSink, hydratePreferences, resetLocalPreferencesCache, setPreferenceSink,
} from "./lib/preferences";
import { connectShell, type ShellBridge } from "./shell";
import type {
  DocumentImportInput, Project, ProjectMetadataInput, ProjectSummary, SessionInfo,
  ShellBootstrap,
} from "./types";
import type { CentralUserView, LocalAuthStatus } from "./types/auth";
import { messageOf } from "./lib/errors";
import { signedInStatus } from "./lib/authStatus";

// 自动登录成功后短暂冷却：避免刚自动登录就被 401 时进入反复登录循环。
const AUTO_LOGIN_GUARD_MS = 30_000;

/**
 * Studio shell: global module rail (作品 / 创意 / 技能 / 知识卡) + one stage.
 * The existing Workbench stays mounted (hidden) while other modules are shown
 * so switching modules never drops editor state for the open work.
 */
export default function App() {
  const [shell, setShell] = useState<ShellBridge | null>(null);
  const [api, setApi] = useState<WorkbenchApi | null>(null);
  const [bootstrap, setBootstrap] = useState<ShellBootstrap | null>(null);
  const [authStatus, setAuthStatus] = useState<LocalAuthStatus | null>(null);
  const [user, setUser] = useState<CentralUserView | null>(null);
  const [project, setProject] = useState<Project | null>(null);
  const [session, setSession] = useState<SessionInfo | null>(null);
  // Remounting the workbench after a project switch closes all overlay dialogs
  // (backup/export/bible/...) that would otherwise stay open over the newly
  // opened restored copy.
  const [workbenchKey, setWorkbenchKey] = useState(0);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [module, setModule] = useState<StudioModule>("works");
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // The mounted workbench registers its flush/save hook here so a project
  // switch can finish pending edits before the old page token is replaced.
  const leaveGuardRef = useRef<(() => Promise<boolean>) | null>(null);
  const mountedRef = useRef(true);
  const autoLoginRef = useRef({ busy: false, guardUntil: 0, blocked: false });
  const [autoLoginPending, setAutoLoginPending] = useState(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const loadWorkspaceData = async (client: WorkbenchApi) => {
    // 多账号共用同一台电脑时，先清掉上一个账号的浏览器缓存再灌入当前账号偏好。
    resetLocalPreferencesCache();
    // 桌面端 WebView 以 private_mode + 随机端口运行，localStorage 重启即空：
    // 先把后端落盘的界面偏好灌进本次会话缓存，再开放给界面读取。
    try {
      hydratePreferences(await client.getPreferences());
    } catch {
      // 首次启动或偏好文件损坏：本次按默认偏好渲染，不阻断进入工作台。
    }
    setPreferenceSink(client);
    try {
      const registered = await client.listProjects();
      setProjects(registered);
    } catch {
      setError("已有作品列表读取失败，请稍后重试，或直接新建作品。");
    }
  };

  useEffect(() => {
    let active = true;
    const bootstrapApp = async () => {
      try {
        const bridge = await connectShell();
        const credentials = await bridge.getBootstrap();
        if (!active) return;
        const client = new WorkbenchApi(credentials);
        let status = await getAuthStatus(credentials);
        if (!active) return;
        let activeUser = status.appMode === "client" && status.authenticated && status.user
          ? status.user
          : null;
        if (
          status.appMode === "client"
          && !activeUser
          && status.autoLoginAvailable
          && status.centralAvailable
          && status.clientSupported !== false
        ) {
          try {
            activeUser = await autoLoginAccount(credentials);
            if (!active) return;
            status = signedInStatus(status, activeUser) ?? status;
            autoLoginRef.current.guardUntil = Date.now() + AUTO_LOGIN_GUARD_MS;
          } catch {
            if (!active) return;
            status = { ...status, autoLoginAvailable: false };
          }
        }
        setShell(bridge);
        setApi(client);
        setBootstrap(credentials);
        setAuthStatus(status);
        if (status.appMode === "client") {
          if (!activeUser) return;
          setUser(activeUser);
          if (activeUser.mustChangePassword) return;
        }
        await loadWorkspaceData(client);
      } catch {
        if (active) setError("无法连接本地桌面服务，请重新启动创作工作台。");
      }
    };
    void bootstrapApp();
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const onUnauthorized = () => {
      if (!authStatus || authStatus.appMode !== "client") return;
      autoLoginRef.current.busy = false;
      setAutoLoginPending(false);
      setUser(null);
      setAuthStatus((current) => current ? {
        ...current, authenticated: false, user: null,
      } : current);
      setProject(null);
      setSession(null);
      setProjects([]);
      setEditing(false);
      setModule("works");
      clearPreferenceSink();
      resetLocalPreferencesCache();
    };
    window.addEventListener("shimo-unauthorized", onUnauthorized);
    return () => window.removeEventListener("shimo-unauthorized", onUnauthorized);
  }, [authStatus?.appMode]);

  const refreshAuthStatus = async (): Promise<LocalAuthStatus | null> => {
    if (!bootstrap) return null;
    try {
      const status = await getAuthStatus(bootstrap);
      setAuthStatus(status);
      if (status.appMode === "client" && status.authenticated && status.user) {
        setUser(status.user);
        if (api && !status.user.mustChangePassword) await loadWorkspaceData(api);
      }
      return status;
    } catch {
      return null;
    }
  };

  // 进入登录页（启动后或会话失效）时读取自动登录 cookie 尝试一次。
  useEffect(() => {
    if (!bootstrap || !api || !authStatus || user) return;
    if (authStatus.appMode !== "client") return;
    if (!authStatus.autoLoginAvailable || !authStatus.centralAvailable) return;
    if (authStatus.clientSupported === false) return;
    const state = autoLoginRef.current;
    if (state.busy || state.blocked || Date.now() < state.guardUntil) return;
    state.busy = true;
    setAutoLoginPending(true);
    void (async () => {
      try {
        const restored = await autoLoginAccount(bootstrap);
        if (!mountedRef.current) return;
        autoLoginRef.current.guardUntil = Date.now() + AUTO_LOGIN_GUARD_MS;
        setUser(restored);
        setAuthStatus((current) => signedInStatus(current, restored));
        if (!restored.mustChangePassword) await loadWorkspaceData(api);
      } catch {
        if (!mountedRef.current) return;
        setAuthStatus((current) => current ? {
          ...current, authenticated: false, user: null, autoLoginAvailable: false,
        } : current);
      } finally {
        autoLoginRef.current.busy = false;
        if (mountedRef.current) setAutoLoginPending(false);
      }
    })();
  }, [bootstrap, api, authStatus, user]);

  const handleAuthenticated = async (nextUser: CentralUserView) => {
    autoLoginRef.current.guardUntil = 0;
    autoLoginRef.current.blocked = false;
    setUser(nextUser);
    setAuthStatus((current) => signedInStatus(current, nextUser));
    if (nextUser.mustChangePassword) return;
    if (api) await loadWorkspaceData(api);
  };

  const handlePasswordChanged = async (nextUser: CentralUserView) => {
    autoLoginRef.current.blocked = false;
    setUser(nextUser);
    setAuthStatus((current) => signedInStatus(current, nextUser));
    if (api) await loadWorkspaceData(api);
  };

  const handleLogout = async () => {
    autoLoginRef.current.guardUntil = Date.now() + AUTO_LOGIN_GUARD_MS;
    // 退出后本会话内禁止自动登录兜底：即便退出请求失败、cookie 没删掉，
    // 也不把刚退出的账号在后续状态刷新后自动登回去，直到用户再次手动登录。
    autoLoginRef.current.blocked = true;
    setAutoLoginPending(false);
    if (bootstrap) {
      try {
        await logoutAccount(bootstrap);
      } catch {
        // 本地退出优先；即使中心服务不可用也清理界面登录态。
      }
    }
    setUser(null);
    setAuthStatus((current) => current ? {
      ...current, authenticated: false, user: null, autoLoginAvailable: false,
    } : current);
    setProject(null);
    setSession(null);
    setProjects([]);
    setEditing(false);
    setModule("works");
    setWorkbenchKey((value) => value + 1);
    setError("");
    clearPreferenceSink();
    resetLocalPreferencesCache();
  };

  const refreshProjects = async (client: WorkbenchApi) => {
    try {
      setProjects(await client.listProjects());
    } catch {
      // 列表刷新只是缓存；失败不影响当前作品与写作。
    }
  };

  /** Rename a shelf work (display name only; the folder path is untouched). */
  const renameWork = async (summary: ProjectSummary, name: string): Promise<OpenWorkResult> => {
    if (!api) return { ok: false, message: "本地服务尚未就绪。" };
    try {
      const updated = await api.renameProject(summary.projectId, name);
      setProjects((current) => current.map((item) =>
        item.projectId === updated.projectId ? { ...item, ...updated } : item));
      setProject((current) =>
        current && current.projectId === updated.projectId ? { ...current, name: updated.name } : current);
      return { ok: true };
    } catch (caught) {
      return { ok: false, message: messageOf(caught, "重命名失败，请稍后重试。") };
    }
  };

  /** Apply a metadata summary to the shelf list and the open project's name. */
  const applyProjectSummary = (updated: ProjectSummary) => {
    setProjects((current) => current.map((item) =>
      item.projectId === updated.projectId ? { ...item, ...updated } : item));
    setProject((current) =>
      current && current.projectId === updated.projectId ? { ...current, name: updated.name } : current);
  };

  /** Edit work metadata (name / description / tags / target words) atomically. */
  const updateMeta = async (
    summary: ProjectSummary,
    payload: ProjectMetadataInput,
  ): Promise<OpenWorkResult> => {
    if (!api) return { ok: false, message: "本地服务尚未就绪。" };
    try {
      const updated = await api.updateProjectMetadata(summary.projectId, payload);
      applyProjectSummary(updated);
      return { ok: true };
    } catch (caught) {
      return { ok: false, message: messageOf(caught, "作品信息保存失败，请稍后重试。") };
    }
  };

  /** Pin / archive state is app-level shelf data; the backend also orders pinned works. */
  const updateShelf = async (
    summary: ProjectSummary,
    patch: { pinned?: boolean; archived?: boolean },
  ): Promise<OpenWorkResult> => {
    if (!api) return { ok: false, message: "本地服务尚未就绪。" };
    try {
      await api.updateShelfState(summary.projectId, patch);
      setProjects(await api.listProjects());
      return { ok: true };
    } catch (caught) {
      return { ok: false, message: messageOf(caught, "书架状态未能保存，请稍后重试。") };
    }
  };

  /** Remove a work from the shelf; deleting local files requires the exact name. */
  const deleteWork = async (
    summary: ProjectSummary,
    options: { deleteFiles: boolean; confirmName: string },
  ): Promise<OpenWorkResult> => {
    if (!api) return { ok: false, message: "本地服务尚未就绪。" };
    setBusy(true);
    try {
      if (project?.projectId === summary.projectId) {
        const blocked = await ensureLeaveSafe();
        if (blocked) return { ok: false, message: blocked };
      }
      await api.deleteProject(summary.projectId, { confirmation: "确认删除", ...options });
      setProjects((current) => current.filter((item) => item.projectId !== summary.projectId));
      if (project?.projectId === summary.projectId) {
        setProject(null);
        setSession(null);
        setWorkbenchKey((value) => value + 1);
        setEditing(false);
        setModule("works");
      }
      return { ok: true };
    } catch (caught) {
      return { ok: false, message: messageOf(caught, "删除失败，请稍后重试。") };
    } finally {
      setBusy(false);
    }
  };

  const fetchOverview = async (summary: ProjectSummary) => {
    if (!api) return { ok: false as const, message: "本地服务尚未就绪。" };
    try {
      return { ok: true as const, overview: await api.getProjectOverview(summary.projectId) };
    } catch (caught) {
      return { ok: false as const, message: messageOf(caught, "作品信息读取失败，请稍后重试。") };
    }
  };

  const activate = (client: WorkbenchApi, opened: Project, openedSession: SessionInfo) => {
    setSession(openedSession);
    setProject(opened);
    setWorkbenchKey((value) => value + 1);
    setModule("works");
    setEditing(true);
    setError("");
    void refreshProjects(client);
  };

  /** Flush/save the open chapter before a switch rotates the session token. */
  const ensureLeaveSafe = async (): Promise<string | null> => {
    const guard = leaveGuardRef.current;
    if (!project || !guard) return null;
    try {
      return await guard()
        ? null
        : "当前章节尚未安全保存或存在版本冲突，请先处理写作台状态提示后再切换作品。";
    } catch {
      return "切换前保存失败，已取消切换作品，请检查上方状态提示后重试。";
    }
  };

  /** Create or reopen a local project directory, then enter its workbench. */
  const openProject = async (root: string, name: string): Promise<OpenWorkResult> => {
    if (!api) return { ok: false, message: "本地服务尚未就绪。" };
    setBusy(true);
    try {
      const blocked = await ensureLeaveSafe();
      if (blocked) return { ok: false, message: blocked };
      const opened = await api.createProject(root, name);
      const openedSession = await api.openSession(opened.projectId);
      activate(api, opened, openedSession);
      return { ok: true };
    } catch {
      return { ok: false, message: "书库未能打开，请确认目录有效且具有写入权限。" };
    } finally {
      setBusy(false);
    }
  };

  const openWork = async (summary: ProjectSummary): Promise<OpenWorkResult> => {
    if (project && project.projectId === summary.projectId) {
      setModule("works");
      setEditing(true);
      return { ok: true };
    }
    return openProject(summary.root, summary.name);
  };

  /** Create a work from an imported TXT / Markdown / DOCX book: register dir, open session, import chapters. */
  const importTxt = async (
    root: string, name: string, payload: DocumentImportInput,
  ): Promise<OpenWorkResult> => {
    if (!api) return { ok: false, message: "本地服务尚未就绪。" };
    const previousSession = api.session;
    setBusy(true);
    try {
      const blocked = await ensureLeaveSafe();
      if (blocked) return { ok: false, message: blocked };
      const opened = await api.createProject(root, name);
      const openedSession = await api.openSession(opened.projectId);
      await api.importDocument(opened.projectId, payload);
      activate(api, opened, openedSession);
      return { ok: true };
    } catch (caught) {
      api.session = previousSession;
      const message = caught instanceof ApiError && /[\u4e00-\u9fff]/.test(caught.message)
        ? caught.message : "导入失败，请检查文件格式与书库目录后重试。";
      return { ok: false, message };
    } finally {
      setBusy(false);
    }
  };

  const refreshSession = async () => {
    if (!api || !project) return;
    setSession(await api.openSession(project.projectId));
  };

  const continueEditing = () => {
    if (!project) return;
    setModule("works");
    setEditing(true);
  };

  /**
   * 切换作品：和作品库「打开」走同一条保存-轮换会话链路。
   * 当前作品直接返回成功；找不到（列表已变化）时给出可读提示。
   */
  const switchWork = async (projectId: string): Promise<OpenWorkResult> => {
    if (project && project.projectId === projectId) return { ok: true };
    const summary = projects.find((item) => item.projectId === projectId);
    if (!summary) return { ok: false, message: "作品列表已变化，请返回作品库重新选择。" };
    return openWork(summary);
  };

  /** 只改当前作品的显示名（目录不动），同步书架与顶栏。 */
  const renameCurrentProject = async (name: string): Promise<OpenWorkResult> => {
    if (!project) return { ok: false, message: "当前没有打开的作品。" };
    const summary = projects.find((item) => item.projectId === project.projectId);
    if (!summary) return { ok: false, message: "作品列表尚未就绪，请稍后重试。" };
    return renameWork(summary, name);
  };

  const selectModule = (next: StudioModule) => {
    // 已在写作台再点「作品」：停在当前章节，不做任何跳转。
    if (next === "works" && module === "works" && editing) return;
    if (next === module) return;
    // 写作台里点「作品」或不带编辑态时，进入作品库。
    if (next === "works") {
      setModule("works");
      if (!(editing && project)) setEditing(false);
      return;
    }
    // 离开写作台去其他模块时保留 editing：当前作品上下文不丢，
    // 模块页顶栏的「返回写作台」或导航里的「作品」都能回到同一章节。
    setModule(next);
    if (!(module === "works" && editing && project)) setEditing(false);
  };

  if (error && !shell) {
    return <main className="fatal-screen"><h1>本地服务尚未就绪</h1>
      <p role="alert">{error}</p>
      <button className="secondary-button" onClick={() => window.location.reload()}>重新连接</button></main>;
  }
  if (!shell || !api || !bootstrap) {
    return <main className="fatal-screen"><div className="loading-mark" />
      <p>正在铺开纸面，连接本地书库…</p></main>;
  }
  const updateGate = shell && bootstrap ? (
    <UpdateGate bootstrap={bootstrap} shell={shell} />
  ) : null;
  if (authStatus?.appMode === "client") {
    if (!user) {
      if (autoLoginPending) {
        return (
          <>
            <main className="auth-screen">
              <section className="auth-card" aria-labelledby="auth-title">
                <p className="eyebrow">拾墨 · 创作工作台</p>
                <h1 id="auth-title">正在自动登录</h1>
                <p className="auth-hint">正在使用本机记住的账号进入工作台…</p>
              </section>
            </main>
            {updateGate}
          </>
        );
      }
      return (
        <>
          <AuthScreen
            bootstrap={bootstrap}
            status={authStatus}
            onAuthenticated={(nextUser) => void handleAuthenticated(nextUser)}
            onRetryStatus={() => void refreshAuthStatus()}
          />
          {updateGate}
        </>
      );
    }
    if (user.mustChangePassword) {
      return (
        <>
          <ForcedPasswordScreen
            bootstrap={bootstrap}
            user={user}
            onChanged={(nextUser) => void handlePasswordChanged(nextUser)}
            onLogout={() => void handleLogout()}
          />
          {updateGate}
        </>
      );
    }
  }
  const accountMenu = user ? (
    <AccountMenu
      bootstrap={bootstrap}
      user={user}
      api={api}
      shell={shell ?? undefined}
      centralUrl={authStatus?.centralUrl}
      onUpdated={setUser}
      onLogout={() => void handleLogout()}
    />
  ) : undefined;

  const inWorkbench = module === "works" && editing && !!project;
  return (
    <div className={`studio-layout ${inWorkbench ? "is-workbench" : ""}`}>
      {/* 全局导航常驻：工作台内为 56px 收起态，其余页面沿用可折叠导航。 */}
      <ModuleNav active={module} onChange={selectModule} compact={inWorkbench} />
      <div className="studio-stage">
        {project && (
          <div className="studio-view" hidden={!(module === "works" && editing)}>
            <Workbench key={workbenchKey} api={api} project={project} active={inWorkbench}
              readOnly={session?.readOnly ?? false} readOnlyReasons={session?.readOnlyReasons ?? []}
              onRefreshSession={refreshSession} onSelectDirectory={() => shell.selectDirectory()}
              beforeLeaveRef={leaveGuardRef} accountMenu={accountMenu}
              projects={projects} onSwitchProject={switchWork} onRenameProject={renameCurrentProject}
              onOpenProject={async (root, name) => (await openProject(root, name)).ok}
              onOpenModule={(next) => selectModule(next)}
              onExitLibrary={() => setEditing(false)} />
          </div>
        )}
        {module === "works" && !(editing && project) && (
          <WorksModule shell={shell} projects={projects} project={project} busy={busy} error={error}
            onOpenWork={openWork} onCreateWork={openProject} onImportTxt={importTxt}
            onRenameWork={renameWork} onUpdateMeta={updateMeta} onUpdateShelf={updateShelf} onDeleteWork={deleteWork}
            onFetchOverview={fetchOverview}
            onContinue={continueEditing} api={api}
            onRefreshProjects={async () => { if (api) await refreshProjects(api); }}
            onProjectUpdated={applyProjectSummary}
            onTrashRestored={async (result) => {
              if (result.kind === "project") await refreshProjects(api);
            }}
            accountMenu={accountMenu} />
        )}
        {module === "ideas" && (
          <CreativeModule api={api} project={project} readOnly={session?.readOnly ?? false}
            onContinue={project ? continueEditing : undefined} onGoWorks={() => selectModule("works")}
            onProjectUpdated={applyProjectSummary} accountMenu={accountMenu} />
        )}
        {module === "analysis" && (
          <AnalysisModule api={api} project={project} projectReadOnly={session?.readOnly ?? false}
            onContinue={project ? continueEditing : undefined} accountMenu={accountMenu} />
        )}
        {module === "prompts" && (
          <PromptModule api={api} project={project} onContinue={project ? continueEditing : undefined}
            accountMenu={accountMenu} />
        )}
        {module === "cards" && (
          <KnowledgeModule api={api} project={project} onContinue={project ? continueEditing : undefined}
            accountMenu={accountMenu} />
        )}
        {module === "settings" && (
          <ModelSettingsModule api={api} project={project} readOnly={session?.readOnly ?? false}
            onContinue={project ? continueEditing : undefined} accountMenu={accountMenu} />
        )}
      </div>
      {updateGate}
    </div>
  );
}
