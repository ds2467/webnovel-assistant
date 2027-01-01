import { useEffect, useState } from "react";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata, OutlineDocument } from "../types";

interface SplitReferenceProps {
  api: WorkbenchApi;
  projectId: string;
  chapters: ChapterMetadata[];
  /** 排除在参考下拉之外（通常是正在写的章节）。 */
  excludeChapterId: string | null;
  onClose: () => void;
}

/**
 * P1-2：向右拆分的只读参考槽。正文 | 大纲 / 另一章 并排查看；
 * 参考内容只读，编辑仍在主区。窄屏（≤1100px）由 CSS 隐藏回退单栏。
 */
export function SplitReference({ api, projectId, chapters, excludeChapterId, onClose }: SplitReferenceProps) {
  const [source, setSource] = useState<"outline" | "chapter">("outline");
  const [referenceId, setReferenceId] = useState<string>(
    () => chapters.find((item) => item.id !== excludeChapterId)?.id ?? "");
  const [outline, setOutline] = useState<OutlineDocument | null>(null);
  const [body, setBody] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (source !== "outline") return;
    let alive = true;
    setError("");
    api.getOutline(projectId)
      .then((doc: OutlineDocument) => { if (alive) setOutline(doc); })
      .catch(() => { if (alive) { setOutline(null); setError("大纲读取失败。"); } });
    return () => { alive = false; };
  }, [api, projectId, source]);

  useEffect(() => {
    if (source !== "chapter" || !referenceId) { setBody(""); return; }
    let alive = true;
    setError("");
    api.getChapter(projectId, referenceId)
      .then((record) => { if (alive) setBody(record.body); })
      .catch(() => { if (alive) { setBody(""); setError("章节正文读取失败。"); } });
    return () => { alive = false; };
  }, [api, projectId, referenceId, source]);

  const candidates = chapters.filter((item) => item.id !== excludeChapterId);

  return (
    <aside className="split-pane" aria-label="参考槽">
      <header className="split-pane-head">
        <select className="split-pane-source" aria-label="参考内容" value={source}
          onChange={(event) => setSource(event.target.value as "outline" | "chapter")}>
          <option value="outline">大纲</option>
          <option value="chapter">另一章（只读）</option>
        </select>
        {source === "chapter" && (
          <select className="split-pane-chapter" aria-label="参考章节" value={referenceId}
            onChange={(event) => setReferenceId(event.target.value)}>
            {candidates.map((item) => (
              <option key={item.id} value={item.id}>第 {item.order} 章 {item.title}</option>
            ))}
          </select>
        )}
        <button type="button" className="split-pane-close" aria-label="关闭参考槽" title="关闭参考槽"
          onClick={onClose}>×</button>
      </header>
      <div className="split-pane-body">
        {error && <p role="alert" className="form-error">{error}</p>}
        {source === "outline" && (
          outline?.volumes.length
            ? outline.volumes.map((volume) => (
              <section key={volume.title} className="split-outline-volume">
                <h3>{volume.title}</h3>
                {volume.summary && <p className="split-outline-summary">{volume.summary}</p>}
                <ul>
                  {volume.chapters.map((chapter) => (
                    <li key={chapter.title}>
                      <strong>{chapter.title}</strong>
                      {chapter.summary && <span>{chapter.summary}</span>}
                    </li>
                  ))}
                </ul>
              </section>
            ))
            : !error && <p className="split-pane-empty">还没有大纲。到「创意」生成大纲，或在顶部「大纲与章卡」查看已定稿内容。</p>
        )}
        {source === "chapter" && (
          referenceId
            ? <p className="split-pane-body-text">{body}</p>
            : <p className="split-pane-empty">书库里只有当前这一章。</p>
        )}
      </div>
    </aside>
  );
}
