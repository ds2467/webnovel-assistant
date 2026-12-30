import { useCallback, useEffect, useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  BookMetaGenerateResult,
  BookMetaKind,
  ContextPreview,
  ModelConfigView,
  ProjectOverview,
  ProjectSummary,
} from "../types";
import { ModelSettingsPanel } from "./ModelSettingsPanel";
import { HintTip } from "./HintTip";
import {
  CreativeBriefPanel, EMPTY_CREATIVE_BRIEF, briefHasMaterial, briefToPayload,
  briefReferenceSelection, loadPreviewWithSelection, type CreativeBriefValue,
} from "./CreativeBriefPanel";
import { messageOf } from "../lib/errors";
import { streamFailureMessage, useStreamCancel } from "../lib/useAiStream";
import { AiStreamStatus } from "./AiStreamStatus";

interface BookMetaWorkspaceProps {
  api: WorkbenchApi;
  projectId: string;
  initialKind?: BookMetaKind;
  readOnly: boolean;
  /** Notify App after metadata was adopted so the shelf / header refresh. */
  onProjectUpdated?: (summary: ProjectSummary) => void;
}

/**
 * P0-3: book title / synopsis generator.
 * Sends only outline + settings + existing metadata (never chapter prose).
 * Suggestions are advisory; clicking「采用」explicitly PATCHes project metadata.
 */
export function BookMetaWorkspace({
  api, projectId, initialKind = "title", readOnly, onProjectUpdated,
}: BookMetaWorkspaceProps) {
  const [kind, setKind] = useState<BookMetaKind>(initialKind);
  const [brief, setBrief] = useState<CreativeBriefValue>(EMPTY_CREATIVE_BRIEF);
  const [count, setCount] = useState(initialKind === "title" ? 6 : 3);
  const [consent, setConsent] = useState(false);
  const [config, setConfig] = useState<ModelConfigView | null>(null);
  const [preview, setPreview] = useState<ContextPreview | null>(null);
  const [overview, setOverview] = useState<ProjectOverview | null>(null);
  const [result, setResult] = useState<BookMetaGenerateResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [applyingIndex, setApplyingIndex] = useState<number | null>(null);
  const [showConfig, setShowConfig] = useState(false);
  const [ledgerNonce, setLedgerNonce] = useState(0);
  const [liveChars, setLiveChars] = useState(0);
  const { begin, cancel } = useStreamCancel();

  const reload = useCallback(async () => {
    try {
      const cardIds = brief.knowledgeCardIds;
      const selection = briefReferenceSelection(brief);
      const [cfg, ctx, info] = await Promise.all([
        api.getModelConfig(),
        loadPreviewWithSelection(
          () => api.getBookMetaContextPreview(projectId),
          (cards) => api.getBookMetaContextPreview(projectId, cards),
          (cards, sel) => api.getBookMetaContextPreview(projectId, cards, sel),
          (sel) => api.getBookMetaContextPreview(projectId, [], sel),
          cardIds, selection,
        ),
        api.getProjectOverview(projectId),
      ]);
      setConfig(cfg);
      setPreview(ctx);
      setOverview(info);
      setError("");
    } catch (err) {
      setError(messageOf(err, "读取书名/简介生成配置失败。"));
    }
  }, [api, projectId, brief.knowledgeCardIds, brief.includeMemo, brief.referenceEntryIds]);

  useEffect(() => { void reload(); }, [reload]);
  useEffect(() => { setCount(kind === "title" ? 6 : 3); }, [kind]);

  const hasOutline = !!preview?.blocks.some(
    (block) => block.key === "outline" && !block.text.startsWith("（暂无"),
  );
  const hasSettings = !!preview?.blocks.some(
    (block) => block.key === "settings" && block.text.trim().length > 0,
  );
  const hasMaterial = hasOutline || hasSettings;

  const generate = async () => {
    if (readOnly || busy) return;
    if (!consent) { setError("请确认发送作品现状、大纲与设定后再生成。"); return; }
    if (!hasMaterial && !briefHasMaterial(brief)) {
      setError("作品还没有大纲与设定，请先补充大纲/设定，或在创作要求里填写类型、简介或具体指令后再生成。");
      return;
    }
    const controller = begin();
    setBusy(true); setError(""); setNotice(""); setResult(null); setLiveChars(0);
    try {
      const briefPayload = briefToPayload(brief);
      const defaultCount = kind === "title" ? 6 : 3;
      const next = await api.generateBookMeta(projectId, {
        kind,
        ...briefPayload,
        ...(count !== defaultCount ? { count } : {}),
        consentSendContext: true,
      }, {
        signal: controller.signal,
        onDelta: (text) => setLiveChars((value) => value + text.length),
      });
      setResult(next);
    } catch (err) {
      setError(streamFailureMessage(err, "生成失败，请检查模型配置后重试。", controller.signal.aborted));
    } finally {
      setBusy(false);
      setLiveChars(0);
      setLedgerNonce((value) => value + 1);
    }
  };

  const adopt = async (index: number, text: string) => {
    if (readOnly || applyingIndex !== null || !result) return;
    const resultKind = result.kind;
    setApplyingIndex(index); setError(""); setNotice("");
    try {
      const payload = resultKind === "title" ? { name: text } : { description: text };
      const updated = await api.updateProjectMetadata(projectId, payload);
      onProjectUpdated?.(updated);
      setOverview(await api.getProjectOverview(projectId));
      setNotice(resultKind === "title"
        ? `已将「${text}」采用为作品书名，并写入作品信息。`
        : "已将所选版本采用为作品简介，并写入作品信息。");
    } catch (err) {
      setError(messageOf(err, "写入作品信息失败，请稍后重试。"));
    } finally {
      setApplyingIndex(null);
    }
  };

  return (
    <section className="s1-section" aria-label="书名与简介">
      <div className="s1-section-heading">
        <h4>书名 / 简介</h4>
        <button type="button" className="secondary-button" onClick={() => setShowConfig((value) => !value)}>
          {showConfig ? "收起模型设置" : "模型设置"}
        </button>
      </div>
      {showConfig && <ModelSettingsPanel api={api} readOnly={readOnly} config={config}
        onConfigChange={setConfig} projectId={projectId} ledgerRefresh={ledgerNonce} />}

      <div className="book-meta-current">
        <p className="s1-hint">
          当前书名：<strong>{overview?.name ?? "（读取中…）"}</strong>
          {overview?.targetWords ? ` · 目标 ${overview.targetWords.toLocaleString("zh-CN")} 字` : ""}
        </p>
        {overview?.tags && overview.tags.length > 0 && (
          <p className="s1-hint">标签：{overview.tags.join("、")}</p>
        )}
        <p className="s1-hint">
          当前简介：{overview?.description ? overview.description : "（未填写）"}
        </p>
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
        <HintTip>生成只携带作品现状、大纲与设定（不含任何章节正文），可逐块核对；结果仅作候选，点「采用」才会写入作品信息。</HintTip>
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
      {preview && (
        <p className="s1-hint">包含章节正文：{preview.containsManuscript ? "是" : "否"}。</p>
      )}

      <CreativeBriefPanel
        api={api}
        value={brief}
        onChange={setBrief}
        instructionLabel="附加要求（可选）"
        instructionAria="书名或简介的附加要求"
        instructionPlaceholder={kind === "title" ? "例如：番茄男频，突出系统流与反差感" : "例如：突出主角重生复仇与反转爽点"}
        instructionMaxLength={1200}
        showCount
        count={count}
        countMax={10}
        countLabel={kind === "title" ? "书名候选数" : "简介候选数"}
        onCountChange={setCount}
        knowledgeHint="勾选的知识卡、备忘录与词条/角色卡会出现在上下文预览中并随本次生成发送；不会读取任何章节正文。"
        projectId={projectId}
      />
      <label className="s1-consent">
        <input type="checkbox" checked={consent} aria-label="确认发送作品设定与大纲"
          onChange={(event) => setConsent(event.target.checked)} />
        我确认发送作品现状、大纲与设定用于生成{kind === "title" ? "书名" : "简介"}
      </label>
      <div className="s1-actions">
        <button type="button" className="primary-button" disabled={busy || readOnly || !config?.keyConfigured || !consent}
          onClick={() => void generate()}>
          {busy ? "生成中…" : kind === "title" ? "生成书名候选" : "生成简介候选"}
        </button>
        {busy && (
          <button type="button" className="secondary-button" onClick={cancel}>取消生成</button>
        )}
        {!busy && error && consent && !readOnly && (
          <button type="button" className="secondary-button" onClick={() => void generate()}>重试</button>
        )}
        {!config?.keyConfigured && <span className="s1-hint">请先在「模型设置」中配置 API Key。</span>}
        {readOnly && <span className="s1-hint">当前项目只读，可以查看但不能生成或采用。</span>}
        {!hasMaterial && <span className="s1-hint">作品还没有大纲与设定，请先补充或在「创作要求」里填写类型/简介/具体指令。</span>}
      </div>

      <AiStreamStatus busy={busy} mode="progress" chars={liveChars} label={kind === "title" ? "正在生成书名候选" : "正在生成简介候选"} />

      {error && <p className="s1-error" role="alert">{error}</p>}
      {notice && <p className="library-status" role="status">{notice}</p>}

      {result && (
        <div className="book-meta-results" aria-label="书名或简介候选">
          <h4>{result.kind === "title" ? "书名候选" : "简介候选"}（{result.items.length} 条，尚未写入作品信息）</h4>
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
                <button type="button" className="secondary-button" disabled={readOnly || applyingIndex !== null}
                  onClick={() => void adopt(index, item.text)}>
                  {applyingIndex === index ? "写入中…" : result.kind === "title" ? "采用为书名" : "采用为简介"}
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
