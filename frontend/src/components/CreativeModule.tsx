import { useEffect, useState } from "react";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata, Project } from "../types";
import { BiblePanel } from "./BiblePanel";
import { Icon, type IconName } from "./Icon";
import { ModuleHeader } from "./ModuleHeader";
import { OutlinePanel } from "./OutlinePanel";
import { OutlineWorkspace } from "./OutlineWorkspace";

interface CreativeModuleProps {
  api: WorkbenchApi;
  /** 当前已打开的作品；没有时创意工具不可用，提示先去「作品」打开。 */
  project: Project | null;
  readOnly: boolean;
  onContinue?: () => void;
  onGoWorks: () => void;
}

type CreativeToolKey = "outline" | "outline-ai" | "brainstorm" | "bible";

const CREATIVE_TOOLS: readonly {
  key: CreativeToolKey; title: string; desc: string; icon: IconName; ready: boolean;
}[] = [
  { key: "outline", title: "大纲", desc: "大纲与章卡：规划分卷、章节顺序与每章任务", icon: "panel", ready: true },
  { key: "outline-ai", title: "细纲", desc: "按章卡、设定与前文摘要生成分场细纲", icon: "edit", ready: true },
  { key: "brainstorm", title: "脑洞", desc: "灵感与脑洞速记，后续开放", icon: "bulb", ready: false },
  { key: "bible", title: "圣经", desc: "作品设定圣经：人物、地点与规则", icon: "book", ready: true },
];

/**
 * 「创意」模块：汇集作用于当前作品的创作工具。
 * 当前接入已有能力：大纲（大纲与章卡）、细纲（AI 分场细纲）、圣经（作品设定）；
 * 脑洞等后续工具先占位，按需再补。
 */
export function CreativeModule({
  api, project, readOnly, onContinue, onGoWorks,
}: CreativeModuleProps) {
  const [activeTool, setActiveTool] = useState<CreativeToolKey | null>(null);
  const [chapters, setChapters] = useState<ChapterMetadata[]>([]);
  const [chapterId, setChapterId] = useState<string | null>(null);
  const [chapterError, setChapterError] = useState("");

  useEffect(() => {
    if (!project) {
      setActiveTool(null);
      setChapters([]);
      setChapterId(null);
      setChapterError("");
      return;
    }
    let cancelled = false;
    api.listChapters(project.projectId).then((items) => {
      if (cancelled) return;
      setChapters(items);
      setChapterError("");
      setChapterId((current) =>
        current && items.some((item) => item.id === current) ? current : (items[0]?.id ?? null));
    }).catch(() => {
      if (cancelled) return;
      setChapters([]);
      setChapterId(null);
      setChapterError("章节目录读取失败，请稍后重试。");
    });
    return () => { cancelled = true; };
  }, [api, project]);

  if (project && activeTool === "outline-ai") {
    const selectedChapter = chapters.find((item) => item.id === chapterId) ?? null;
    return (
      <div className="module-page">
        <ModuleHeader title="创意 · 细纲" project={project} onContinue={onContinue} />
        <div className="module-scroll">
          <div className="module-body">
            <button type="button" className="module-back" onClick={() => setActiveTool(null)}>
              ← 返回创意
            </button>
            <div className="module-lead mt-4">
              <div>
                <p className="eyebrow">DETAILED OUTLINE</p>
                <h1>细纲</h1>
                <p>按章卡、作品设定与前文摘要生成分场细纲；只作写作参考，不改正文与章卡、不建候选。</p>
              </div>
            </div>
            {chapterError && <p role="alert" className="form-error mt-4">{chapterError}</p>}
            <div className="creative-tool-panel">
              <label className="field-label">目标章节
                <select aria-label="选择细纲章节" className="form-input" value={chapterId ?? ""}
                  onChange={(event) => setChapterId(event.target.value || null)}>
                  {chapters.length === 0 && <option value="">（暂无章节）</option>}
                  {chapters.map((item) => (
                    <option key={item.id} value={item.id}>{item.volume} · {item.title}</option>
                  ))}
                </select>
              </label>
              {selectedChapter ? (
                <OutlineWorkspace projectId={project.projectId} chapter={selectedChapter}
                  api={api} readOnly={readOnly} active />
              ) : (
                <p className="library-placeholder">当前作品还没有章节，请先到「作品」里新建或导入章节。</p>
              )}
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="module-page">
      <ModuleHeader title="创意" project={project} onContinue={onContinue} />
      <div className="module-scroll">
        <div className="module-body">
          <div className="module-lead">
            <div>
              <p className="eyebrow">IDEAS</p>
              <h1>创意</h1>
              <p>把灵感变成结构：大纲、细纲、脑洞与圣经都在这里，作用于当前打开的作品。</p>
            </div>
          </div>
          {!project && (
            <div className="creative-gate" role="status">
              <p>创意工具作用于当前作品，请先在「作品」里打开一部作品。</p>
              <button type="button" className="secondary-button" onClick={onGoWorks}>去作品库</button>
            </div>
          )}
          <div className="tools-grid">
            {CREATIVE_TOOLS.map((tool) => (
              <button key={tool.key} type="button"
                className={`tool-card ${!tool.ready ? "is-soon" : ""}`}
                disabled={!tool.ready || !project}
                onClick={() => setActiveTool(tool.key)}>
                <span className="tool-card-icon"><Icon name={tool.icon} /></span>
                <strong>{tool.title}</strong>
                <p>{tool.desc}</p>
                {!tool.ready && <em className="tool-card-badge">后续开放</em>}
                {tool.ready && !project && <em className="tool-card-badge">需先打开作品</em>}
              </button>
            ))}
          </div>
          <p className="module-footnote">更多创意工具（书名、简介、黄金开篇等）后续按需添加。</p>
        </div>
      </div>
      {project && activeTool === "outline" && (
        <OutlinePanel open onClose={() => setActiveTool(null)}
          project={project} api={api} chapters={chapters} readOnly={readOnly} />
      )}
      {project && activeTool === "bible" && (
        <BiblePanel open onClose={() => setActiveTool(null)} project={project} api={api} readOnly={readOnly} />
      )}
    </div>
  );
}
