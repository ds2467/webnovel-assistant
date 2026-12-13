import { useEffect, useState } from "react";
import { WorkbenchApi } from "./api/client";
import { OpenProject } from "./components/OpenProject";
import { Workbench } from "./components/Workbench";
import { connectShell, type ShellBridge } from "./shell";
import type { Project, ProjectSummary, SessionInfo } from "./types";

/** Bootstrap native credentials, then open one project-scoped workbench. */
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
          if (active) setError("已有作品列表读取失败，仍可选择书库目录打开。");
        }
      } catch {
        if (active) setError("无法连接本地桌面服务，请重新启动创作工作台。");
      }
    };
    void bootstrap();
    return () => { active = false; };
  }, []);

  const openProject = async (root: string, name: string): Promise<boolean> => {
    if (!api) return false;
    setBusy(true);
    setError("");
    try {
      const opened = await api.createProject(root, name);
      const openedSession = await api.openSession(opened.projectId);
      setSession(openedSession);
      setProject(opened);
      setWorkbenchKey((value) => value + 1);
      return true;
    } catch {
      setError("书库未能打开，请确认目录有效且具有写入权限。");
      return false;
    } finally {
      setBusy(false);
    }
  };

  const refreshSession = async () => {
    if (!api || !project) return;
    setSession(await api.openSession(project.projectId));
  };

  if (error && !shell) return <main className="fatal-screen"><h1>本地服务尚未就绪</h1>
    <p role="alert">{error}</p><button className="secondary-button" onClick={() => window.location.reload()}>重新连接</button></main>;
  if (!shell || !api) return <main className="fatal-screen"><div className="loading-mark" />
    <p>正在铺开纸面，连接本地书库…</p></main>;
  if (!project) return <OpenProject shell={shell} busy={busy} error={error}
    onOpen={openProject} projects={projects} />;
  return <Workbench key={workbenchKey} api={api} project={project}
    readOnly={session?.readOnly ?? false} readOnlyReasons={session?.readOnlyReasons ?? []}
    onRefreshSession={refreshSession} onSelectDirectory={() => shell.selectDirectory()} onOpenProject={openProject} />;
}
