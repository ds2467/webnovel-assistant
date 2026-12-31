import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Project, ProjectSummary } from "../types";
import { Icon } from "./Icon";

export interface ProjectActionResult {
  ok: boolean;
  message?: string;
}

interface ProjectSwitcherProps {
  project: Project;
  /** 书架登记的作品列表；缺失时（单测/嵌入场景）只展示当前作品。 */
  projects?: ProjectSummary[];
  /** 切换到另一个作品：先让写作台保存，再轮换会话。 */
  onSwitchProject?: (projectId: string) => Promise<ProjectActionResult>;
  /** 选择本地已有作品目录并打开。 */
  onOpenOther?: () => void | Promise<void>;
  /** 只改显示名，不动目录。 */
  onRenameProject?: (name: string) => Promise<ProjectActionResult>;
  /** 回到作品库（一级页面）。 */
  onExitLibrary?: () => void;
}

/**
 * 顶栏左侧的项目切换器：点击项目名展开菜单，可直接切到最近 5 个作品、
 * 打开其他作品、重命名此作品或返回作品库。它取代了原先只读的项目名文本
 * 与顶栏里单独的「← 作品库」按钮。
 */
export function ProjectSwitcher({
  project, projects, onSwitchProject, onOpenOther, onRenameProject, onExitLibrary,
}: ProjectSwitcherProps) {
  const [open, setOpen] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [draft, setDraft] = useState(project.name);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const rootRef = useRef<HTMLDivElement>(null);

  // 切换作品后 Workbench 会以新 key 重新挂载，这里也顺手把改名草稿对齐到当前项目。
  useEffect(() => { setDraft(project.name); }, [project.name]);

  const close = () => {
    setOpen(false);
    setRenaming(false);
    setError("");
    setDraft(project.name);
  };

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) close();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const recent: ProjectSummary[] = (() => {
    const listed = (projects ?? []).slice(0, 5);
    if (listed.some((item) => item.projectId === project.projectId)) return listed;
    const current: ProjectSummary = {
      projectId: project.projectId, name: project.name, root: "", platform: "无", schemaVersion: 0,
    };
    return [current, ...listed].slice(0, 5);
  })();

  const switchTo = async (summary: ProjectSummary) => {
    if (summary.projectId === project.projectId) { close(); return; }
    if (!onSwitchProject) return;
    setBusy(true);
    setError("");
    try {
      const result = await onSwitchProject(summary.projectId);
      if (result.ok) close();
      else setError(result.message || "切换作品失败，请先处理写作台的状态提示。");
    } catch {
      setError("切换作品失败，请先处理写作台的状态提示。");
    } finally {
      setBusy(false);
    }
  };

  const submitRename = async (event: FormEvent) => {
    event.preventDefault();
    const next = draft.trim();
    if (!next || !onRenameProject || busy) return;
    if (next === project.name) { close(); return; }
    setBusy(true);
    setError("");
    try {
      const result = await onRenameProject(next);
      if (result.ok) close();
      else setError(result.message || "重命名失败，请稍后重试。");
    } catch {
      setError("重命名失败，请稍后重试。");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="project-switcher" ref={rootRef}>
      <button type="button" className="project-switch-trigger" aria-haspopup="menu"
        aria-expanded={open} aria-label={`切换作品：${project.name}`}
        title="切换作品 / 打开其他作品 / 返回作品库"
        onClick={() => (open ? close() : setOpen(true))}>
        <span className="header-brand"><Icon name="book" /></span>
        <span className="project-switch-name">{project.name}</span>
        <Icon name="chevron" className={`project-switch-chevron ${open ? "is-open" : ""}`} />
      </button>
      {open && (
        <div className="project-switch-popover" role="menu" aria-label="项目切换">
          {renaming ? (
            <form className="project-rename-form" onSubmit={(event) => void submitRename(event)}>
              <label className="project-switch-heading" htmlFor="project-rename-input">重命名此作品</label>
              <input id="project-rename-input" autoFocus className="text-field" aria-label="作品名称"
                value={draft} maxLength={100} onChange={(event) => setDraft(event.target.value)} />
              <p className="project-switch-hint">只改显示名，本地目录不变。</p>
              {error && <p className="form-error" role="alert">{error}</p>}
              <div className="flex gap-2">
                <button type="submit" className="primary-button flex-1" disabled={busy || !draft.trim()}>
                  {busy ? "保存中…" : "保存名称"}</button>
                <button type="button" className="secondary-button"
                  onClick={() => { setRenaming(false); setError(""); setDraft(project.name); }}>取消</button>
              </div>
            </form>
          ) : (
            <>
              <p className="project-switch-heading">最近作品</p>
              <div className="project-switch-list">
                {recent.map((item) => {
                  const current = item.projectId === project.projectId;
                  return (
                    <button key={item.projectId} type="button" role="menuitem" disabled={busy}
                      className={`project-switch-item ${current ? "is-current" : ""}`}
                      aria-current={current ? "true" : undefined}
                      onClick={() => void switchTo(item)}>
                      <span className="project-switch-item-name">{item.name}</span>
                      {current && <em>当前</em>}
                    </button>
                  );
                })}
              </div>
              <div className="project-switch-divider" role="separator" />
              {onOpenOther && (
                <button type="button" role="menuitem" className="project-switch-action"
                  onClick={() => { close(); void onOpenOther(); }}>
                  <Icon name="folder" />打开其他作品…</button>
              )}
              {onRenameProject && (
                <button type="button" role="menuitem" className="project-switch-action"
                  onClick={() => { setRenaming(true); setDraft(project.name); setError(""); }}>
                  <Icon name="edit" />重命名此作品…</button>
              )}
              {onExitLibrary && (
                <>
                  <div className="project-switch-divider" role="separator" />
                  <button type="button" role="menuitem" className="project-switch-action"
                    onClick={() => { close(); onExitLibrary(); }}>
                    <Icon name="book" />返回作品库</button>
                </>
              )}
              {error && <p className="form-error" role="alert">{error}</p>}
            </>
          )}
        </div>
      )}
    </div>
  );
}
