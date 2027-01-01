import { useCallback, useEffect, useState, type ReactNode } from "react";
import { useRef } from "react";
import type { WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata, CreativeKind, CreativeStudioDraft, CreativeStudioDocument, Project, ProjectSummary,
} from "../types";
import { BiblePanel } from "./BiblePanel";
import { CostLedgerSummary } from "./CostLedgerSummary";
import { BookMetaWorkspace } from "./BookMetaWorkspace";
import { CreativeIdeasWorkspace } from "./CreativeIdeasWorkspace";
import { CreativeStudioDraftPanel } from "./CreativeStudioDraftPanel";
import {
  CreativeStudioMetaWorkspace,
  ProjectOutlineWorkspace,
  StandaloneBibleWorkspace,
  StandaloneDetailedOutlineWorkspace,
  StandaloneOutlineWorkspace,
} from "./CreativeStudioPanels";
import { Icon, type IconName } from "./Icon";
import { ModuleHeader } from "./ModuleHeader";
import { OutlineWorkspace } from "./OutlineWorkspace";

interface CreativeModuleProps {
  api: WorkbenchApi;
  /** 当前已打开的作品；为空时创意工具走独立灵感模式。 */
  project: Project | null;
  readOnly: boolean;
  onContinue?: () => void;
  onGoWorks?: () => void;
  /** 书名/简介被采用写入作品信息后通知 App 刷新书架与标题。 */
  onProjectUpdated?: (summary: ProjectSummary) => void;
  /** 账号菜单：显示在顶栏模块标题右侧；单机模式不传。 */
  accountMenu?: ReactNode;
}

type CreativeToolKey =
  | "outline" | "outline-ai" | "bible" | "book-title" | "book-synopsis"
  | "opening" | "golden-finger" | "names";

const CREATIVE_TOOLS: readonly {
  key: CreativeToolKey; title: string; desc: string; icon: IconName; ready: boolean;
}[] = [
  { key: "outline", title: "大纲", desc: "用 AI 生成整书大纲，确认后写入作品，也可手动微调", icon: "panel", ready: true },
  { key: "outline-ai", title: "细纲", desc: "按章卡、设定与前文摘要生成分场细纲", icon: "edit", ready: true },
  { key: "book-title", title: "书名", desc: "按灵感或作品现状生成书名候选，可一键采用", icon: "book", ready: true },
  { key: "book-synopsis", title: "简介", desc: "按灵感或作品现状生成作品简介候选，可一键采用", icon: "edit", ready: true },
  { key: "opening", title: "黄金开篇", desc: "按想法与设定写有钩子的开篇正文候选", icon: "spark", ready: true },
  { key: "golden-finger", title: "金手指 / 脑洞", desc: "生成有代价、能持续制造冲突的核心脑洞", icon: "bulb", ready: true },
  { key: "names", title: "名字生成器", desc: "按题材与人设起名，支持查重与写入设定", icon: "cards", ready: true },
  { key: "bible", title: "圣经", desc: "作品设定圣经：人物、地点与规则", icon: "book", ready: true },
];

const IDEA_PAGES: Partial<Record<CreativeToolKey, {
  kind: CreativeKind; title: string; eyebrow: string; desc: string; studioDesc: string;
}>> = {
  opening: {
    kind: "opening", title: "黄金开篇", eyebrow: "GOLDEN OPENING",
    desc: "按作品现状、大纲与设定生成开篇正文候选；只作参考，不会写入正文或建立候选。",
    studioDesc: "按灵感草稿中的想法、大纲与设定生成开篇正文候选；只作参考，不会写入任何作品。",
  },
  "golden-finger": {
    kind: "golden_finger", title: "金手指 / 脑洞", eyebrow: "GOLDEN FINGER & IDEAS",
    desc: "生成带明确限制与代价的金手指 / 核心脑洞方案，作为后续大纲与正文的灵感来源。",
    studioDesc: "围绕灵感草稿里的想法生成带明确限制与代价的金手指 / 核心脑洞方案，帮你把点子想深。",
  },
  names: {
    kind: "names", title: "名字生成器", eyebrow: "NAME GENERATOR",
    desc: "按题材与人设生成名字候选；可一键查重，并将确认的名字写入角色库或词条库。",
    studioDesc: "按灵感草稿里的题材与人设起名；可对照灵感设定查重，并把满意的名字存入灵感角色或词条。",
  },
};

const EMPTY_STUDIO_DRAFT: CreativeStudioDraft = {
  idea: "", workingTitle: "", synopsis: "", memo: "", outline: { volumes: [] }, bibleEntries: [],
};

function studioMessageOf(caught: unknown, fallback: string): string {
  if (caught instanceof Error && caught.message) return caught.message;
  return fallback;
}

/**
 * 「创意」模块：8 个创意工具既可作为当前作品的辅助工具，
 * 也可在未打开作品 / 独立灵感模式下仅依赖本地灵感草稿使用。
 */
export function CreativeModule({
  api, project, readOnly, onContinue, onProjectUpdated, accountMenu,
}: CreativeModuleProps) {
  const [activeTool, setActiveTool] = useState<CreativeToolKey | null>(null);
  const [contextMode, setContextMode] = useState<"project" | "standalone">(
    project ? "project" : "standalone",
  );
  const [chapters, setChapters] = useState<ChapterMetadata[]>([]);
  const [chapterId, setChapterId] = useState<string | null>(null);
  const [chapterError, setChapterError] = useState("");
  const [studioDraft, setStudioDraft] = useState<CreativeStudioDraft>(EMPTY_STUDIO_DRAFT);
  const [studioUpdatedAt, setStudioUpdatedAt] = useState<string | null>(null);
  const [studioSaving, setStudioSaving] = useState(false);
  const [studioError, setStudioError] = useState("");
  const [studioNotice, setStudioNotice] = useState("");
  const studioEditVersion = useRef(0);
  const studioSaveVersion = useRef(0);

  const standalone = !project || contextMode === "standalone";

  useEffect(() => {
    setContextMode(project ? "project" : "standalone");
    setActiveTool(null);
  }, [project?.projectId]);

  useEffect(() => {
    if (typeof api.getCreativeStudio !== "function") return;
    let cancelled = false;
    api.getCreativeStudio().then((document) => {
      if (cancelled) return;
      const { updatedAt, ...draft } = document as CreativeStudioDocument;
      setStudioDraft(draft);
      setStudioUpdatedAt(updatedAt);
    }).catch((caught) => {
      if (cancelled) return;
      setStudioError(studioMessageOf(caught, "灵感草稿读取失败，请稍后重试。"));
    });
    return () => { cancelled = true; };
  }, [api]);

  useEffect(() => {
    if (!project) {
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

  const updateStudioDraft = (patch: Partial<CreativeStudioDraft>) => {
    studioEditVersion.current += 1;
    setStudioDraft((current) => ({ ...current, ...patch }));
    setStudioNotice("");
  };

  const saveStudio = useCallback(async (next: CreativeStudioDraft): Promise<void> => {
    const editVersion = studioEditVersion.current;
    const saveVersion = ++studioSaveVersion.current;
    setStudioSaving(true);
    try {
      const saved = await api.saveCreativeStudio(next);
      const { updatedAt, ...draft } = saved;
      if (
        studioEditVersion.current === editVersion
        && studioSaveVersion.current === saveVersion
      ) {
        setStudioDraft(draft);
      }
      setStudioUpdatedAt(updatedAt);
      setStudioError("");
    } finally {
      setStudioSaving(false);
    }
  }, [api]);

  const saveStudioPanel = async () => {
    setStudioError(""); setStudioNotice("");
    try {
      await saveStudio(studioDraft);
      setStudioNotice("灵感草稿已保存到本机（不依附任何作品）。");
    } catch (caught) {
      setStudioError(studioMessageOf(caught, "灵感草稿保存失败，请稍后重试。"));
    }
  };

  if (activeTool === "outline-ai" && standalone) {
    return (
      <div className="module-page">
        <ModuleHeader title="创意 · 细纲" project={project} onContinue={onContinue} accountMenu={accountMenu} />
        <div className="module-scroll">
          <div className="module-body">
            <button type="button" className="module-back" onClick={() => setActiveTool(null)}>
              ← 返回创意
            </button>
            <div className="module-lead mt-4">
              <div>
                <p className="eyebrow">DETAILED OUTLINE</p>
                <h1>细纲</h1>
                <p>基于灵感草稿生成分场细纲；不依附任何作品，只作参考。</p>
              </div>
            </div>
            <div className="creative-tool-panel">
              <StandaloneDetailedOutlineWorkspace api={api} draft={studioDraft}
                onSaveDraft={saveStudio} />
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (project && !standalone && activeTool === "outline-ai") {
    const selectedChapter = chapters.find((item) => item.id === chapterId) ?? null;
    return (
      <div className="module-page">
        <ModuleHeader title="创意 · 细纲" project={project} onContinue={onContinue} accountMenu={accountMenu} />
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

  if (activeTool === "outline" && standalone) {
    return (
      <div className="module-page">
        <ModuleHeader title="创意 · 大纲" project={project} onContinue={onContinue} accountMenu={accountMenu} />
        <div className="module-scroll">
          <div className="module-body">
            <button type="button" className="module-back" onClick={() => setActiveTool(null)}>
              ← 返回创意
            </button>
            <div className="module-lead mt-4">
              <div>
                <p className="eyebrow">OUTLINE</p>
                <h1>大纲</h1>
                <p>在独立灵感草稿里规划分卷与章节，不依附任何作品。</p>
              </div>
            </div>
            <div className="creative-tool-panel">
              <StandaloneOutlineWorkspace api={api} draft={studioDraft} onSaveDraft={saveStudio} />
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (project && !standalone && activeTool === "outline") {
    return (
      <div className="module-page">
        <ModuleHeader title="创意 · 大纲" project={project} onContinue={onContinue} accountMenu={accountMenu} />
        <div className="module-scroll">
          <div className="module-body">
            <button type="button" className="module-back" onClick={() => setActiveTool(null)}>
              ← 返回创意
            </button>
            <div className="module-lead mt-4">
              <div>
                <p className="eyebrow">OUTLINE</p>
                <h1>大纲</h1>
                <p>用 AI 生成整书大纲候选，确认后写入当前作品的大纲；定稿后可在编辑页顶部的「大纲与章卡」随时查阅、做小幅修改。</p>
              </div>
            </div>
            <div className="creative-tool-panel">
              <ProjectOutlineWorkspace projectId={project.projectId} api={api} readOnly={readOnly} />
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (activeTool === "bible" && standalone) {
    return (
      <div className="module-page">
        <ModuleHeader title="创意 · 圣经" project={project} onContinue={onContinue} accountMenu={accountMenu} />
        <div className="module-scroll">
          <div className="module-body">
            <button type="button" className="module-back" onClick={() => setActiveTool(null)}>
              ← 返回创意
            </button>
            <div className="module-lead mt-4">
              <div>
                <p className="eyebrow">SETTINGS BIBLE</p>
                <h1>圣经</h1>
                <p>记录灵感草稿里的角色、世界观与规则，供其他创意工具参考。</p>
              </div>
            </div>
            <div className="creative-tool-panel">
              <StandaloneBibleWorkspace draft={studioDraft} onSaveDraft={saveStudio} />
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (activeTool === "book-title" || activeTool === "book-synopsis") {
    const isTitle = activeTool === "book-title";
    if (standalone) {
      return (
        <div className="module-page">
          <ModuleHeader title={`创意 · ${isTitle ? "书名" : "简介"}`} project={project} onContinue={onContinue} accountMenu={accountMenu} />
          <div className="module-scroll">
            <div className="module-body">
              <button type="button" className="module-back" onClick={() => setActiveTool(null)}>
                ← 返回创意
              </button>
              <div className="module-lead mt-4">
                <div>
                  <p className="eyebrow">{isTitle ? "BOOK TITLE" : "SYNOPSIS"}</p>
                  <h1>{isTitle ? "书名" : "简介"}</h1>
                  <p>
                    {isTitle
                      ? "按灵感草稿中的想法、大纲与设定生成书名候选；采用后写入灵感草稿的工作书名。"
                      : "按灵感草稿中的想法、大纲与设定生成简介候选；采用后写入灵感草稿的现有简介。"}
                  </p>
                </div>
              </div>
              <div className="creative-tool-panel">
                <CreativeStudioMetaWorkspace api={api} draft={studioDraft} onSaveDraft={saveStudio}
                  initialKind={isTitle ? "title" : "synopsis"} />
              </div>
            </div>
          </div>
        </div>
      );
    }
    if (project) {
      return (
        <div className="module-page">
          <ModuleHeader title={`创意 · ${isTitle ? "书名" : "简介"}`} project={project} onContinue={onContinue} accountMenu={accountMenu} />
          <div className="module-scroll">
            <div className="module-body">
              <button type="button" className="module-back" onClick={() => setActiveTool(null)}>
                ← 返回创意
              </button>
              <div className="module-lead mt-4">
                <div>
                  <p className="eyebrow">{isTitle ? "BOOK TITLE" : "SYNOPSIS"}</p>
                  <h1>{isTitle ? "书名" : "简介"}</h1>
                  <p>
                    {isTitle
                      ? "按作品现状、大纲与设定生成书名候选；只作建议，点「采用为书名」才写入作品信息。"
                      : "按作品现状、大纲与设定生成简介候选；只作建议，点「采用为简介」才写入作品信息。"}
                  </p>
                </div>
              </div>
              <div className="creative-tool-panel">
                <BookMetaWorkspace api={api} projectId={project.projectId} initialKind={isTitle ? "title" : "synopsis"}
                  readOnly={readOnly} onProjectUpdated={onProjectUpdated} />
              </div>
            </div>
          </div>
        </div>
      );
    }
  }

  const ideaPage = activeTool ? IDEA_PAGES[activeTool] : undefined;
  if (ideaPage && standalone) {
    return (
      <div className="module-page">
        <ModuleHeader title={`创意 · ${ideaPage.title}`} project={project} onContinue={onContinue} accountMenu={accountMenu} />
        <div className="module-scroll">
          <div className="module-body">
            <button type="button" className="module-back" onClick={() => setActiveTool(null)}>
              ← 返回创意
            </button>
            <div className="module-lead mt-4">
              <div>
                <p className="eyebrow">{ideaPage.eyebrow}</p>
                <h1>{ideaPage.title}</h1>
                <p>{ideaPage.studioDesc}</p>
              </div>
            </div>
            <div className="creative-tool-panel creative-ideas-panel">
              <CreativeIdeasWorkspace api={api} kind={ideaPage.kind} readOnly={false}
                studioDraft={studioDraft} onSaveStudioDraft={saveStudio} />
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (project && !standalone && ideaPage) {
    return (
      <div className="module-page">
        <ModuleHeader title={`创意 · ${ideaPage.title}`} project={project} onContinue={onContinue} accountMenu={accountMenu} />
        <div className="module-scroll">
          <div className="module-body">
            <button type="button" className="module-back" onClick={() => setActiveTool(null)}>
              ← 返回创意
            </button>
            <div className="module-lead mt-4">
              <div>
                <p className="eyebrow">{ideaPage.eyebrow}</p>
                <h1>{ideaPage.title}</h1>
                <p>{ideaPage.desc}</p>
              </div>
            </div>
            <div className="creative-tool-panel creative-ideas-panel">
              <CreativeIdeasWorkspace api={api} projectId={project.projectId}
                kind={ideaPage.kind} readOnly={readOnly} />
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="module-page">
      <ModuleHeader title="创意" project={project} onContinue={onContinue} accountMenu={accountMenu} />
      <div className="module-scroll">
        <div className="module-body">
          <div className="module-lead">
            <div>
              <p className="eyebrow">IDEAS</p>
              <h1>创意</h1>
              <p>把灵感变成结构：大纲、细纲、书名、简介、黄金开篇、金手指 / 脑洞、起名与圣经都在这里；可以独立使用，也可以关联当前作品。</p>
            </div>
          </div>
          {project && (
            <div className="creative-context-switch" role="group" aria-label="创意工具上下文">
              <button type="button" aria-pressed={!standalone}
                className={!standalone ? "is-active" : ""}
                onClick={() => { setContextMode("project"); setActiveTool(null); }}>
                当前作品 · {project.name}
              </button>
              <button type="button" aria-pressed={standalone}
                className={standalone ? "is-active" : ""}
                onClick={() => { setContextMode("standalone"); setActiveTool(null); }}>
                独立灵感（不依附作品）
              </button>
            </div>
          )}
          {!project && (
            <div className="creative-gate" role="status">
              <p>独立灵感模式：不需要打开作品，写下想法就能直接使用全部创意工具；草稿只保存在本机。</p>
            </div>
          )}
          {standalone && (
            <>
              <CreativeStudioDraftPanel
                draft={studioDraft}
                onChange={updateStudioDraft}
                onSave={() => void saveStudioPanel()}
                saving={studioSaving}
                updatedAt={studioUpdatedAt}
                error={studioError}
                notice={studioNotice}
              />
              <CostLedgerSummary studio api={api} refreshKey={studioUpdatedAt} />
            </>
          )}
          <div className="tools-grid">
            {CREATIVE_TOOLS.map((tool) => (
              <button key={tool.key} type="button"
                className={`tool-card ${!tool.ready ? "is-soon" : ""}`}
                disabled={!tool.ready}
                onClick={() => setActiveTool(tool.key)}>
                <span className="tool-card-icon"><Icon name={tool.icon} /></span>
                <strong>{tool.title}</strong>
                <p>{tool.desc}</p>
                {!tool.ready && <em className="tool-card-badge">后续开放</em>}
              </button>
            ))}
          </div>
          <p className="module-footnote">
            独立灵感模式下，书名 / 简介采用后写入灵感草稿；黄金开篇、金手指 / 脑洞、名字与细纲只作候选，可追加到灵感、写入灵感纲要或存为提示词。
            切换到当前作品后，书名、简介采用才会写入作品信息，名字确认查重后再写入作品角色库或词条库。
          </p>
        </div>
      </div>
      {project && !standalone && activeTool === "bible" && (
        <BiblePanel open onClose={() => setActiveTool(null)} project={project} api={api} readOnly={readOnly} />
      )}
    </div>
  );
}