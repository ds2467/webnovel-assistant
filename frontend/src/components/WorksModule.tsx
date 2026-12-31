import { useEffect, useState, type ReactNode } from "react";
import type { WorkbenchApi } from "../api/client";
import type { ShellBridge } from "../shell";
import type {
  DocumentImportInput, Project, ProjectMetadataInput, ProjectOverview, ProjectSummary, TrashRestoreResult,
} from "../types";
import { readPreference, writePreference } from "../lib/preferences";
import { BeginnerGuide } from "./BeginnerGuide";
import { Icon } from "./Icon";
import { SeriesDialog } from "./SeriesDialog";
import { TrashDialog } from "./TrashDialog";
import { ImportTxtDialog } from "./ImportTxtDialog";
import { ModuleHeader } from "./ModuleHeader";
import { NewWorkDialog, type OpenWorkResult } from "./NewWorkDialog";
import {
  WorkDeleteDialog,
  WorkInfoDialog,
  WorkMetaDialog,
  WorkRenameDialog,
  type OverviewResult,
  type WorkDeleteOptions,
  type WorkShelfPatch,
} from "./WorkManageDialogs";

interface WorksModuleProps {
  shell: ShellBridge;
  /** 已登记的作品列表（来自后端项目注册表）。 */
  projects: ProjectSummary[];
  /** 当前已打开的作品（有会话），没有则为 null。 */
  project: Project | null;
  busy: boolean;
  /** 启动时读取作品列表失败的提示（不存在时不显示）。 */
  error?: string;
  onOpenWork: (summary: ProjectSummary) => Promise<OpenWorkResult>;
  onCreateWork: (root: string, name: string) => Promise<OpenWorkResult>;
  onImportTxt: (
    root: string, name: string, payload: DocumentImportInput,
  ) => Promise<OpenWorkResult>;
  onRenameWork: (summary: ProjectSummary, name: string) => Promise<OpenWorkResult>;
  onUpdateMeta: (summary: ProjectSummary, payload: ProjectMetadataInput) => Promise<OpenWorkResult>;
  onUpdateShelf: (summary: ProjectSummary, patch: WorkShelfPatch) => Promise<OpenWorkResult>;
  onDeleteWork: (summary: ProjectSummary, options: WorkDeleteOptions) => Promise<OpenWorkResult>;
  onFetchOverview: (summary: ProjectSummary) => Promise<OverviewResult>;
  onContinue: () => void;
  /** 传入后显示「回收站」入口（P2-9）；不传则保持旧行为，兼容既有测试与嵌入场景。 */
  api?: WorkbenchApi;
  /** 回收站恢复成功后回调，便于刷新书架列表。 */
  onTrashRestored?: (result: TrashRestoreResult) => void | Promise<void>;
  /** 系列成员/删除后刷新书架缓存（P2-19）。 */
  onRefreshProjects?: () => void | Promise<void>;
  /** 单部作品元数据更新后同步书架（P2-19 加入/移出系列）。 */
  onProjectUpdated?: (summary: ProjectSummary) => void;
  /** 账号菜单：显示在顶栏「作品」标题右侧；单机模式不传。 */
  accountMenu?: ReactNode;
}

type ShelfDialog = { kind: "info" | "rename" | "meta" | "delete"; item: ProjectSummary };

/**
 * 「作品」模块：管理作品与草稿的书架入口。
 * 支持新建本地书库作品、打开已有作品、导入 TXT / Markdown / DOCX 书籍，以及每张作品卡的
 * 「作品管理」菜单：作品信息、重命名、置顶、归档、复制路径、删除作品。
 */
export function WorksModule({
  shell, projects, project, busy, error,
  onOpenWork, onCreateWork, onImportTxt,
  onRenameWork, onUpdateMeta, onUpdateShelf, onDeleteWork, onFetchOverview,
  onContinue, api, onTrashRestored, onRefreshProjects, onProjectUpdated, accountMenu,
}: WorksModuleProps) {
  const [createOpen, setCreateOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [trashOpen, setTrashOpen] = useState(false);
  const [seriesOpen, setSeriesOpen] = useState(false);
  const [notice, setNotice] = useState("");
  const [status, setStatus] = useState("");
  const [menuId, setMenuId] = useState<string | null>(null);
  const [view, setView] = useState<"active" | "archived">("active");
  const [dialog, setDialog] = useState<ShelfDialog | null>(null);

  // P1-5 项目中心：搜索、排序与网格/列表视图，偏好本地记忆。
  const [query, setQuery] = useState("");
  const [sortBy, setSortBy] = useState<"created" | "words" | "name">(
    () => (readPreference("shimo.works.sort") as "created" | "words" | "name") || "created");
  const [layout, setLayout] = useState<"grid" | "list">(
    () => (readPreference("shimo.works.layout") as "grid" | "list") || "grid");
  const [overviews, setOverviews] = useState<Record<string, ProjectOverview>>({});

  useEffect(() => { writePreference("shimo.works.sort", sortBy); }, [sortBy]);
  useEffect(() => { writePreference("shimo.works.layout", layout); }, [layout]);

  // 每张卡片的字数/章节数/目标进度来自作品概览，异步懒加载，失败只影响卡片细节。
  useEffect(() => {
    let alive = true;
    for (const item of projects) {
      if (overviews[item.projectId]) continue;
      onFetchOverview(item).then((result) => {
        if (!alive || !result.ok || !result.overview) return;
        setOverviews((prev) => ({ ...prev, [item.projectId]: result.overview! }));
      }).catch(() => { /* 卡片显示占位 */ });
    }
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projects]);

  // 菜单打开时：点击菜单外部或按 Esc 收起。
  useEffect(() => {
    if (!menuId) return;
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest?.("[data-work-menu]")) return;
      setMenuId(null);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMenuId(null);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [menuId]);

  const archivedProjects = projects.filter((item) => item.archived);
  const activeProjects = projects.filter((item) => !item.archived);
  const effectiveView = view === "archived" && archivedProjects.length === 0 ? "active" : view;
  const keyword = query.trim().toLowerCase();
  const filteredProjects = (effectiveView === "archived" ? archivedProjects : activeProjects)
    .filter((item) => {
      if (!keyword) return true;
      const overview = overviews[item.projectId];
      return item.name.toLowerCase().includes(keyword)
        || item.root.toLowerCase().includes(keyword)
        || (overview?.description ?? "").toLowerCase().includes(keyword)
        || (overview?.tags ?? []).some((tag) => tag.toLowerCase().includes(keyword));
    });
  const visibleProjects = [...filteredProjects].sort((a, b) => {
    if (!!a.pinned !== !!b.pinned) return a.pinned ? -1 : 1;
    if (sortBy === "name") return a.name.localeCompare(b.name, "zh-CN");
    if (sortBy === "words") {
      return (overviews[b.projectId]?.totalWords ?? -1) - (overviews[a.projectId]?.totalWords ?? -1);
    }
    return (b.createdAt ?? "").localeCompare(a.createdAt ?? "");
  });

  const resetMessages = () => {
    setNotice("");
    setStatus("");
  };

  const openWork = async (summary: ProjectSummary) => {
    resetMessages();
    const result = await onOpenWork(summary);
    if (!result.ok) setNotice(result.message || "作品未能打开，请检查书库目录后重试。");
  };

  const openDialog = (kind: ShelfDialog["kind"], item: ProjectSummary) => {
    setMenuId(null);
    resetMessages();
    setDialog({ kind, item });
  };

  const toggleShelf = async (item: ProjectSummary, patch: WorkShelfPatch) => {
    setMenuId(null);
    resetMessages();
    const result = await onUpdateShelf(item, patch);
    if (!result.ok) {
      setNotice(result.message || "书架状态未能保存，请稍后重试。");
      return;
    }
    if (patch.pinned !== undefined) {
      setStatus(patch.pinned ? `已将「${item.name}」置顶` : `已取消「${item.name}」置顶`);
    } else if (patch.archived !== undefined) {
      setStatus(patch.archived
        ? `已归档「${item.name}」，可在「已归档」中查看`
        : `已取消「${item.name}」归档`);
    }
  };

  const copyPath = async (item: ProjectSummary) => {
    setMenuId(null);
    resetMessages();
    try {
      await navigator.clipboard.writeText(item.root);
      setStatus("已复制书库路径");
    } catch {
      setNotice("复制失败，请在「作品信息」中手动复制书库路径。");
    }
  };

  const renameWork = async (item: ProjectSummary, name: string) => {
    const result = await onRenameWork(item, name);
    if (result.ok) {
      setNotice("");
      setStatus(`已重命名为「${name}」`);
    }
    return result;
  };

  const updateMeta = async (item: ProjectSummary, payload: ProjectMetadataInput) => {
    const result = await onUpdateMeta(item, payload);
    if (result.ok) {
      setNotice("");
      setStatus(`已保存「${payload.name ?? item.name}」的作品信息`);
    }
    return result;
  };

  const deleteWork = async (item: ProjectSummary, options: WorkDeleteOptions) => {
    setMenuId(null);
    resetMessages();
    const result = await onDeleteWork(item, options);
    if (result.ok) {
      setStatus(options.deleteFiles
        ? `已删除「${item.name}」的本地书库目录并移出书架，已移入回收站，可前往「回收站」恢复`
        : `已将「${item.name}」移出书架，本地文件保留`);
    }
    return result;
  };

  const renderCard = (item: ProjectSummary) => {
    const current = project?.projectId === item.projectId;
    const menuOpen = menuId === item.projectId;
    const overview = overviews[item.projectId];
    const progress = overview?.targetWords && overview.targetWords > 0
      ? Math.min(100, Math.round((overview.totalWords / overview.targetWords) * 100))
      : null;
    return (
      <article key={item.projectId}
        className={`work-card ${layout === "list" ? "work-card-row" : ""} ${current ? "is-current" : ""}`}>
        <span className="work-card-cover" aria-hidden="true"
          style={{ "--cover-hue": [...item.name].reduce((acc, ch) => (acc * 31 + ch.charCodeAt(0)) % 360, 7) } as React.CSSProperties}>
          {item.name.slice(0, 1)}
        </span>
        <div className="work-card-main">
          <div className="work-card-head">
            <h3 title={`${item.name}（${item.root}）`}>{item.name}</h3>
            <div className="work-card-badges">
              {item.pinned && <span className="work-card-badge is-pin">置顶</span>}
              {item.seriesId && <span className="work-card-badge">系列作品</span>}
              {item.archived && <span className="work-card-badge is-muted">已归档</span>}
              <span className="work-card-badge">{current ? "当前作品" : "作品"}</span>
            </div>
          </div>
          <div className="work-card-meta">
            <span>{item.platform === "无" ? "本地书库" : `${item.platform}书库`}</span>
            <span aria-hidden="true">·</span>
            <span>{overview ? `${overview.chapterCount} 章` : "草稿与正文"}</span>
            {overview && <>
              <span aria-hidden="true">·</span>
              <span className="work-card-words"><strong>{overview.totalWords.toLocaleString("zh-CN")}</strong> 字</span>
              {overview.targetWords ? <>
                <span aria-hidden="true">·</span>
                <span>进度 {progress}%</span>
              </> : null}
            </>}
            {overview?.createdAt && <>
              <span aria-hidden="true">·</span>
              <span className="work-card-created">创建于 {overview.createdAt.slice(0, 10)}</span>
            </>}
          </div>
          {progress !== null && (
            <div className="work-card-progress" aria-hidden="true">
              <span style={{ width: `${progress}%` }} />
            </div>
          )}
        </div>
        <div className="work-card-actions">
          <span>{current ? "已打开，可继续写作" : "打开后进入写作台"}</span>
          <div className="work-card-buttons">
            <button type="button" disabled={busy} onClick={() => void openWork(item)}>
              {current ? "继续写作" : "打开"}
            </button>
            <div className="work-card-menu" data-work-menu>
              <button type="button" className="work-menu-trigger" aria-haspopup="menu"
                aria-expanded={menuOpen} onClick={() => setMenuId(menuOpen ? null : item.projectId)}>
                <Icon name="more" />作品管理
              </button>
              {menuOpen && (
                <ul className="work-menu" role="menu" aria-label={`${item.name} 作品管理`}>
                  <li role="none"><button type="button" role="menuitem" onClick={() => openDialog("info", item)}>作品信息</button></li>
                  <li role="none"><button type="button" role="menuitem" onClick={() => openDialog("meta", item)}>编辑作品信息</button></li>
                  <li role="none"><button type="button" role="menuitem" onClick={() => openDialog("rename", item)}>重命名</button></li>
                  <li role="none">
                    <button type="button" role="menuitem"
                      onClick={() => void toggleShelf(item, { pinned: !item.pinned })}>
                      {item.pinned ? "取消置顶" : "置顶"}
                    </button>
                  </li>
                  <li role="none">
                    <button type="button" role="menuitem"
                      onClick={() => void toggleShelf(item, { archived: !item.archived })}>
                      {item.archived ? "取消归档" : "归档"}
                    </button>
                  </li>
                  <li role="none"><button type="button" role="menuitem" onClick={() => void copyPath(item)}>复制书库路径</button></li>
                  <li role="none">
                    <button type="button" role="menuitem" className="is-danger"
                      onClick={() => openDialog("delete", item)}>删除作品</button>
                  </li>
                </ul>
              )}
            </div>
          </div>
        </div>
      </article>
    );
  };

  return (
    <div className="module-page">
      <ModuleHeader title="作品" project={project} onContinue={project ? onContinue : undefined}
        accountMenu={accountMenu} />
      <div className="module-scroll">
        <div className="module-body">
          <div className="module-lead">
            <div>
              <p className="eyebrow">WORKS</p>
              <h1>作品</h1>
              <p>管理你的作品与草稿；也可以把已有的 TXT / Markdown / DOCX 书稿导入为新作品，预览分章后保存。</p>
            </div>
            <div className="module-actions">
              {api && typeof api.listSeries === "function" && (
                <button type="button" className="secondary-button"
                  onClick={() => { resetMessages(); setSeriesOpen(true); }}>
                  <Icon name="book" />系列与共享世界观
                </button>
              )}
              {api && (
                <button type="button" className="secondary-button" onClick={() => { resetMessages(); setTrashOpen(true); }}>
                  <Icon name="trash" />回收站
                </button>
              )}
              <button type="button" className="secondary-button" onClick={() => { resetMessages(); setImportOpen(true); }}>
                <Icon name="upload" />导入书籍
              </button>
              <button type="button" className="primary-button" onClick={() => { resetMessages(); setCreateOpen(true); }}>
                <Icon name="plus" />新建作品
              </button>
            </div>
          </div>

          <BeginnerGuide />

          {archivedProjects.length > 0 && (
            <div className="shelf-tabs" role="tablist" aria-label="书架视图">
              <button type="button" role="tab" aria-selected={effectiveView === "active"}
                className={`shelf-tab ${effectiveView === "active" ? "is-active" : ""}`}
                onClick={() => setView("active")}>书架 {activeProjects.length}</button>
              <button type="button" role="tab" aria-selected={effectiveView === "archived"}
                className={`shelf-tab ${effectiveView === "archived" ? "is-active" : ""}`}
                onClick={() => setView("archived")}>已归档 {archivedProjects.length}</button>
            </div>
          )}

          {projects.length > 0 && (
            <div className="works-toolbar" role="group" aria-label="书架工具">
              <input type="search" className="works-search" aria-label="搜索作品"
                placeholder="搜索书名、标签或简介…" value={query}
                onChange={(event) => setQuery(event.target.value)} />
              <label className="works-sort">排序
                <select aria-label="作品排序" value={sortBy}
                  onChange={(event) => setSortBy(event.target.value as typeof sortBy)}>
                  <option value="created">最近创建</option>
                  <option value="words">字数最多</option>
                  <option value="name">名称</option>
                </select>
              </label>
              <div className="works-layout" role="group" aria-label="视图切换">
                <button type="button" aria-pressed={layout === "grid"} title="网格视图"
                  aria-label="网格视图" onClick={() => setLayout("grid")}><Icon name="cards" /></button>
                <button type="button" aria-pressed={layout === "list"} title="列表视图"
                  aria-label="列表视图" onClick={() => setLayout("list")}><Icon name="panel" /></button>
              </div>
            </div>
          )}

          {notice && <p role="alert" className="form-error mt-4">{notice}</p>}
          {!notice && error && <p role="alert" className="form-error mt-4">{error}</p>}
          {status && <p role="status" className="library-status mt-4">{status}</p>}

          {projects.length === 0 ? (
            <div className="works-empty">
              <span className="works-empty-icon"><Icon name="book" /></span>
              <h2>还没有作品</h2>
              <p>新建一个本地书库开始写第一本书，或导入已有的 TXT / Markdown / DOCX 书稿并预览分章。</p>
              <div className="module-actions mt-5">
                <button type="button" className="secondary-button" onClick={() => setImportOpen(true)}>
                  <Icon name="upload" />导入书籍
                </button>
                <button type="button" className="primary-button" onClick={() => setCreateOpen(true)}>
                  <Icon name="plus" />新建作品
                </button>
              </div>
            </div>
          ) : (
            <div className={`works-grid ${layout === "list" ? "is-list" : ""}`}>
              {effectiveView === "active" && (
                <button type="button" className="work-card work-card-new" onClick={() => setCreateOpen(true)}>
                  <span className="work-card-new-icon"><Icon name="plus" /></span>
                  <strong>新建作品</strong>
                  <small>选择本地书库目录，开始一本新书</small>
                </button>
              )}
              {visibleProjects.map(renderCard)}
              {visibleProjects.length === 0 && (
                <div className="works-empty works-empty-inline">
                  <h2>{effectiveView === "archived" ? "没有已归档的作品" : "书架暂时没有进行中的作品"}</h2>
                  <p>已归档的作品会收在「已归档」标签里，可随时取消归档重新回到书架。</p>
                </div>
              )}
            </div>
          )}
          <p className="module-footnote">书籍导入支持 TXT / Markdown（.md）/ DOCX：只读你选中的文件，先预览分章结果再按章存入选定的本地书库目录。删除作品默认只移出书架，本地文件保留在原目录；选择删除本地书库时会先移入本机回收站，可在「回收站」恢复或彻底删除。</p>
        </div>
      </div>
      <NewWorkDialog open={createOpen} shell={shell} busy={busy} onClose={() => setCreateOpen(false)}
        onImportInstead={() => { setCreateOpen(false); setImportOpen(true); }}
        onCreate={async (root, name) => {
          const result = await onCreateWork(root, name);
          if (result.ok) setCreateOpen(false);
          return result;
        }} />
      <ImportTxtDialog open={importOpen} shell={shell} api={api} busy={busy}
        onClose={() => setImportOpen(false)}
        onImport={async (root, name, payload) => {
          const result = await onImportTxt(root, name, payload);
          if (result.ok) setImportOpen(false);
          return result;
        }} />
      {dialog?.kind === "info" && (
        <WorkInfoDialog item={dialog.item} isCurrent={project?.projectId === dialog.item.projectId}
          onClose={() => setDialog(null)} onFetchOverview={onFetchOverview} />
      )}
      {dialog?.kind === "rename" && (
        <WorkRenameDialog item={dialog.item} busy={busy}
          onClose={() => setDialog(null)} onRename={renameWork} />
      )}
      {dialog?.kind === "meta" && (
        <WorkMetaDialog item={dialog.item} busy={busy}
          onClose={() => setDialog(null)} onFetchOverview={onFetchOverview} onUpdateMeta={updateMeta} />
      )}
      {dialog?.kind === "delete" && (
        <WorkDeleteDialog item={dialog.item} isCurrent={project?.projectId === dialog.item.projectId}
          busy={busy} onClose={() => setDialog(null)} onDelete={deleteWork} />
      )}
      {api && (
        <TrashDialog open={trashOpen} api={api} onClose={() => setTrashOpen(false)}
          onRestored={async (result) => {
            await onTrashRestored?.(result);
            setStatus(result.message || "已从回收站恢复");
          }} />
      )}
      {api && seriesOpen && typeof api.listSeries === "function" && (
        <SeriesDialog api={api} projects={projects} currentProject={project}
          onClose={() => setSeriesOpen(false)}
          onProjectUpdated={onProjectUpdated}
          onRefreshProjects={onRefreshProjects} />
      )}
    </div>
  );
}