import { useCallback, useEffect, useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  ContextPreview, CreativeGenerateResult, CreativeStudioDraft,
  CreativeStudioGenerateResult, ModelConfigView, OutlineDocument,
} from "../types";
import { ModelSettingsPanel } from "./ModelSettingsPanel";
import { HintTip } from "./HintTip";
import {
  CreativeBriefPanel, EMPTY_CREATIVE_BRIEF, briefToPayload,
  briefReferenceSelection, loadPreviewWithSelection,
  type CreativeBriefValue,
} from "./CreativeBriefPanel";
import { messageOf } from "../lib/errors";
import { streamFailureMessage, useStreamCancel } from "../lib/useAiStream";
import { AiStreamStatus } from "./AiStreamStatus";

interface OutlineGeneratorProps {
  api: WorkbenchApi;
  mode: "project" | "standalone";
  projectId?: string;
  studioDraft?: CreativeStudioDraft;
  readOnly?: boolean;
  onApplyOutline: (outline: OutlineDocument) => void;
}

const CN_NUM = "[0-9一二三四五六七八九十百千两]+";

function cleanOutlineLine(raw: string): string {
  return raw
    .replace(/^[\s>#*\-+]+/, "")
    .replace(/\*\*/g, "")
    .replace(/^[（(]?\d+[）).、]\s*/, "")
    .trim();
}

/**
 * Parse a model-written outline into the local OutlineDocument shape.
 * Supports lines such as「第一卷 卷名：卷目标」and「第1章 章名：纲要点」.
 * Returns null when no volume/chapter structure can be recognized.
 */
export function parseOutlineCandidate(text: string): OutlineDocument | null {
  const volumePattern = new RegExp(
    `^(?:第\\s*${CN_NUM}\\s*卷|卷\\s*${CN_NUM})?\\s*[：:、.\\-\\s]*(.*)$`,
  );
  const chapterPattern = new RegExp(
    `^(?:第\\s*${CN_NUM}\\s*章|章节?\\s*[0-9]+)[\\s：:、.\\-]*(.*)$`,
  );
  const splitTitleSummary = (value: string): [string, string] => {
    const match = value.match(/^(.{1,60}?)[：:｜|]\s*(.+)$/);
    if (match) return [match[1].trim(), match[2].trim()];
    return [value.trim(), ""];
  };

  const volumes: OutlineDocument["volumes"] = [];
  let current: OutlineDocument["volumes"][number] | null = null;
  let recognized = 0;

  for (const rawLine of (text || "").split(/\r?\n/)) {
    const line = cleanOutlineLine(rawLine);
    if (!line) continue;

    const isChapter = new RegExp(`^(?:第\\s*${CN_NUM}\\s*章|章节?\\s*[0-9]+)`).test(line);
    const isVolume = !isChapter
      && new RegExp(`^(?:第\\s*${CN_NUM}\\s*卷|卷\\s*${CN_NUM})`).test(line);

    if (isVolume) {
      const match = line.match(volumePattern);
      const rest = (match?.[1] ?? "").trim();
      const [title, summary] = splitTitleSummary(rest);
      current = {
        title: title || `第${volumes.length + 1}卷`,
        summary,
        chapters: [],
      };
      volumes.push(current);
      recognized += 1;
      continue;
    }
    if (isChapter) {
      if (!current) {
        current = { title: "第一卷", summary: "", chapters: [] };
        volumes.push(current);
      }
      const match = line.match(chapterPattern);
      const rest = (match?.[1] ?? "").trim();
      const [title, summary] = splitTitleSummary(rest);
      current.chapters.push({
        title: title || `第${current.chapters.length + 1}章`,
        summary,
      });
      recognized += 1;
      continue;
    }
    if (current && !current.chapters.length && line.length <= 300) {
      current.summary = current.summary ? `${current.summary}\n${line}` : line;
    }
  }

  if (!recognized) return null;
  return { volumes };
}


/** AI 大纲生成器：既可用于当前作品，也可用于独立灵感草稿。 */
export function OutlineGenerator({
  api, mode, projectId, studioDraft, readOnly = false, onApplyOutline,
}: OutlineGeneratorProps) {
  const standalone = mode === "standalone";
  const [config, setConfig] = useState<ModelConfigView | null>(null);
  const [preview, setPreview] = useState<ContextPreview | null>(null);
  const [brief, setBrief] = useState<CreativeBriefValue>(EMPTY_CREATIVE_BRIEF);
  const [count, setCount] = useState(2);
  const [consent, setConsent] = useState(false);
  const [result, setResult] = useState<
    CreativeGenerateResult | CreativeStudioGenerateResult | null
  >(null);
  const [busy, setBusy] = useState(false);
  const [itemBusy, setItemBusy] = useState("");
  const [showConfig, setShowConfig] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [itemNotices, setItemNotices] = useState<Record<number, string>>({});
  const [liveChars, setLiveChars] = useState(0);
  const { begin, cancel } = useStreamCancel();

  const reload = useCallback(async () => {
    try {
      const draft = studioDraft ?? {
        idea: "", workingTitle: "", synopsis: "", memo: "",
        outline: { volumes: [] }, bibleEntries: [],
      };
      const cfg = await api.getModelConfig();
      const selection = briefReferenceSelection(brief);
      const ctx = standalone
        ? await loadPreviewWithSelection(
          () => api.previewCreativeStudio(draft),
          (cards) => api.previewCreativeStudio(draft, cards),
          (cards, sel) => api.previewCreativeStudio(draft, cards, sel),
          (sel) => api.previewCreativeStudio(draft, [], sel),
          brief.knowledgeCardIds, selection,
        )
        : await loadPreviewWithSelection(
          () => api.getCreativeContextPreview(projectId ?? ""),
          (cards) => api.getCreativeContextPreview(projectId ?? "", cards),
          (cards, sel) => api.getCreativeContextPreview(projectId ?? "", cards, sel),
          (sel) => api.getCreativeContextPreview(projectId ?? "", [], sel),
          brief.knowledgeCardIds, selection,
        );
      setConfig(cfg);
      setPreview(ctx);
    } catch (caught) {
      setError(messageOf(caught, "读取大纲生成配置失败。"));
    }
  }, [
    api, standalone, projectId, studioDraft,
    brief.knowledgeCardIds, brief.includeMemo, brief.referenceEntryIds,
  ]);

  useEffect(() => { void reload(); }, [reload]);

  const generate = async () => {
    if (busy || (!standalone && readOnly)) return;
    if (!consent) {
      setError(standalone
        ? "请确认发送灵感草稿与创作要求后再生成大纲。"
        : "请确认发送作品现状、设定与创作要求后再生成大纲。");
      return;
    }
    if (standalone && !studioDraft) return;
    const controller = begin();
    setBusy(true); setError(""); setNotice(""); setResult(null); setItemNotices({}); setLiveChars(0);
    const stream = {
      signal: controller.signal,
      onDelta: (text: string) => setLiveChars((value) => value + text.length),
    };
    try {
      const payload = briefToPayload(brief);
      const next = standalone
        ? await api.generateCreativeStudio({
          kind: "outline", ...payload, count, consentSendContext: true, draft: studioDraft!,
        }, stream)
        : await api.generateCreative(projectId ?? "", {
          kind: "outline", ...payload, count, consentSendContext: true,
        }, stream);
      setResult(next);
    } catch (caught) {
      setError(streamFailureMessage(caught, "大纲生成失败，请检查模型配置后重试。", controller.signal.aborted));
    } finally {
      setBusy(false);
      setLiveChars(0);
    }
  };

  const copyItem = async (index: number, text: string) => {
    setError(""); setNotice("");
    try {
      await navigator.clipboard.writeText(text);
      setNotice(`已复制第 ${index + 1} 条大纲候选。`);
    } catch {
      setError("复制失败，请手动选中文本复制。");
    }
  };

  const applyItem = (index: number, text: string) => {
    if (!standalone && readOnly) return;
    const parsed = parseOutlineCandidate(text);
    if (!parsed) {
      setError("未能从候选里识别出「第X卷 / 第X章」结构；请复制文本后手动整理到编辑区。");
      return;
    }
    setError(""); setNotice("");
    onApplyOutline(parsed);
    setItemNotices((rows) => ({ ...rows, [index]: "已写入大纲编辑区（尚未保存，请确认后保存大纲）。" }));
  };

  const savePrompt = async (index: number, text: string, note: string) => {
    if (itemBusy) return;
    setItemBusy(`prompt-${index}`); setError("");
    try {
      await api.createPrompt({
        title: `大纲生成·${text.replace(/\s+/g, " ").slice(0, 14) || "候选"}`,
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
    <section className="s1-section outline-generator" aria-label="AI 大纲生成器">
      <div className="s1-section-heading">
        <h4>AI 大纲生成器</h4>
        <button type="button" className="secondary-button" onClick={() => setShowConfig((v) => !v)}>
          {showConfig ? "收起模型设置" : "模型设置"}
        </button>
      </div>
      {showConfig && (
        <ModelSettingsPanel
          api={api}
          readOnly={standalone ? false : readOnly}
          config={config}
          onConfigChange={setConfig}
          projectId={standalone ? undefined : projectId}
        />
      )}
      <p className="s1-hint">
        <HintTip>结合提示词模板、类型/风格/简介、核心指令、补充信息与关联知识卡生成整书大纲候选；结果只作参考，确认后才会写入大纲编辑区。</HintTip>
      </p>
      <details className="s1-context-block" open>
        <summary>将发送的上下文（{preview?.totalChars ?? 0} 字 / 约 {preview?.estimatedPromptTokens ?? 0} token）</summary>
        {preview && preview.blocks.length > 0 ? preview.blocks.map((block) => (
          <div key={block.key} className="rewrite-context-block">
            <strong>{block.label}（{block.chars} 字）</strong>
            <p>{block.text}</p>
          </div>
        )) : <p className="s1-hint">暂无上下文，也可以直接在下方填写创作要求。</p>}
      </details>
      <CreativeBriefPanel
        api={api}
        value={brief}
        onChange={setBrief}
        instructionLabel="大纲补充要求（可选）"
        instructionAria="AI 大纲生成补充要求"
        instructionPlaceholder="例如：先写第一卷 3 万字，主角在第三章拿到核心金手指"
        instructionMaxLength={1600}
        showCount
        count={count}
        countMax={5}
        countLabel="大纲候选数"
        onCountChange={setCount}
        knowledgeHint="勾选的知识卡、备忘录与词条/角色卡会随本次大纲生成一起作为参考；不会读取任何章节正文。"
        projectId={standalone ? undefined : projectId}
        studioMemo={standalone ? studioDraft?.memo ?? "" : undefined}
        studioEntries={standalone ? studioDraft?.bibleEntries : undefined}
      />
      <label className="s1-consent">
        <input type="checkbox" checked={consent} aria-label="确认发送上下文用于生成大纲"
          onChange={(event) => setConsent(event.target.checked)} />
        {standalone
          ? "我确认发送灵感草稿与创作要求用于生成整书大纲"
          : "我确认发送作品现状、大纲、设定与创作要求用于生成整书大纲"}
      </label>
      <div className="s1-actions">
        <button type="button" className="primary-button"
          disabled={busy || (!standalone && readOnly) || !config?.keyConfigured || !consent}
          onClick={() => void generate()}>
          {busy ? "生成中，请耐心等待…" : "生成大纲候选"}
        </button>
        {busy && (
          <button type="button" className="secondary-button" onClick={cancel}>取消生成</button>
        )}
        {!busy && error && consent && (standalone || !readOnly) && (
          <button type="button" className="secondary-button" onClick={() => void generate()}>重试</button>
        )}
        {!config?.keyConfigured && <span className="s1-hint">请先在「模型设置」中配置 API Key。</span>}
      </div>
      <AiStreamStatus busy={busy} mode="progress" chars={liveChars} label="正在生成大纲候选" />
      {error && <p className="s1-error" role="alert">{error}</p>}
      {notice && <p className="library-status" role="status">{notice}</p>}
      {result && (
        <div className="book-meta-results" aria-label="AI 大纲候选">
          <h4>大纲候选（{result.items.length} 条，尚未覆盖现有大纲）</h4>
          <p className="s1-hint">
            模型 {result.model} · {result.totalTokens} token · 约 ¥{result.estimatedCostCny.toFixed(4)} · {result.latencyMs}ms
          </p>
          <ul className="book-meta-list">
            {result.items.map((item, index) => (
              <li key={`${index}-${item.text.slice(0, 14)}`} className="book-meta-item">
                <div className="book-meta-item-body">
                  <pre className="s1-draft-text">{item.text}</pre>
                  {item.note && <p className="s1-hint">{item.note}</p>}
                  {itemNotices[index] && <p className="library-status">{itemNotices[index]}</p>}
                </div>
                <div className="creative-item-actions">
                  <button type="button" className="secondary-button"
                    disabled={!!itemBusy}
                    onClick={() => void copyItem(index, item.text)}>复制</button>
                  <button type="button" className="secondary-button"
                    disabled={(!standalone && readOnly) || !!itemBusy}
                    onClick={() => applyItem(index, item.text)}>写入大纲</button>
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