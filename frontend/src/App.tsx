import { useEffect, useState } from "react";
import { ApiError, WorkbenchApi } from "./api/client";
import { CreativeModule } from "./components/CreativeModule";
import { KnowledgeModule } from "./components/KnowledgeModule";
import { ModuleNav, type StudioModule } from "./components/ModuleNav";
import type { OpenWorkResult } from "./components/NewWorkDialog";
import { PromptModule } from "./components/PromptModule";
import { Workbench } from "./components/Workbench";
import { WorksModule } from "./components/WorksModule";
import { connectShell, type ShellBridge } from "./shell";
import type { Project, ProjectSummary, SessionInfo } from "./types";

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

  /** Create a work from a TXT book: register dir, open session, import chapters. */
  const importTxt = async (
    root: string, name: string, filename: string, content: string,
  ): Promise<OpenWorkResult> => {
    if (!api) return { ok: false, message: "本地服务尚未就绪。" };
    setBusy(true);
    try {
      const opened = await api.createProject(root, name);
      const openedSession = await api.openSession(opened.projectId);
      await api.importTxt(opened.projectId, { filename, content });
      activate(api, opened, openedSession);
      return { ok: true };
    } catch (caught) {
      const message = caught instanceof ApiError && /[\u4e00-\u9fff]/.test(caught.message)
        ? caught.message : "导入失败，请检查 TXT 文件与书库目录后重试。";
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

  return (
    <div className="studio-layout">
      <ModuleNav active={module} onChange={selectModule} />
      <div className="studio-stage">
        {project && (
          <div className="studio-view" hidden={!(module === "works" && editing)}>
            <Workbench key={workbenchKey} api={api} project={project}
              readOnly={session?.readOnly ?? false} readOnlyReasons={session?.readOnlyReasons ?? []}
              onRefreshSession={refreshSession} onSelectDirectory={() => shell.selectDirectory()}
              onOpenProject={async (root, name) => (await openProject(root, name)).ok} />
          </div>
        )}
        {module === "works" && !(editing && project) && (
          <WorksModule shell={shell} projects={projects} project={project} busy={busy} error={error}
            onOpenWork={openWork} onCreateWork={openProject} onImportTxt={importTxt}
            onContinue={continueEditing} />
        )}
        {module === "ideas" && (
          <CreativeModule api={api} project={project} readOnly={session?.readOnly ?? false}
            onContinue={project ? continueEditing : undefined} onGoWorks={() => selectModule("works")} />
        )}
        {module === "prompts" && (
          <PromptModule project={project} onContinue={project ? continueEditing : undefined} />
        )}
        {module === "cards" && (
          <KnowledgeModule project={project} onContinue={project ? continueEditing : undefined} />
        )}
      </div>
    </div>
  );
}
