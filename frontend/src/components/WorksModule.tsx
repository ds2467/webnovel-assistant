import { useState } from "react";
import type { ShellBridge } from "../shell";
import type { Project, ProjectSummary } from "../types";
import { Icon } from "./Icon";
import { ImportTxtDialog } from "./ImportTxtDialog";
import { ModuleHeader } from "./ModuleHeader";
import { NewWorkDialog, type OpenWorkResult } from "./NewWorkDialog";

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
  onImportTxt: (root: string, name: string, filename: string, content: string) => Promise<OpenWorkResult>;
  onContinue: () => void;
}

/**
 * 「作品」模块：管理作品与草稿的入口。
 * 支持新建本地书库作品、打开已有作品，以及仅导入 TXT 格式的书籍（按章标题自动分章）。
 */
export function WorksModule({
  shell, projects, project, busy, error, onOpenWork, onCreateWork, onImportTxt, onContinue,
}: WorksModuleProps) {
  const [createOpen, setCreateOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [notice, setNotice] = useState("");

  const openWork = async (summary: ProjectSummary) => {
    setNotice("");
    const result = await onOpenWork(summary);
    if (!result.ok) setNotice(result.message || "作品未能打开，请检查书库目录后重试。");
  };

  return (
    <div className="module-page">
      <ModuleHeader title="作品" project={project} onContinue={project ? onContinue : undefined} />
      <div className="module-scroll">
        <div className="module-body">
          <div className="module-lead">
            <div>
              <p className="eyebrow">WORKS</p>
              <h1>作品</h1>
              <p>管理你的作品与草稿；也可以把已有的 TXT 书稿导入为新作品，按章自动拆分。</p>
            </div>
            <div className="module-actions">
              <button type="button" className="secondary-button" onClick={() => { setNotice(""); setImportOpen(true); }}>
                <Icon name="upload" />导入 TXT
              </button>
              <button type="button" className="primary-button" onClick={() => { setNotice(""); setCreateOpen(true); }}>
                <Icon name="plus" />新建作品
              </button>
            </div>
          </div>

          {(notice || error) && <p role="alert" className="form-error mt-4">{notice || error}</p>}

          {projects.length === 0 ? (
            <div className="works-empty">
              <span className="works-empty-icon"><Icon name="book" /></span>
              <h2>还没有作品</h2>
              <p>新建一个本地书库开始写第一本书，或导入已有的 TXT 书稿自动分章。</p>
              <div className="module-actions mt-5">
                <button type="button" className="secondary-button" onClick={() => setImportOpen(true)}>
                  <Icon name="upload" />导入 TXT
                </button>
                <button type="button" className="primary-button" onClick={() => setCreateOpen(true)}>
                  <Icon name="plus" />新建作品
                </button>
              </div>
            </div>
          ) : (
            <div className="works-grid">
              <button type="button" className="work-card work-card-new" onClick={() => setCreateOpen(true)}>
                <span className="work-card-new-icon"><Icon name="plus" /></span>
                <strong>新建作品</strong>
                <small>选择本地书库目录，开始一本新书</small>
              </button>
              {projects.map((item) => {
                const current = project?.projectId === item.projectId;
                return (
                  <article key={item.projectId} className={`work-card ${current ? "is-current" : ""}`}>
                    <div className="work-card-head">
                      <h3 title={item.name}>{item.name}</h3>
                      <span className="work-card-badge">{current ? "当前作品" : "作品"}</span>
                    </div>
                    <div className="work-card-meta">
                      <span>{item.platform === "无" ? "本地书库" : `${item.platform}书库`}</span>
                      <span aria-hidden="true">·</span>
                      <span>草稿与正文</span>
                    </div>
                    <p className="work-card-path" title={item.root}>{item.root}</p>
                    <div className="work-card-actions">
                      <span>{current ? "已打开，可继续写作" : "打开后进入写作台"}</span>
                      <button type="button" disabled={busy} onClick={() => void openWork(item)}>
                        {current ? "继续写作" : "打开"}
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
          <p className="module-footnote">书籍导入当前仅支持 TXT：只读你选中的文件，按章标题分章后存入选定的本地书库目录。</p>
        </div>
      </div>
      <NewWorkDialog open={createOpen} shell={shell} busy={busy} onClose={() => setCreateOpen(false)}
        onCreate={async (root, name) => {
          const result = await onCreateWork(root, name);
          if (result.ok) setCreateOpen(false);
          return result;
        }} />
      <ImportTxtDialog open={importOpen} shell={shell} busy={busy} onClose={() => setImportOpen(false)}
        onImport={async (root, name, filename, content) => {
          const result = await onImportTxt(root, name, filename, content);
          if (result.ok) setImportOpen(false);
          return result;
        }} />
    </div>
  );
}
