import { useCallback, useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type {
  BannedTerm,
  FilterPreviewResult,
  Project,
  StyleProfileView,
  StyleSample,
} from "../types";

interface StyleProfileProps {
  project: Project;
  api: WorkbenchApi;
  readOnly: boolean;
}

/** Maintain the local style profile; nothing here calls a model or edits prose. */
export function StyleProfileWorkspace({ project, api, readOnly }: StyleProfileProps) {
  const [view, setView] = useState<StyleProfileView | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [sampleLabel, setSampleLabel] = useState("");
  const [sampleText, setSampleText] = useState("");
  const [term, setTerm] = useState("");
  const [termNote, setTermNote] = useState("");
  const [confirming, setConfirming] = useState("");
  const [filterText, setFilterText] = useState("");
  const [filterResult, setFilterResult] = useState<FilterPreviewResult | null>(null);

  const reload = useCallback(async () => {
    try {
      const next = await api.getStyleProfile(project.projectId);
      setView(next);
      setError("");
    } catch (err) {
      setError(messageOf(err, "风格档案读取失败。"));
    }
  }, [api, project.projectId]);
  useEffect(() => { void reload(); }, [reload]);

  const runWrite = async (action: () => Promise<unknown>, success?: () => void) => {
    if (readOnly) return;
    setBusy(true); setError("");
    try {
      const next = await action();
      if (next && typeof next === "object" && "document" in next) setView(next as StyleProfileView);
      success?.();
    } catch (err) {
      setError(messageOf(err, "保存失败，请检查本地书库后重试。"));
    } finally {
      setBusy(false);
    }
  };

  const addSample = () => {
    if (!sampleLabel.trim() || !sampleText.trim()) { setError("请填写样本名称与正文。"); return; }
    void runWrite(
      () => api.createStyleSample(project.projectId, { label: sampleLabel.trim(), text: sampleText.trim() }),
      () => { setSampleLabel(""); setSampleText(""); },
    );
  };

  const addTerm = () => {
    if (!term.trim()) { setError("请填写禁用词。"); return; }
    void runWrite(
      () => api.createBannedTerm(project.projectId, { term: term.trim(), note: termNote.trim() }),
      () => { setTerm(""); setTermNote(""); },
    );
  };

  const removeItem = (kind: "sample" | "banned", id: string) => {
    void runWrite(
      () => kind === "sample"
        ? api.deleteStyleSample(project.projectId, id)
        : api.deleteBannedTerm(project.projectId, id),
      () => setConfirming(""),
    );
  };

  const saveTargets = (patch: { avgSentenceChars?: number | null; dialogueRatio?: number | null }) => {
    void runWrite(() => api.updateStyleTargets(project.projectId, patch));
  };

  const preview = async () => {
    if (!filterText.trim()) { setError("请输入待过滤文本。"); return; }
    setBusy(true); setError("");
    try {
      setFilterResult(await api.filterStyleText(project.projectId, filterText));
    } catch (err) {
      setError(messageOf(err, "过滤预览失败。"));
    } finally {
      setBusy(false);
    }
  };

  const samples = view ? Object.values(view.document.samples).sort(byCreated) : [];
  const banned = view ? Object.values(view.document.banned).sort(byCreated) : [];

  return <section className="s1-section"><h4>风格档案</h4>
    <p className="s1-hint">本地确定性统计，不调用模型、不改动正文。样本与禁用词供后续草稿生成引用。</p>
    {error && <p className="bible-error" role="alert">{error}</p>}
    {!view && !error && <p className="s1-empty">正在读取风格档案…</p>}
    {view && <>
      <ReadinessNotice view={view} />
      <div className="s1-style-grid">
        <ParameterPanel view={view} readOnly={readOnly} busy={busy} onSave={saveTargets} />
        <TermPanel items={banned} readOnly={readOnly} busy={busy}
          term={term} note={termNote} confirming={confirming}
          onTerm={setTerm} onNote={setTermNote} onAdd={addTerm}
          onConfirm={setConfirming} onRemove={(id) => removeItem("banned", id)} />
      </div>
      <SamplePanel items={samples} readOnly={readOnly} busy={busy}
        label={sampleLabel} text={sampleText} confirming={confirming}
        onLabel={setSampleLabel} onText={setSampleText} onAdd={addSample}
        onConfirm={setConfirming} onRemove={(id) => removeItem("sample", id)} />
      <FilterPanel text={filterText} result={filterResult} busy={busy}
        onText={setFilterText} onPreview={() => void preview()} />
    </>}
  </section>;
}

/** Explain how much data backs the parameters without judging the writing. */
function ReadinessNotice({ view }: { view: StyleProfileView }) {
  const { readiness, parameters } = view;
  const title = readiness.level === "ready" ? "画像已就绪"
    : readiness.level === "provisional" ? "初步画像" : "依据不足，参数仅供参考";
  const missing = readiness.missing.length ? ` 还需积累：${readiness.missing.join("、")}。` : "";
  return <div className={`s1-readiness is-${readiness.level}`} role="status">
    <div>
      <p className="s1-readiness-title">{title}</p>
      <p className="s1-readiness-hint">{readiness.note}{missing}</p>
    </div>
    <ul className="s1-readiness-list" aria-label="风格数据规模">
      <li className={readiness.sampleCount >= readiness.minSamples ? "is-ready" : "is-missing"}>
        <strong>风格样本</strong><span>{readiness.sampleCount} / {readiness.minSamples} 段</span></li>
      <li className={readiness.corpusWords >= readiness.minCorpusWords ? "is-ready" : "is-missing"}>
        <strong>全书规模</strong><span>{formatCount(readiness.corpusWords)} / {formatCount(readiness.minCorpusWords)}</span></li>
      <li className="is-ready"><strong>来源指纹</strong><span>{parameters.sourceHash.slice(0, 8)}</span></li>
    </ul>
  </div>;
}

/** Show derived numbers and author-set goals for A11 to consume. */
function ParameterPanel({ view, readOnly, busy, onSave }: {
  view: StyleProfileView; readOnly: boolean; busy: boolean;
  onSave: (patch: { avgSentenceChars?: number | null; dialogueRatio?: number | null }) => void;
}) {
  const { parameters, document, readiness } = view;
  const [avg, setAvg] = useState("");
  const [ratio, setRatio] = useState("");
  useEffect(() => {
    setAvg(document.targets.avgSentenceChars == null ? "" : String(document.targets.avgSentenceChars));
    setRatio(document.targets.dialogueRatio == null ? "" : String(document.targets.dialogueRatio));
  }, [document.targets.avgSentenceChars, document.targets.dialogueRatio]);
  return <div className="s1-style-card"><h5>句式参数 <em>{readiness.level === "ready" ? "可用于生成" : "仅供参考"}</em></h5>
    <ul className="s1-style-metrics">
      <li><span>平均句长</span><strong>{parameters.avgSentenceChars}</strong><em>字</em></li>
      <li><span>句中位长</span><strong>{parameters.medianSentenceChars}</strong><em>字</em></li>
      <li><span>对话占比</span><strong>{pct(parameters.dialogueRatio)}</strong></li>
      <li><span>段落均长</span><strong>{parameters.avgParagraphChars}</strong><em>字</em></li>
      <li><span>感叹号</span><strong>{parameters.exclamationPer1k}</strong><em>/千字</em></li>
      <li><span>省略号</span><strong>{parameters.ellipsisPer1k}</strong><em>/千字</em></li>
    </ul>
    <div className="s1-style-targets">
      <label><span>目标平均句长</span><input aria-label="目标平均句长" type="number" min="1" placeholder="留空=随样本"
        value={avg} disabled={readOnly} onChange={(e) => setAvg(e.target.value)} /></label>
      <label><span>目标对话占比</span><input aria-label="目标对话占比" type="number" min="0" max="1" step="0.01" placeholder="留空=随样本"
        value={ratio} disabled={readOnly} onChange={(e) => setRatio(e.target.value)} /></label>
      <button type="button" className="secondary-button" disabled={readOnly || busy}
        onClick={() => onSave({
          avgSentenceChars: avg.trim() ? Number(avg) : null,
          dialogueRatio: ratio.trim() ? Number(ratio) : null,
        })}>保存目标</button>
    </div>
  </div>;
}

/** Add and remove banned terms with a two-step confirmation. */
function TermPanel({ items, readOnly, busy, term, note, confirming, onTerm, onNote, onAdd, onConfirm, onRemove }: {
  items: BannedTerm[]; readOnly: boolean; busy: boolean;
  term: string; note: string; confirming: string;
  onTerm: (v: string) => void; onNote: (v: string) => void; onAdd: () => void;
  onConfirm: (v: string) => void; onRemove: (id: string) => void;
}) {
  return <div className="s1-style-card"><h5>禁用词 <em>{items.length} 条</em></h5>
    <div className="s1-style-inline"><input aria-label="禁用词" placeholder="词或短语" value={term} disabled={readOnly} onChange={(e) => onTerm(e.target.value)} />
      <button type="button" className="secondary-button" disabled={readOnly || busy || !term.trim()} onClick={onAdd}>添加</button></div>
    <input aria-label="禁用词备注" placeholder="备注（可选）" value={note} disabled={readOnly} onChange={(e) => onNote(e.target.value)} />
    {items.length === 0 ? <p className="s1-empty">尚未录入禁用词。</p> : <ul className="s1-style-list">{items.map((item) => {
      const key = `banned:${item.termId}`;
      return <li key={item.termId}><span><strong>{item.term}</strong>{item.note && <em> · {item.note}</em>}</span>
        {confirming === key
          ? <button type="button" className="danger-button" onClick={() => onRemove(item.termId)}>确认删除</button>
          : <button type="button" className="link-button" disabled={readOnly} onClick={() => onConfirm(key)}>删除</button>}
        {confirming === key && <button type="button" className="link-button" onClick={() => onConfirm("")}>取消</button>}
      </li>;
    })}</ul>}
  </div>;
}

/** Curate representative excerpts; each stores its own content hash. */
function SamplePanel({ items, readOnly, busy, label, text, confirming, onLabel, onText, onAdd, onConfirm, onRemove }: {
  items: StyleSample[]; readOnly: boolean; busy: boolean;
  label: string; text: string; confirming: string;
  onLabel: (v: string) => void; onText: (v: string) => void; onAdd: () => void;
  onConfirm: (v: string) => void; onRemove: (id: string) => void;
}) {
  return <div className="s1-style-block"><h5>风格样本 <em>{items.length} 段</em></h5>
    <p className="s1-hint">从已定稿正文里挑出最能代表你笔法的段落，粘贴进来。参数只从这些样本统计。</p>
    <div className="s1-style-inline"><input aria-label="样本名称" placeholder="样本名称，如「雨夜对白」" value={label} disabled={readOnly} onChange={(e) => onLabel(e.target.value)} />
      <button type="button" className="secondary-button" disabled={readOnly || busy || !label.trim() || !text.trim()} onClick={onAdd}>加入样本</button></div>
    <textarea aria-label="样本正文" placeholder="粘贴代表性段落" value={text} disabled={readOnly} onChange={(e) => onText(e.target.value)} />
    {items.length === 0 ? <p className="s1-empty">尚未录入风格样本。</p> : <ul className="s1-style-samples">{items.map((item) => {
      const key = `sample:${item.sampleId}`;
      return <li key={item.sampleId}><header><strong>{item.label}</strong><span>{formatCount(item.wordCount)} 字</span></header>
        <pre>{item.text.length > 160 ? `${item.text.slice(0, 160)}…` : item.text}</pre>
        <div className="s1-actions">{confirming === key
          ? <><button type="button" className="danger-button" onClick={() => onRemove(item.sampleId)}>确认删除</button>
              <button type="button" className="link-button" onClick={() => onConfirm("")}>取消</button></>
          : <button type="button" className="link-button" disabled={readOnly} onClick={() => onConfirm(key)}>删除</button>}
        </div>
      </li>;
    })}</ul>}
  </div>;
}

/** Preview banned-word hits in any text, read-only, before a draft is submitted. */
function FilterPanel({ text, result, busy, onText, onPreview }: {
  text: string; result: FilterPreviewResult | null; busy: boolean;
  onText: (v: string) => void; onPreview: () => void;
}) {
  return <div className="s1-style-block"><h5>提交前过滤</h5>
    <p className="s1-hint">粘贴草稿，逐处标出命中的禁用词。只检查，不改写、不落盘。</p>
    <textarea aria-label="待过滤文本" placeholder="粘贴要检查的文本" value={text} onChange={(e) => onText(e.target.value)} />
    <button type="button" className="primary-button" disabled={busy || !text.trim()} onClick={onPreview}>开始过滤</button>
    {result && <div className="s1-filter-result" role="status">
      <p className="s1-report-meta"><span>检查 {result.textLength} 字</span><span>命中 {result.hitCount} 处</span></p>
      {result.hitCount === 0 ? <p className="s1-success">未命中禁用词。</p>
        : <ul className="s1-issue-list">{result.hits.map((hit, index) => <li key={`${hit.termId}:${hit.start}:${index}`}>
          <p><strong>{hit.term}</strong> · 位置 {hit.start}–{hit.end}</p><blockquote>{hit.excerpt}</blockquote></li>)}</ul>}
    </div>}
  </div>;
}

function byCreated<T extends { createdAt: string }>(a: T, b: T): number {
  return b.createdAt.localeCompare(a.createdAt);
}

function pct(value: number): string {
  return `${Math.round(value * 100)}%`;
}

function formatCount(value: number): string {
  return value >= 10000 ? `${(value / 10000).toFixed(1)} 万` : String(value);
}

function messageOf(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}
