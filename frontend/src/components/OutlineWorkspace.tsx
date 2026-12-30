import { useCallback, useEffect, useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata,
  ContextPreview,
  ModelConfigView,
  OutlineResult,
} from "../types";
import { ModelSettingsPanel } from "./ModelSettingsPanel";
import { HintTip } from "./HintTip";
import {
  CreativeBriefPanel, EMPTY_CREATIVE_BRIEF, briefToPayload,
  briefReferenceSelection, loadPreviewWithSelection, type CreativeBriefValue,
} from "./CreativeBriefPanel";
import { messageOf } from "../lib/errors";
import { streamFailureMessage, useStreamCancel } from "../lib/useAiStream";
import { AiStreamStatus } from "./AiStreamStatus";

interface OutlineWorkspaceProps {
  projectId: string;
  chapter: ChapterMetadata | null;
  api: WorkbenchApi;
  readOnly: boolean;
  /** Right-rail tab visibility: fetch only while this tab is shown. */
  active?: boolean;
}

/**
 * 2.0 right-rail extension: AI detailed outline (细纲).
 * Plans the open chapter as scene-by-scene beats from the chapter card,
 * settings and prior summaries only. It never sends the chapter body, never
 * edits the manuscript or card and never creates a candidate.
 *
 * B1: streams over SSE (progress mode — scenes arrive as one structured result).
 */
export function OutlineWorkspace({ projectId, chapter, api, readOnly, active = true }: OutlineWorkspaceProps) {
  const [config, setConfig] = useState<ModelConfigView | null>(null);
  const [preview, setPreview] = useState<ContextPreview | null>(null);
  const [result, setResult] = useState<OutlineResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [showConfig, setShowConfig] = useState(false);
  const [ledgerNonce, setLedgerNonce] = useState(0);
  const [brief, setBrief] = useState<CreativeBriefValue>(EMPTY_CREATIVE_BRIEF);
  const [sceneCount, setSceneCount] = useState(4);
  const [consent, setConsent] = useState(false);
  const [liveChars, setLiveChars] = useState(0);
  const { begin, cancel } = useStreamCancel();

  const reload = useCallback(async () => {
    try {
      const cardIds = brief.knowledgeCardIds;
      const selection = briefReferenceSelection(brief);
      const [cfg, ctx] = await Promise.all([
        api.getModelConfig(),
        chapter
          ? loadPreviewWithSelection(
            () => api.getOutlineAiContextPreview(projectId, chapter.id),
            (cards) => api.getOutlineAiContextPreview(projectId, chapter.id, cards),
            (cards, sel) => api.getOutlineAiContextPreview(projectId, chapter.id, cards, sel),
            (sel) => api.getOutlineAiContextPreview(projectId, chapter.id, [], sel),
            cardIds, selection,
          )
          : Promise.resolve(null),
      ]);
      setConfig(cfg);
      setPreview(ctx);
      setError("");
    } catch (err) {
      setError(messageOf(err, "读取细纲配置失败。"));
    }
  }, [api, projectId, chapter, brief.knowledgeCardIds, brief.includeMemo, brief.referenceEntryIds]);

  useEffect(() => {
    if (active) void reload();
  }, [reload, active]);

  const generate = async () => {
    if (readOnly || !chapter) return;
    if (!consent) { setError("请确认发送本次上下文后再生成细纲。"); return; }
    const controller = begin();
    setBusy(true); setError(""); setResult(null); setLiveChars(0);
    try {
      const next = await api.generateOutlineAi(projectId, {
        chapterId: chapter.id,
        ...briefToPayload(brief),
        sceneCount,
        consentSendContext: true,
      }, {
        signal: controller.signal,
        onDelta: (text) => setLiveChars((value) => value + text.length),
      });
      setResult(next);
    } catch (err) {
      setError(streamFailureMessage(err, "细纲生成失败，请检查模型配置后重试。", controller.signal.aborted));
    } finally {
      setBusy(false);
      setLiveChars(0);
      setLedgerNonce((n) => n + 1);
    }
  };

  if (!chapter) {
    return <section className="s1-section"><p className="s1-empty">请先打开一章正文，再生成细纲。</p></section>;
  }

  return (
    <section className="s1-section" aria-label="AI 细纲">
      <div className="s1-section-heading">
        <h4>细纲 · {chapter.title}</h4>
        <button type="button" className="secondary-button" onClick={() => setShowConfig((v) => !v)}>
          {showConfig ? "收起模型设置" : "模型设置"}
        </button>
      </div>

      {showConfig && <ModelSettingsPanel api={api} readOnly={readOnly} config={config} onConfigChange={setConfig} projectId={projectId} ledgerRefresh={ledgerNonce} />}

      <div>
        <p className="s1-hint"><HintTip>细纲依据章卡、设定与前文摘要生成分场推进方案，不携带本章正文；结果只作写作参考，不改动正文或章卡。</HintTip></p>
        <div className="s1-context-list" aria-label="细纲上下文预览">
          {preview && preview.blocks.length > 0 ? preview.blocks.map((block) => (
            <details key={block.key} className="s1-context-block">
              <summary>{block.label}（{block.chars} 字）</summary>
              <p>{block.text}</p>
            </details>
          )) : <p className="s1-hint">暂无可用上下文，请先补充章卡或设定。</p>}
        </div>
        {preview && (
          <p className="s1-hint">
            合计约 {preview.totalChars} 字 / {preview.estimatedPromptTokens} token；包含正文原稿：
            {preview.containsManuscript ? "是" : "否"}。
          </p>
        )}
      </div>

      <label>分场数量
        <input type="number" value={sceneCount} onChange={(e) => setSceneCount(Number(e.target.value) || 4)}
          min={2} max={8} aria-label="分场数量" />
      </label>
      <CreativeBriefPanel
        api={api}
        value={brief}
        onChange={setBrief}
        instructionLabel="细纲侧重（可选）"
        instructionAria="细纲附加要求"
        instructionPlaceholder="例如：先抑后扬、突出守卫刁难"
        instructionMaxLength={1200}
        knowledgeHint="勾选的知识卡、备忘录与词条/角色卡会在上下文预览中显示，并随本次细纲生成发送。"
        projectId={projectId}
      />
      <label className="s1-consent">
        <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} aria-label="确认发送细纲上下文" />
        我确认发送上述上下文用于生成分场细纲
      </label>
      <div className="s1-actions">
        <button type="button" className="primary-button" onClick={() => void generate()}
          disabled={busy || readOnly || !config?.keyConfigured || !consent}>
          {busy ? "生成中…" : "生成细纲"}
        </button>
        {busy && (
          <button type="button" className="secondary-button" onClick={cancel}>取消生成</button>
        )}
        {!busy && error && consent && !readOnly && (
          <button type="button" className="secondary-button" onClick={() => void generate()}>重试</button>
        )}
        {!config?.keyConfigured && <span className="s1-hint">请先在「模型设置」中配置 API Key。</span>}
      </div>

      <AiStreamStatus busy={busy} mode="progress" chars={liveChars} label="正在生成细纲" />

      {error && <p className="s1-error" role="alert">{error}</p>}

      {result && <div className="s1-result" aria-label="细纲结果">
        <h4>细纲结果（仅参考，未改动正文与章卡）</h4>
        <p className="s1-hint">
          模型 {result.model} · {result.totalTokens} token · 约 ¥{result.estimatedCostCny.toFixed(4)} · {result.latencyMs}ms
          · {result.scenes.length} 场
        </p>
        <ol className="s1-outline-scenes" aria-label="细纲分场">
          {result.scenes.map((scene) => (
            <li key={scene.index} className="s1-outline-scene">
              <header><strong>场景 {scene.index} · {scene.title}</strong></header>
              {scene.purpose && <p className="s1-outline-purpose">目的：{scene.purpose}</p>}
              {scene.beats.length > 0 && (
                <ul className="s1-outline-beats">
                  {scene.beats.map((beat, index) => <li key={`${scene.index}-${index}`}>{beat}</li>)}
                </ul>
              )}
              {scene.conflict && <p className="s1-hint">冲突：{scene.conflict}</p>}
              {scene.turn && <p className="s1-hint">转折：{scene.turn}</p>}
            </li>
          ))}
        </ol>
        {result.note && <p className="s1-hint">{result.note}</p>}
      </div>}
    </section>
  );
}

