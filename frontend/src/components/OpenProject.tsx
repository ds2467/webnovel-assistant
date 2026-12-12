import { useState, type FormEvent } from "react";
import type { ShellBridge } from "../shell";
import type { ProjectSummary } from "../types";
import { Icon } from "./Icon";

interface OpenProjectProps {
  shell: ShellBridge;
  busy: boolean;
  error: string;
  onOpen: (root: string, name: string) => Promise<boolean>;
  projects?: ProjectSummary[];
}

/** Select a registered project or authorize another local project directory. */
export function OpenProject({ shell, busy, error, onOpen, projects = [] }: OpenProjectProps) {
  const [name, setName] = useState("未命名作品");
  const [root, setRoot] = useState("");
  const [pickError, setPickError] = useState("");

  const chooseDirectory = async () => {
    try {
      setPickError("");
      const selected = await shell.selectDirectory();
      if (selected) setRoot(selected);
    } catch {
      setPickError("目录选择器未能打开，请重试。");
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!root || !name.trim() || busy) return;
    void onOpen(root, name.trim());
  };

  return (
    <main className="opening-shell">
      <section className="opening-intro">
        <div className="brand-mark"><Icon name="book" className="h-7 w-7" /></div>
        <p className="eyebrow">LOCAL WRITING STUDIO</p>
        <h1>把故事留在<br /><em>自己的纸上。</em></h1>
        <p className="intro-copy">拾墨是一座安静的本地写作台。正文以 Markdown 保存在你的书库中，编辑先写入恢复日志，再落入章节文件。</p>
        <div className="privacy-note"><Icon name="shield" /><span>本地存储 · 无云端同步 · 明确目录授权</span></div>
      </section>
      <section className="opening-card" aria-label="打开作品">
        <div className="mb-9">
          <p className="eyebrow">开始写作</p>
          <h2>打开一个作品书库</h2>
          <p>选择已有书库，或在空目录中创建新作品。</p>
        </div>
        {projects.length > 0 && (
          <div className="mb-6" aria-label="已有作品">
            <p className="field-label">已有作品</p>
            <div className="space-y-2">
              {projects.map((item) => (
                <button key={item.projectId} type="button" className="directory-field"
                  disabled={busy} onClick={() => void onOpen(item.root, item.name)}>
                  <Icon name="book" className="h-5 w-5 shrink-0" />
                  <span className="min-w-0 flex-1 text-left">
                    <span className="block truncate text-ink">{item.name}</span>
                    <small className="block truncate text-muted">{item.root}</small>
                  </span>
                  <span className="directory-action">打开</span>
                </button>
              ))}
            </div>
          </div>
        )}
        <form onSubmit={submit} className="space-y-6">
          <label className="field-label">作品名称
            <input value={name} onChange={(event) => setName(event.target.value)}
              maxLength={200} required className="text-field" placeholder="例如：雾都余烬" />
          </label>
          <div className="field-label">书库目录
            <button type="button" onClick={() => void chooseDirectory()} className="directory-field">
              <Icon name="folder" className="h-5 w-5 shrink-0" />
              <span className={root ? "text-ink" : "text-muted"}>{root || "选择本地文件夹"}</span>
              <span className="directory-action">浏览</span>
            </button>
          </div>
          {(error || pickError) && <p role="alert" className="form-error">{error || pickError}</p>}
          <button type="submit" disabled={!root || !name.trim() || busy} className="primary-button w-full">
            {busy ? "正在打开书库…" : "进入工作台"}
            {!busy && <Icon name="chevron" className="h-4 w-4" />}
          </button>
        </form>
        <p className="mt-6 text-center text-xs leading-5 text-muted">仅写入你选择的目录，不会扫描其他文件。</p>
      </section>
    </main>
  );
}
