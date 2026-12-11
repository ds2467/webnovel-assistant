import { useEffect, useState } from "react";
import { WorkbenchApi } from "./api/client";
import { OpenProject } from "./components/OpenProject";
import { Workbench } from "./components/Workbench";
import { connectShell, type ShellBridge } from "./shell";
import type { Project } from "./types";

/** Bootstrap native credentials, then open one project-scoped workbench. */
export default function App() {
  const [shell, setShell] = useState<ShellBridge | null>(null);
  const [api, setApi] = useState<WorkbenchApi | null>(null);
  const [project, setProject] = useState<Project | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const bootstrap = async () => {
      try {
        const bridge = await connectShell();
        const credentials = await bridge.getBootstrap();
        if (!active) return;
        setShell(bridge);
        setApi(new WorkbenchApi(credentials));
      } catch {
        if (active) setError("无法连接本地桌面服务，请重新启动创作工作台。");
      }
    };
    void bootstrap();
    return () => { active = false; };
  }, []);

  const openProject = async (root: string, name: string) => {
    if (!api) return;
    setBusy(true);
    setError("");
    try {
      const opened = await api.createProject(root, name);
      await api.openSession(opened.projectId);
      setProject(opened);
    } catch {
      setError("书库未能打开，请确认目录有效且具有写入权限。");
    } finally {
      setBusy(false);
    }
  };

  if (error && !shell) return <main className="fatal-screen"><h1>本地服务尚未就绪</h1>
    <p role="alert">{error}</p><button className="secondary-button" onClick={() => window.location.reload()}>重新连接</button></main>;
  if (!shell || !api) return <main className="fatal-screen"><div className="loading-mark" />
    <p>正在铺开纸面，连接本地书库…</p></main>;
  if (!project) return <OpenProject shell={shell} busy={busy} error={error} onOpen={openProject} />;
  return <Workbench api={api} project={project} onSelectDirectory={() => shell.selectDirectory()} />;
}
