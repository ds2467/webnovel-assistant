import { useCallback, useEffect, useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata, ContextPreview, MemoryExtractResult, MemoryItem, MemoryRecallResult,
  MemoryView, Project,
} from "../types";
import { messageOf } from "../lib/errors";
import { streamFailureMessage, useStreamCancel } from "../lib/useAiStream";
import { AiStreamStatus } from "./AiStreamStatus";
import { HintTip } from "./HintTip";

interface MemoryProps {
  project: Project;
  api: WorkbenchApi;
  chapter: ChapterMetadata | null;
  readOnly: boolean;
}

/** Long-form memory 2.0: pending extraction ledger, canon adoption and hybrid recall. */
export function MemoryWorkspace({ project, api, readOnly }: MemoryProps) {
  const [view, setView] = useState<MemoryView | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [switchBusy, setSwitchBusy] = useState(false);

  const [selectedChapterId, setSelectedChapterId] = useState("");
  const [preview, setPreview] = useState<ContextPreview | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [consent, setConsent] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [liveChars, setLiveChars] = useState(0);
  const [extractResult, setExtractResult] = useState<MemoryExtractResult | null>(null);
  const [extractError, setExtractError] = useState("");
  const cancelSlot = useStreamCancel();

  const [busyItem, setBusyItem] = useState("");

  const [recallQuery, setRecallQuery] = useState("");
  const [recallResult, setRecallResult] = useState<MemoryRecallResult | null>(null);
  const [recallBusy, setRecallBusy] = useState(false);
  const [recallError, setRecallError] = useState("");

  const reload = useCallback(async () => {
    if (typeof api.getMemory !== "function") {
      setError("记忆账本接口暂不可用。");
      return;
    }
    setLoading(true);
    try {
      setView(await api.getMemory(project.projectId));
    } catch (err) {
      setError(messageOf(err, "记忆账本读取失败。"));
    } finally {
      setLoading(false);
    }
  }, [api, project.projectId]);
  useEffect(() => { void reload(); }, [reload]);

  const toggleAuto = async (next: boolean) => {
    if (readOnly || switchBusy || typeof api.updateMemorySettings !== "function") return;
    setSwitchBusy(true);
    setError("");
    try {
      setView(await api.updateMemorySettings(project.projectId, next));
    } catch (err) {
      setError(messageOf(err, "自动抽取开关保存失败。"));
    } finally {
      setSwitchBusy(false);
    }
  };

  const prepareExtract = async (chapterId: string) => {
    if (readOnly) return;
    setSelectedChapterId(chapterId);
    setPreview(null);
    setConsent(false);
    setExtractResult(null);
    setExtractError("");
    if (typeof api.getMemoryExtractionPreview !== "function") return;
    setPreviewBusy(true);
    try {
      setPreview(await api.getMemoryExtractionPreview(project.projectId, chapterId));
    } catch (err) {
      setExtractError(messageOf(err, "抽取上下文预览读取失败，可重试或直接抽取。"));
    } finally {
      setPreviewBusy(false);
    }
  };

  const runExtract = async () => {
    if (!selectedChapterId) return;
    if (readOnly) { setExtractError("项目处于只读保护，不能抽取记忆。"); return; }
    if (!consent) { setExtractError("请确认发送抽取上下文后再开始抽取。"); return; }
    if (typeof api.extractMemory !== "function") { setExtractError("记忆抽取接口暂不可用。"); return; }
    const controller = cancelSlot.begin();
    setExtracting(true);
    setExtractError("");
    setExtractResult(null);
    setLiveChars(0);
    try {
      const next = await api.extractMemory(project.projectId, selectedChapterId, {
        onDelta: (text) => {
          if (!controller.signal.aborted) setLiveChars((count) => count + text.length);
        },
        signal: controller.signal,
      });
      if (!controller.signal.aborted) {
        setExtractResult(next);
        setPreview(null);
        setConsent(false);
        await reload();
      }
    } catch (err) {
      setExtractError(streamFailureMessage(
        err, "记忆抽取失败，请检查模型配置后重试。", controller.signal.aborted,
      ));
    } finally {
      setExtracting(false);
    }
  };

  const confirmItem = async (item: MemoryItem) => {
    if (readOnly || busyItem) return;
    setBusyItem(item.itemId);
    setError("");
    setNote("");
    try {
      const result = await api.confirmMemoryItem(project.projectId, item.itemId);
      setNote(result.note || `已入典：${itemHeadline(item)}`);
      await reload();
    } catch (err) {
      setError(messageOf(err, "确认入典失败，请稍后重试。"));
    } finally {
      setBusyItem("");
    }
  };

  const dismissItem = async (item: MemoryItem) => {
    if (readOnly || busyItem) return;
    setBusyItem(item.itemId);
    setError("");
    setNote("");
    try {
      await api.dismissMemoryItem(project.projectId, item.itemId);
      setNote(`已驳回「${itemHeadline(item)}」，正典与伏笔台账未改动。`);
      await reload();
    } catch (err) {
      setError(messageOf(err, "驳回失败，请稍后重试。"));
    } finally {
      setBusyItem("");
    }
  };

  const runRecall = async () => {
    const query = recallQuery.trim();
    if (!query) { setRecallError("请输入要测试召回的关键词或句子。"); return; }
    if (typeof api.recallMemory !== "function") { setRecallError("召回接口暂不可用。"); return; }
    setRecallBusy(true);
    setRecallError("");
    setRecallResult(null);
    try {
      setRecallResult(await api.recallMemory(project.projectId, { query, limit: 5 }));
    } catch (err) {
      setRecallError(messageOf(err, "召回测试失败，可尝试重建检索索引。"));
    } finally {
      setRecallBusy(false);
    }
  };

  const pendingChapters = view?.pendingChapters ?? [];
  const pending = view?.pending ?? [];
  const confirmed = view?.confirmed ?? [];
  const dismissed = view?.dismissed ?? [];

  return <section className="s1-section">
    <div className="s1-section-heading"><div>
      <h4>长篇记忆 2.0（抽取 → 确认入典 → 混合召回）</h4>
      <p className="s1-hint"><HintTip>保存或采纳章节后可按开关自动抽取人物状态、关系与伏笔变化；抽取结果先进入待确认账本，确认入典才写入设定圣经或伏笔台账。单章单次调用，输出上限约 1600 token。</HintTip></p>
    </div></div>

    <label className="s1-consent">
      <input type="checkbox" aria-label="保存或采纳后自动抽取" checked={view?.autoExtract ?? false}
        disabled={readOnly || switchBusy || !view}
        onChange={(event) => void toggleAuto(event.target.checked)} />
      保存或采纳章节后自动抽取记忆（结果仅进入待确认账本，不会直接改设定）
    </label>
    {readOnly && <p className="s1-hint">项目处于只读保护，可查看记忆账本，但不能抽取、入典或切换开关。</p>}
    {loading && !view && <p className="s1-hint">正在读取记忆账本…</p>}
    {error && <p className="bible-error" role="alert">{error}</p>}

    <div className="s1-memory-extract" aria-label="待抽取章节">
      <div className="s1-section-heading"><div>
        <h5>待抽取章节（{pendingChapters.length}）</h5>
        <p className="s1-hint">已抽取 {view?.extractedChapterCount ?? 0} 章；保存新章或正文变更后会出现在这里。</p>
      </div></div>
      {pendingChapters.length === 0
        ? <p className="s1-empty">暂无待抽取章节，所有已保存正文都已抽取过记忆。</p>
        : <ul className="s1-memory-chapters">{pendingChapters.map((item) => (
          <li key={item.chapterId}>
            <span><strong>{item.title}</strong> 第{item.chapterNumber}章 · {item.wordCount} 字 · {item.reason === "changed" ? "正文已变更" : "新保存"}</span>
            <button type="button" className="secondary-button"
              disabled={readOnly || extracting || previewBusy}
              onClick={() => void prepareExtract(item.chapterId)}>抽取记忆</button>
          </li>
        ))}</ul>}
    </div>

    {selectedChapterId && <div className="s1-ai-preview" aria-label="记忆抽取">
      {previewBusy && <p className="s1-hint">正在准备抽取上下文…</p>}
      {!previewBusy && preview && (
        <div className="s1-context-list" aria-label="抽取上下文预览">
          {preview.blocks.map((block) => (
            <details key={block.key} className="s1-context-block">
              <summary>{block.label}（{block.chars} 字）</summary>
              <p>{block.text}</p>
            </details>
          ))}
        </div>
      )}
      {!previewBusy && preview && (
        <p className="s1-hint">合计约 {preview.totalChars} 字 / {preview.estimatedPromptTokens} token；包含正文：{preview.containsManuscript ? "是" : "否"}。</p>
      )}
      {!previewBusy && !preview && (
        <p className="s1-hint">未能读取上下文预览，可直接确认发送本地已保存正文节选用于抽取。</p>
      )}
      {!previewBusy && (
        <>
          <label className="s1-consent">
            <input type="checkbox" checked={consent} aria-label="确认发送抽取上下文"
              onChange={(event) => setConsent(event.target.checked)} />
            我确认发送上述上下文（含本章正文节选）用于记忆抽取
          </label>
          <div className="s1-actions">
            <button type="button" className="primary-button"
              disabled={extracting || readOnly || !consent}
              onClick={() => void runExtract()}>{extracting ? "抽取中…" : "开始抽取"}</button>
            {extracting && <button type="button" className="secondary-button" onClick={cancelSlot.cancel}>取消生成</button>}
          </div>
        </>
      )}
      <AiStreamStatus busy={extracting} mode="progress" chars={liveChars} label="正在抽取记忆" />
      {extractError && <p className="s1-error" role="alert">{extractError}</p>}
      {extractResult && <p className="s1-success" role="status">
        本次抽取新增 {extractResult.added} 条、替换旧待确认 {extractResult.replaced} 条、跳过重复 {extractResult.skipped} 条；
        模型 {extractResult.model || "未记录"} · {extractResult.totalTokens} token · 约 ¥{extractResult.estimatedCostCny.toFixed(4)} · {extractResult.latencyMs}ms。
        {extractResult.note}
      </p>}
    </div>}

    <div className="s1-memory-ledger" aria-label="待确认账本">
      <div className="s1-section-heading"><div>
        <h5>待确认账本（{pending.length}）</h5>
        <p className="s1-hint">确认入典会写入设定圣经（人物状态/关系）或伏笔台账；驳回不改动正典。</p>
      </div></div>
      {note && <p className="s1-success" role="status">{note}</p>}
      {pending.length === 0
        ? <p className="s1-empty">暂无待确认记忆条目。</p>
        : <ul className="s1-memory-list" aria-label="待确认记忆">{pending.map((item) => (
          <li key={item.itemId} className="s1-memory-item">
            <header>
              <strong>{itemHeadline(item)}</strong>
              <span>第{item.chapterNumber}章{actionLabel(item.action) ? ` · ${actionLabel(item.action)}` : ""}</span>
            </header>
            <p>{item.summary}</p>
            {item.detail && <p className="s1-hint">{item.detail}</p>}
            {item.evidence && <blockquote>{item.evidence}</blockquote>}
            <div className="s1-actions">
              <button type="button" className="primary-button"
                disabled={readOnly || busyItem === item.itemId}
                onClick={() => void confirmItem(item)}>确认入典</button>
              <button type="button" className="secondary-button"
                disabled={readOnly || busyItem === item.itemId}
                onClick={() => void dismissItem(item)}>驳回</button>
            </div>
          </li>
        ))}</ul>}
    </div>

    <div className="s1-memory-history">
      <details>
        <summary>已确认入典（{confirmed.length}）</summary>
        {confirmed.length === 0
          ? <p className="s1-empty">暂无已确认条目。</p>
          : <ul className="s1-memory-list">{confirmed.map((item) => (
            <li key={item.itemId}><strong>{itemHeadline(item)}</strong>：{item.summary}</li>
          ))}</ul>}
      </details>
      <details>
        <summary>已驳回（{dismissed.length}）</summary>
        {dismissed.length === 0
          ? <p className="s1-empty">暂无已驳回条目。</p>
          : <ul className="s1-memory-list">{dismissed.map((item) => (
            <li key={item.itemId}><strong>{itemHeadline(item)}</strong>：{item.summary}</li>
          ))}</ul>}
      </details>
    </div>

    <div className="s1-memory-recall" aria-label="召回测试">
      <div className="s1-section-heading"><div>
        <h5>混合召回测试</h5>
        <p className="s1-hint"><HintTip>关键词（FTS5）与本地向量（词袋哈希，不调用外部 embedding 服务）混合排序，仅覆盖已确认记忆与章节摘要。</HintTip></p>
      </div></div>
      <div className="s1-actions">
        <input aria-label="召回测试查询" placeholder="例如：林岚的旧伤" value={recallQuery}
          onChange={(event) => setRecallQuery(event.target.value)}
          onKeyDown={(event) => { if (event.key === "Enter") void runRecall(); }} />
        <button type="button" className="secondary-button"
          disabled={recallBusy || !recallQuery.trim()}
          onClick={() => void runRecall()}>{recallBusy ? "召回中…" : "测试召回"}</button>
      </div>
      {recallError && <p className="s1-error" role="alert">{recallError}</p>}
      {recallResult && <div aria-label="召回结果">
        <p className="s1-hint">
          查询「{recallResult.query}」· 混合召回 · 候选 {recallResult.searched} 条 · 命中 {recallResult.hits.length} 条
        </p>
        {recallResult.hits.length === 0
          ? <p className="s1-empty">未命中；请先在待确认账本中确认入典一些条目。</p>
          : <ul className="s1-memory-hits">{recallResult.hits.map((hit, index) => (
            <li key={`${hit.kind}:${hit.resourceId}:${index}`}>
              <header>
                <strong>{hit.title}</strong>
                <span>{recallKindLabel(hit.kind)} · 综合 {hit.score.toFixed(3)} · 关键词 {hit.lexicalScore.toFixed(3)} · 向量 {hit.vectorScore.toFixed(3)}</span>
              </header>
              <p>{hit.text}</p>
            </li>
          ))}</ul>}
      </div>}
    </div>
  </section>;
}

function kindLabel(kind: MemoryItem["kind"]): string {
  return { character_state: "人物状态", relationship: "关系", foreshadow: "伏笔变化" }[kind] ?? kind;
}

function actionLabel(action: string): string {
  if (!action) return "";
  return { plant: "埋下", advance: "推进", resolve: "回收" }[action] ?? action;
}

function itemHeadline(item: MemoryItem): string {
  const base = kindLabel(item.kind);
  if (item.kind === "relationship") return `${base} · ${item.subject} → ${item.counterpart}`;
  if (item.kind === "foreshadow") return `${base} · ${item.foreshadowType || "伏笔"} · ${item.subject}`;
  return `${base} · ${item.subject}`;
}

function recallKindLabel(kind: string): string {
  if (kind === "memory") return "记忆";
  if (kind === "summary") return "摘要";
  if (kind === "setting") return "设定";
  if (kind === "chapter") return "章节";
  if (kind === "material") return "素材";
  return kind;
}
