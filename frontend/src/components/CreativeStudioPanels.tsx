import { useCallback, useEffect, useMemo, useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  BookMetaKind,
  ContextPreview,
  CreativeBibleEntry,
  CreativeStudioDraft,
  CreativeStudioGenerateResult,
  ModelConfigView,
  OutlineDocument,
  SettingEntryType,
} from "../types";
import { ModelSettingsPanel } from "./ModelSettingsPanel";
import { HintTip } from "./HintTip";
import {
  CreativeBriefPanel, EMPTY_CREATIVE_BRIEF, briefToPayload,
  briefReferenceSelection, loadPreviewWithSelection, type CreativeBriefValue,
} from "./CreativeBriefPanel";
import { OutlineEditor } from "./OutlinePanel";
import { OutlineGenerator } from "./OutlineGenerator";
import { TYPE_LABELS } from "./BiblePanel";
import { messageOf } from "../lib/errors";
import { streamFailureMessage, useStreamCancel } from "../lib/useAiStream";
import { AiStreamStatus } from "./AiStreamStatus";

interface StudioDraftProps {
  draft: CreativeStudioDraft;
  onSaveDraft: (next: CreativeStudioDraft) => Promise<void>;
}

const ENTRY_TYPES: SettingEntryType[] = [
  "worldview", "storyline", "ending", "character", "relationship", "timeline", "rule",
];


/**
 * 当前作品的大纲工具（创意模块）：以 AI 生成整书大纲为主，确认后写入当前作品；
 * 「手动编辑」页签用于微调已定稿的大纲。定稿后日常查阅与小幅修改走编辑页顶部的「大纲与章卡」。
 */
export function ProjectOutlineWorkspace({
  projectId, api, readOnly = false,
}: { projectId: string; api: WorkbenchApi; readOnly?: boolean }) {
  const [outline, setOutline] = useState<OutlineDocument>({ volumes: [] });
  const [mode, setMode] = useState<"ai" | "manual">("ai");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setOutline(await api.getOutline(projectId));
    } catch (caught) {
      setError(messageOf(caught, "大纲读取失败，请稍后重试。"));
    } finally {
      setLoading(false);
    }
  }, [api, projectId]);

  useEffect(() => { void reload(); }, [reload]);

  const save = async () => {
    if (busy || readOnly) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api.updateOutline(projectId, outline);
      await reload();
      setNotice("大纲已保存到当前作品，可在编辑页顶部的「大纲与章卡」随时查阅。");
    } catch (caught) {
      setError(messageOf(caught, "大纲保存失败，请稍后重试。"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="s1-section" aria-label="大纲生成与编辑">
      <div className="outline-tabs" role="tablist" aria-label="大纲工具">
        <button type="button" role="tab" aria-selected={mode === "ai"}
          className={mode === "ai" ? "is-active" : ""}
          onClick={() => setMode("ai")}>AI 生成大纲</button>
        <button type="button" role="tab" aria-selected={mode === "manual"}
          className={mode === "manual" ? "is-active" : ""}
          onClick={() => setMode("manual")}>手动编辑</button>
      </div>
      {error && <p className="s1-error" role="alert">{error}</p>}
      {mode === "ai" ? (
        <OutlineGenerator api={api} mode="project" projectId={projectId} readOnly={readOnly}
          onApplyOutline={(next) => {
            setOutline(next);
            setMode("manual");
            setNotice("已将 AI 大纲写入编辑区，确认后点「保存大纲」。");
          }} />
      ) : loading ? (
        <p className="s1-hint">正在读取大纲…</p>
      ) : (
        <OutlineEditor outline={outline} onChange={setOutline} onSave={() => void save()}
          busy={busy || loading} readOnly={readOnly} />
      )}
      {notice && <p className="library-status" role="status">{notice}</p>}
    </section>
  );
}

/** Standalone outline tool: edits the scratchpad outline, never touches a project. */
export function StandaloneOutlineWorkspace({
  draft, onSaveDraft, api,
}: StudioDraftProps & { api?: WorkbenchApi }) {
  const [outline, setOutline] = useState(draft.outline);
  const [mode, setMode] = useState<"manual" | "ai">("manual");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => { setOutline(draft.outline); }, [draft.outline]);
  const generatorDraft = useMemo(() => ({ ...draft, outline }), [draft, outline]);

  const save = async () => {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await onSaveDraft({ ...draft, outline });
      setNotice("灵感草稿的大纲已保存（不影响任何作品）。");
    } catch (caught) {
      setError(messageOf(caught, "灵感大纲保存失败，请稍后重试。"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="s1-section" aria-label="灵感大纲">
      <div className="s1-section-heading">
        <h4>大纲（独立灵感）</h4>
      </div>
      <p className="s1-hint">
        <HintTip>这里的大纲只保存在独立灵感草稿中，不依附任何作品；之后可用于书名、简介、细纲与开篇生成。</HintTip>
      </p>
      {api && (
        <div className="outline-tabs" role="tablist" aria-label="灵感大纲编辑方式">
          <button type="button" role="tab" aria-selected={mode === "manual"}
            className={mode === "manual" ? "is-active" : ""}
            onClick={() => setMode("manual")}>手动编辑</button>
          <button type="button" role="tab" aria-selected={mode === "ai"}
            className={mode === "ai" ? "is-active" : ""}
            onClick={() => setMode("ai")}>AI 生成大纲</button>
        </div>
      )}
      {mode === "ai" && api ? (
        <OutlineGenerator
          api={api}
          mode="standalone"
          studioDraft={generatorDraft}
          onApplyOutline={(next) => {
            setOutline(next);
            setMode("manual");
            setNotice("已将 AI 大纲写入编辑区，确认后点「保存大纲」。");
          }}
        />
      ) : (
        <OutlineEditor outline={outline} onChange={setOutline} onSave={() => void save()}
          busy={busy} readOnly={false} />
      )}
      {error && <p className="s1-error" role="alert">{error}</p>}
      {notice && <p className="library-status" role="status">{notice}</p>}
    </section>
  );
}

/** Standalone mini-bible: characters / worldview / rules stored in the scratchpad. */
export function StandaloneBibleWorkspace({ draft, onSaveDraft }: StudioDraftProps) {
  const [entries, setEntries] = useState<CreativeBibleEntry[]>(draft.bibleEntries);
  const [type, setType] = useState<SettingEntryType>("worldview");
  const [name, setName] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => { setEntries(draft.bibleEntries); }, [draft.bibleEntries]);

  const add = () => {
    const clean = name.trim();
    if (!clean) { setError("请填写条目名称。"); return; }
    const entry: CreativeBibleEntry = {
      id: `cr-${Date.now().toString(36)}-${entries.length + 1}`,
      type, name: clean, body: body.trim(),
    };
    setEntries((rows) => [...rows, entry]);
    setName(""); setBody(""); setError(""); setNotice("");
  };

  const remove = (id: string) => {
    setEntries((rows) => rows.filter((item) => item.id !== id));
    setNotice("");
  };

  const patchBody = (id: string, nextBody: string) => {
    setEntries((rows) => rows.map((item) => item.id === id ? { ...item, body: nextBody } : item));
  };

  const save = async () => {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await onSaveDraft({ ...draft, bibleEntries: entries });
      setNotice("灵感设定已保存（不影响任何作品）。");
    } catch (caught) {
      setError(messageOf(caught, "灵感设定保存失败，请稍后重试。"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="s1-section" aria-label="灵感设定">
      <div className="s1-section-heading">
        <h4>圣经 / 设定（独立灵感）</h4>
      </div>
      <p className="s1-hint">
        <HintTip>小说雏形阶段的角色、世界观、规则等都记在这里；角色库和词条库会作为创意工具与细纲的参考上下文。</HintTip>
      </p>
      <div className="bible-create">
        <select aria-label="灵感条目类型" value={type}
          onChange={(event) => setType(event.target.value as SettingEntryType)}>
          {ENTRY_TYPES.map((value) => <option key={value} value={value}>{TYPE_LABELS[value]}</option>)}
        </select>
        <input aria-label="灵感条目名称" placeholder="名称，如：主角 / 雾港 / 怀表规则"
          value={name} onChange={(event) => setName(event.target.value)} />
        <button type="button" className="secondary-button" onClick={add}>添加条目</button>
      </div>
      <textarea aria-label="灵感条目描述" placeholder="设定描述（可选）" value={body}
        className="bible-body-input" onChange={(event) => setBody(event.target.value)} />
      {entries.length > 0 ? (
        <ul className="bible-studio-list">
          {entries.map((entry) => (
            <li key={entry.id} className="bible-entry">
              <div className="bible-entry-head">
                <strong>{entry.name}</strong>
                <span className="s1-hint">{TYPE_LABELS[entry.type]}</span>
                <button type="button" className="link-button" onClick={() => remove(entry.id)}>
                  删除
                </button>
              </div>
              <textarea aria-label={`条目 ${entry.name} 描述`} rows={2} value={entry.body}
                placeholder="补充这个条目的设定…"
                onChange={(event) => patchBody(entry.id, event.target.value)} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="bible-empty">还没有灵感设定，从上方添加第一条角色或词条开始。</p>
      )}
      <div className="s1-actions">
        <button type="button" className="primary-button" disabled={busy} onClick={() => void save()}>
          {busy ? "保存中…" : "保存灵感设定"}
        </button>
      </div>
      {error && <p className="s1-error" role="alert">{error}</p>}
      {notice && <p className="library-status" role="status">{notice}</p>}
    </section>
  );
}

interface StudioApiProps extends StudioDraftProps {
  api: WorkbenchApi;
}

interface OutlineChapterRef {
  key: string;
  volumeIndex: number;
  chapterIndex: number;
  volumeTitle: string;
  title: string;
}

/** Standalone detailed outline: generates scene planning from the idea scratchpad. */
export function StandaloneDetailedOutlineWorkspace({
  api, draft, onSaveDraft,
}: StudioApiProps) {
  const chapters = useMemo<OutlineChapterRef[]>(() => (
    draft.outline.volumes.flatMap((volume, volumeIndex) => volume.chapters.map((chapter, chapterIndex) => ({
      key: `${volumeIndex}-${chapterIndex}`,
      volumeIndex,
      chapterIndex,
      volumeTitle: volume.title,
      title: chapter.title,
    })))
  ), [draft.outline]);

  const [chapterKey, setChapterKey] = useState<string>("");
  const [config, setConfig] = useState<ModelConfigView | null>(null);
  const [preview, setPreview] = useState<ContextPreview | null>(null);
  const [brief, setBrief] = useState<CreativeBriefValue>(EMPTY_CREATIVE_BRIEF);
  const [count, setCount] = useState(2);
  const [consent, setConsent] = useState(false);
  const [result, setResult] = useState<CreativeStudioGenerateResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [itemBusy, setItemBusy] = useState("");
  const [itemNotices, setItemNotices] = useState<Record<number, string>>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [showConfig, setShowConfig] = useState(false);
  const [liveChars, setLiveChars] = useState(0);
  const { begin, cancel } = useStreamCancel();

  useEffect(() => {
    setChapterKey((current) => (
      current && chapters.some((item) => item.key === current) ? current : (chapters[0]?.key ?? "")
    ));
  }, [chapters]);

  const reload = useCallback(async () => {
    try {
      const cardIds = brief.knowledgeCardIds;
      const selection = briefReferenceSelection(brief);
      const [cfg, ctx] = await Promise.all([
        api.getModelConfig(),
        loadPreviewWithSelection(
          () => api.previewCreativeStudio(draft),
          (cards) => api.previewCreativeStudio(draft, cards),
          (cards, sel) => api.previewCreativeStudio(draft, cards, sel),
          (sel) => api.previewCreativeStudio(draft, [], sel),
          cardIds, selection,
        ),
      ]);
      setConfig(cfg);
      setPreview(ctx);
    } catch (caught) {
      setError(messageOf(caught, "读取细纲配置失败。"));
    }
  }, [api, draft, brief.knowledgeCardIds, brief.includeMemo, brief.referenceEntryIds]);

  useEffect(() => { void reload(); }, [reload]);

  const selectedChapter = chapters.find((item) => item.key === chapterKey) ?? null;
  const chapterLabel = selectedChapter
    ? `${selectedChapter.volumeTitle} · ${selectedChapter.title}` : "未指定章节";

  const generate = async () => {
    if (busy) return;
    if (!consent) { setError("请确认发送灵感草稿内容用于生成细纲。"); return; }
    const controller = begin();
    setBusy(true); setError(""); setNotice(""); setResult(null); setItemNotices({}); setLiveChars(0);
    try {
      const briefPayload = briefToPayload(brief);
      if (!briefPayload.instruction && selectedChapter) {
        briefPayload.instruction = `目标章节：${chapterLabel}`;
      }
      const next = await api.generateCreativeStudio({
        kind: "detailed_outline",
        ...briefPayload,
        count,
        consentSendContext: true,
        draft,
      }, {
        signal: controller.signal,
        onDelta: (text) => setLiveChars((value) => value + text.length),
      });
      setResult(next);
    } catch (caught) {
      setError(streamFailureMessage(caught, "细纲生成失败，请检查模型配置后重试。", controller.signal.aborted));
    } finally {
      setBusy(false);
      setLiveChars(0);
    }
  };

  const writeToChapter = async (index: number, text: string) => {
    if (!selectedChapter || itemBusy) return;
    setItemBusy(`write-${index}`); setError("");
    try {
      const nextOutline = {
        volumes: draft.outline.volumes.map((volume, vi) => vi !== selectedChapter.volumeIndex
          ? volume
          : {
            ...volume,
            chapters: volume.chapters.map((chapter, ci) => {
              if (ci !== selectedChapter.chapterIndex) return chapter;
              const summary = chapter.summary.trim();
              return { ...chapter, summary: summary ? `${summary}\n\n${text}` : text };
            }),
          }),
      };
      await onSaveDraft({ ...draft, outline: nextOutline });
      setItemNotices((rows) => ({ ...rows, [index]: `已写入「${selectedChapter.title}」的章节纲要。` }));
    } catch (caught) {
      setError(messageOf(caught, "写入章节纲要失败，请稍后重试。"));
    } finally {
      setItemBusy("");
    }
  };

  const savePrompt = async (index: number, text: string, note: string) => {
    if (itemBusy) return;
    setItemBusy(`prompt-${index}`); setError("");
    try {
      await api.createPrompt({
        title: `细纲·${selectedChapter?.title ?? "灵感"}`,
        category: "创意",
        content: note ? `${text}\n\n说明：${note}` : text,
      });
      setItemNotices((rows) => ({ ...rows, [index]: "已保存为提示词草稿。" }));
    } catch (caught) {
      setError(messageOf(caught, "保存提示词失败，请稍后重试。"));
    } finally {
      setItemBusy("");
    }
  };

  return (
    <section className="s1-section" aria-label="灵感细纲">
      <div className="s1-section-heading">
        <h4>细纲（独立灵感）</h4>
        <button type="button" className="secondary-button" onClick={() => setShowConfig((value) => !value)}>
          {showConfig ? "收起模型设置" : "模型设置"}
        </button>
      </div>
      {showConfig && <ModelSettingsPanel api={api} readOnly={false} config={config}
        onConfigChange={setConfig} />}
      <p className="s1-hint">
        <HintTip>基于灵感草稿、大纲与设定生成分场细纲，不涉及任何作品正文；采用前可先核对上下文。</HintTip>
      </p>
      {chapters.length > 0 ? (
        <label>目标章节
          <select aria-label="选择灵感细纲章节" value={chapterKey}
            onChange={(event) => setChapterKey(event.target.value)}>
            {chapters.map((item) => (
              <option key={item.key} value={item.key}>{item.volumeTitle} · {item.title}</option>
            ))}
          </select>
        </label>
      ) : (
        <p className="library-placeholder">
          灵感草稿里还没有章节。可以先去「大纲」工具添加卷和章节，也可以直接填写下方要求生成通用细纲。
        </p>
      )}
      <details className="s1-context-block" open>
        <summary>将发送的上下文（{preview?.totalChars ?? 0} 字 / 约 {preview?.estimatedPromptTokens ?? 0} token）</summary>
        {preview && preview.blocks.length > 0 ? preview.blocks.map((block) => (
          <div key={block.key} className="rewrite-context-block">
            <strong>{block.label}（{block.chars} 字）</strong>
            <p>{block.text}</p>
          </div>
        )) : <p className="s1-hint">暂无上下文。</p>}
      </details>
      <CreativeBriefPanel
        api={api}
        value={brief}
        onChange={setBrief}
        instructionLabel="细纲侧重（可选）"
        instructionAria="灵感细纲要求"
        instructionPlaceholder="例如：突出怀表代价，先抑后扬，三章内完成第一次反转"
        instructionMaxLength={1200}
        knowledgeHint="可关联本机知识卡、灵感备忘录与灵感词条/角色；勾选项会显示在上方上下文预览中。"
        studioMemo={draft.memo ?? ""}
        studioEntries={draft.bibleEntries}
      />
      <label>候选版本数
        <input type="number" aria-label="细纲候选数" min={1} max={5} value={count}
          onChange={(event) => setCount(Math.max(1, Math.min(5, Number(event.target.value) || 2)))} />
      </label>
      <label className="s1-consent">
        <input type="checkbox" checked={consent} aria-label="确认发送灵感草稿用于生成细纲"
          onChange={(event) => setConsent(event.target.checked)} />
        我确认发送灵感草稿中的想法、大纲与设定用于生成细纲
      </label>
      <div className="s1-actions">
        <button type="button" className="primary-button"
          disabled={busy || !config?.keyConfigured || !consent}
          onClick={() => void generate()}>
          {busy ? "生成中，请耐心等待…" : "生成细纲候选"}
        </button>
        {busy && (
          <button type="button" className="secondary-button" onClick={cancel}>取消生成</button>
        )}
        {!busy && error && consent && (
          <button type="button" className="secondary-button" onClick={() => void generate()}>重试</button>
        )}
        {!config?.keyConfigured && <span className="s1-hint">请先在「模型设置」中配置 API Key。</span>}
      </div>
      <AiStreamStatus busy={busy} mode="progress" chars={liveChars} label="正在生成细纲候选" />
      {error && <p className="s1-error" role="alert">{error}</p>}
      {notice && <p className="library-status" role="status">{notice}</p>}
      {result && (
        <div className="book-meta-results" aria-label="灵感细纲候选">
          <h4>细纲候选（{result.items.length} 条，尚未写入任何作品）</h4>
          <p className="s1-hint">
            模型 {result.model} · {result.totalTokens} token · 约 ¥{result.estimatedCostCny.toFixed(4)} · {result.latencyMs}ms
          </p>
          <ul className="book-meta-list">
            {result.items.map((item, index) => (
              <li key={`${index}-${item.text.slice(0, 12)}`} className="book-meta-item">
                <div className="book-meta-item-body">
                  <pre className="s1-draft-text">{item.text}</pre>
                  {item.note && <p className="s1-hint">{item.note}</p>}
                  {itemNotices[index] && <p className="library-status">{itemNotices[index]}</p>}
                </div>
                <div className="creative-item-actions">
                  <button type="button" className="secondary-button"
                    disabled={!selectedChapter || !!itemBusy}
                    onClick={() => void writeToChapter(index, item.text)}>
                    {itemBusy === `write-${index}` ? "写入中…" : "写入该章纲要"}
                  </button>
                  <button type="button" className="secondary-button"
                    disabled={!!itemBusy}
                    onClick={() => void savePrompt(index, item.text, item.note)}>
                    {itemBusy === `prompt-${index}` ? "保存中…" : "存为提示词"}
                  </button>
                </div>
              </li>
            ))}
          </ul>
          {result.note && <p className="s1-hint">{result.note}</p>}
        </div>
      )}
    </section>
  );
}

interface StudioMetaWorkspaceProps extends StudioApiProps {
  initialKind?: BookMetaKind;
  onSavedNotice?: (message: string) => void;
}

/** Standalone title / synopsis generator using the idea scratchpad. */
export function CreativeStudioMetaWorkspace({
  api, draft, onSaveDraft, initialKind = "title",
}: StudioMetaWorkspaceProps) {
  const [kind, setKind] = useState<BookMetaKind>(initialKind);
  const [brief, setBrief] = useState<CreativeBriefValue>(EMPTY_CREATIVE_BRIEF);
  const [count, setCount] = useState(initialKind === "title" ? 6 : 3);
  const [consent, setConsent] = useState(false);
  const [config, setConfig] = useState<ModelConfigView | null>(null);
  const [preview, setPreview] = useState<ContextPreview | null>(null);
  const [result, setResult] = useState<CreativeStudioGenerateResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [applyingIndex, setApplyingIndex] = useState<number | null>(null);
  const [showConfig, setShowConfig] = useState(false);
  const [liveChars, setLiveChars] = useState(0);
  const { begin, cancel } = useStreamCancel();

  useEffect(() => { setKind(initialKind); }, [initialKind]);
  useEffect(() => { setCount(kind === "title" ? 6 : 3); }, [kind]);

  const reload = useCallback(async () => {
    try {
      const cardIds = brief.knowledgeCardIds;
      const selection = briefReferenceSelection(brief);
      const [cfg, ctx] = await Promise.all([
        api.getModelConfig(),
        loadPreviewWithSelection(
          () => api.previewCreativeStudio(draft),
          (cards) => api.previewCreativeStudio(draft, cards),
          (cards, sel) => api.previewCreativeStudio(draft, cards, sel),
          (sel) => api.previewCreativeStudio(draft, [], sel),
          cardIds, selection,
        ),
      ]);
      setConfig(cfg);
      setPreview(ctx);
    } catch (caught) {
      setError(messageOf(caught, "读取书名/简介生成配置失败。"));
    }
  }, [api, draft, brief.knowledgeCardIds, brief.includeMemo, brief.referenceEntryIds]);

  useEffect(() => { void reload(); }, [reload]);

  const generate = async () => {
    if (busy) return;
    if (!consent) { setError("请确认发送灵感草稿内容后再生成。"); return; }
    const controller = begin();
    setBusy(true); setError(""); setNotice(""); setResult(null); setLiveChars(0);
    try {
      const defaultCount = kind === "title" ? 6 : 3;
      const next = await api.generateCreativeStudio({
        kind: kind === "title" ? "book_title" : "book_synopsis",
        ...briefToPayload(brief),
        ...(count !== defaultCount ? { count } : {}),
        consentSendContext: true,
        draft,
      }, {
        signal: controller.signal,
        onDelta: (text) => setLiveChars((value) => value + text.length),
      });
      setResult(next);
    } catch (caught) {
      setError(streamFailureMessage(caught, "生成失败，请检查模型配置后重试。", controller.signal.aborted));
    } finally {
      setBusy(false);
      setLiveChars(0);
    }
  };

  const adopt = async (index: number, text: string) => {
    if (applyingIndex !== null) return;
    setApplyingIndex(index); setError(""); setNotice("");
    try {
      const next = kind === "title"
        ? { ...draft, workingTitle: text }
        : { ...draft, synopsis: text };
      await onSaveDraft(next);
      setNotice(kind === "title"
        ? `已将「${text}」采用为灵感草稿的工作书名。`
        : "已将所选版本采用为灵感草稿的现有简介。");
    } catch (caught) {
      setError(messageOf(caught, "写入灵感草稿失败，请稍后重试。"));
    } finally {
      setApplyingIndex(null);
    }
  };

  return (
    <section className="s1-section" aria-label="书名与简介（独立灵感）">
      <div className="s1-section-heading">
        <h4>书名 / 简介（独立灵感）</h4>
        <button type="button" className="secondary-button" onClick={() => setShowConfig((value) => !value)}>
          {showConfig ? "收起模型设置" : "模型设置"}
        </button>
      </div>
      {showConfig && <ModelSettingsPanel api={api} readOnly={false} config={config}
        onConfigChange={setConfig} />}
      <div className="book-meta-current">
        <p className="s1-hint">当前工作书名：<strong>{draft.workingTitle || "（未填写）"}</strong></p>
        <p className="s1-hint">现有简介：{draft.synopsis ? draft.synopsis : "（未填写）"}</p>
      </div>
      <div className="outline-tabs" role="tablist" aria-label="生成类型">
        <button type="button" role="tab" aria-selected={kind === "title"}
          className={kind === "title" ? "is-active" : ""}
          onClick={() => { setKind("title"); setResult(null); setNotice(""); setError(""); }}>书名</button>
        <button type="button" role="tab" aria-selected={kind === "synopsis"}
          className={kind === "synopsis" ? "is-active" : ""}
          onClick={() => { setKind("synopsis"); setResult(null); setNotice(""); setError(""); }}>简介</button>
      </div>
      <p className="s1-hint">
        <HintTip>只携带灵感草稿中的想法、大纲与设定（不含任何作品正文）；结果仅作候选，采用后写入灵感草稿。</HintTip>
      </p>
      <details className="s1-context-block" open>
        <summary>将发送的上下文（{preview?.totalChars ?? 0} 字 / 约 {preview?.estimatedPromptTokens ?? 0} token）</summary>
        {preview && preview.blocks.length > 0 ? preview.blocks.map((block) => (
          <div key={block.key} className="rewrite-context-block">
            <strong>{block.label}（{block.chars} 字）</strong>
            <p>{block.text}</p>
          </div>
        )) : <p className="s1-hint">暂无上下文。</p>}
      </details>
      {preview && <p className="s1-hint">包含章节正文：{preview.containsManuscript ? "是" : "否"}。</p>}
      <CreativeBriefPanel
        api={api}
        value={brief}
        onChange={setBrief}
        instructionLabel="附加要求（可选）"
        instructionAria="灵感书名或简介的附加要求"
        instructionPlaceholder={kind === "title" ? "例如：番茄男频，突出系统流与反差感" : "例如：突出主角重生复仇与反转爽点"}
        instructionMaxLength={1200}
        showCount
        count={count}
        countMax={10}
        countLabel={kind === "title" ? "书名候选数" : "简介候选数"}
        onCountChange={setCount}
        knowledgeHint="可关联本机知识卡、灵感备忘录与灵感词条/角色；勾选项会出现在上方上下文预览中。"
        studioMemo={draft.memo ?? ""}
        studioEntries={draft.bibleEntries}
      />
      <label className="s1-consent">
        <input type="checkbox" checked={consent} aria-label="确认发送灵感草稿"
          onChange={(event) => setConsent(event.target.checked)} />
        我确认发送灵感草稿内容用于生成{kind === "title" ? "书名" : "简介"}
      </label>
      <div className="s1-actions">
        <button type="button" className="primary-button"
          disabled={busy || !config?.keyConfigured || !consent}
          onClick={() => void generate()}>
          {busy ? "生成中…" : kind === "title" ? "生成书名候选" : "生成简介候选"}
        </button>
        {busy && (
          <button type="button" className="secondary-button" onClick={cancel}>取消生成</button>
        )}
        {!busy && error && consent && (
          <button type="button" className="secondary-button" onClick={() => void generate()}>重试</button>
        )}
        {!config?.keyConfigured && <span className="s1-hint">请先在「模型设置」中配置 API Key。</span>}
      </div>
      <AiStreamStatus busy={busy} mode="progress" chars={liveChars}
        label={kind === "title" ? "正在生成书名候选" : "正在生成简介候选"} />
      {error && <p className="s1-error" role="alert">{error}</p>}
      {notice && <p className="library-status" role="status">{notice}</p>}
      {result && (
        <div className="book-meta-results" aria-label="书名或简介候选">
          <h4>{kind === "title" ? "书名候选" : "简介候选"}（{result.items.length} 条，尚未写入灵感草稿）</h4>
          <p className="s1-hint">
            模型 {result.model} · {result.totalTokens} token · 约 ¥{result.estimatedCostCny.toFixed(4)} · {result.latencyMs}ms
          </p>
          <ul className="book-meta-list">
            {result.items.map((item, index) => (
              <li key={`${index}-${item.text.slice(0, 12)}`} className="book-meta-item">
                <div className="book-meta-item-body">
                  <pre className="s1-draft-text">{item.text}</pre>
                  {item.note && <p className="s1-hint">{item.note}</p>}
                </div>
                <button type="button" className="secondary-button" disabled={applyingIndex !== null}
                  onClick={() => void adopt(index, item.text)}>
                  {applyingIndex === index ? "写入中…" : kind === "title" ? "采用为工作书名" : "采用为现有简介"}
                </button>
              </li>
            ))}
          </ul>
          {result.note && <p className="s1-hint">{result.note}</p>}
        </div>
      )}
    </section>
  );
}