import { useEffect, useState } from "react";
import { ApiError, WorkbenchApi } from "./api/client";
import { AnalysisModule } from "./components/AnalysisModule";
import { CreativeModule } from "./components/CreativeModule";
import { KnowledgeModule } from "./components/KnowledgeModule";
import { ModuleNav, type StudioModule } from "./components/ModuleNav";
import type { OpenWorkResult } from "./components/NewWorkDialog";
import { PromptModule } from "./components/PromptModule";
import { Workbench } from "./components/Workbench";
import { WorksModule } from "./components/WorksModule";
import { hydratePreferences, setPreferenceSink } from "./lib/preferences";
import { connectShell, type ShellBridge } from "./shell";
import type {
  DocumentImportInput, Project, ProjectMetadataInput, ProjectSummary, SessionInfo,
} from "./types";

/**
 * Studio shell: global module rail (作品 / 创意 / 提示词 / 知识卡) + one stage.
 * The existing Workbench stays mounted (hidden) while other modules are shown
 * so switching modules never drops editor state for the open work.
 */
export default function App() {
  const [shell, setShell] = useState<ShellBridge | null>(null);
  const [api, setApi] = useState<WorkbenchApi | null>(null);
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

  useEffect(() => {
    let active = true;
    const bootstrap = async () => {
      try {
        const bridge = await connectShell();
        const credentials = await bridge.getBootstrap();
        if (!active) return;
        const client = new WorkbenchApi(credentials);
        // 桌面端 WebView 以 private_mode + 随机端口运行，localStorage 重启即空：
        // 先把后端落盘的界面偏好灌进本次会话缓存，再开放给界面读取。
        try {
          hydratePreferences(await client.getPreferences());
        } catch {
          // 首次启动或偏好文件损坏：本次按默认偏好渲染，不阻断进入工作台。
        }
        setPreferenceSink(client);
        if (!active) return;
        setShell(bridge);
        setApi(client);
        try {
          const registered = await client.listProjects();
          if (active) setProjects(registered);
        } catch {
          if (active) setError("已有作品列表读取失败，请稍后重试，或直接新建作品。");
        }
      } catch {
        if (active) setError("无法连接本地桌面服务，请重新启动创作工作台。");
      }
    };
    void bootstrap();
    return () => { active = false; };
  }, []);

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

  /** Create or reopen a local project directory, then enter its workbench. */
  const openProject = async (root: string, name: string): Promise<OpenWorkResult> => {
    if (!api) return { ok: false, message: "本地服务尚未就绪。" };
    setBusy(true);
    try {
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
    setBusy(true);
    try {
      const opened = await api.createProject(root, name);
      const openedSession = await api.openSession(opened.projectId);
      await api.importDocument(opened.projectId, payload);
      activate(api, opened, openedSession);
      return { ok: true };
    } catch (caught) {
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

  const selectModule = (next: StudioModule) => {
    // 已在作品模块的写作台里再点「作品」：回到作品库；其余切换一律离开写作台。
    if (next === "works" && module === "works" && editing) {
      setEditing(false);
      return;
    }
    setModule(next);
    setEditing(false);
  };

  if (error && !shell) {
    return <main className="fatal-screen"><h1>本地服务尚未就绪</h1>
      <p role="alert">{error}</p>
      <button className="secondary-button" onClick={() => window.location.reload()}>重新连接</button></main>;
  }
  if (!shell || !api) {
    return <main className="fatal-screen"><div className="loading-mark" />
      <p>正在铺开纸面，连接本地书库…</p></main>;
  }

  const inWorkbench = module === "works" && editing && !!project;
  return (
    <div className={`studio-layout ${inWorkbench ? "is-workbench" : ""}`}>
      {!inWorkbench && <ModuleNav active={module} onChange={selectModule} />}
      <div className="studio-stage">
        {project && (
          <div className="studio-view" hidden={!(module === "works" && editing)}>
            <Workbench key={workbenchKey} api={api} project={project}
              readOnly={session?.readOnly ?? false} readOnlyReasons={session?.readOnlyReasons ?? []}
              onRefreshSession={refreshSession} onSelectDirectory={() => shell.selectDirectory()}
              onOpenProject={async (root, name) => (await openProject(root, name)).ok}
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
            }} />
        )}
        {module === "ideas" && (
          <CreativeModule api={api} project={project} readOnly={session?.readOnly ?? false}
            onContinue={project ? continueEditing : undefined} onGoWorks={() => selectModule("works")}
            onProjectUpdated={applyProjectSummary} />
        )}
        {module === "analysis" && (
          <AnalysisModule api={api} project={project} projectReadOnly={session?.readOnly ?? false}
            onContinue={project ? continueEditing : undefined} />
        )}
        {module === "prompts" && (
          <PromptModule api={api} project={project} onContinue={project ? continueEditing : undefined} />
        )}
        {module === "cards" && (
          <KnowledgeModule api={api} project={project} onContinue={project ? continueEditing : undefined} />
        )}
      </div>
    </div>
  );
}

/** Backend/network error → short user-facing message (same convention as dialogs). */
function messageOf(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError && caught.message) return caught.message;
  if (caught instanceof Error && caught.message) return caught.message;
  return fallback;
}
