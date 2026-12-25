import { useCallback, useEffect, useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  BannedTerm,
  FilterPreviewResult,
  Project,
  StyleImitationDraft,
  StyleImitationProfile,
  StylePreset,
  StyleProfileView,
  StyleSample,
} from "../types";
import { messageOf } from "../lib/errors";
import { HintTip } from "./HintTip";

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
  const [imLabel, setImLabel] = useState("");
  const [imText, setImText] = useState("");
  const [imConsent, setImConsent] = useState(false);
  const [imDraft, setImDraft] = useState<StyleImitationDraft | null>(null);
  const [imMeta, setImMeta] = useState("");
  const [imExtracting, setImExtracting] = useState(false);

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

  const extractImitation = async () => {
    if (readOnly || imExtracting || busy) return;
    if (!imLabel.trim() || !imText.trim()) { setError("请填写参考文风名称与参考文本。"); return; }
    if (!imConsent) { setError("请确认发送参考文本用于文风分析。"); return; }
    setImExtracting(true); setError("");
    try {
      const result = await api.extractStyleImitation(project.projectId, {
        label: imLabel.trim(), text: imText.trim(), consentSendContext: true,
      });
      setImDraft(result.draft);
      setImMeta(`${result.model} · ${result.totalTokens} token · 约 ¥${result.estimatedCostCny.toFixed(4)}`);
    } catch (err) {
      setError(messageOf(err, "参考文风提取失败，请检查模型配置后重试。"));
    } finally {
      setImExtracting(false);
    }
  };

  const saveImitation = () => {
    if (!imDraft) return;
    void runWrite(
      () => api.saveStyleImitation(project.projectId, imDraft),
      () => { setImDraft(null); setImMeta(""); setImLabel(""); setImText(""); setImConsent(false); },
    );
  };

  const removeImitation = (id: string) => {
    void runWrite(() => api.deleteStyleImitation(project.projectId, id), () => setConfirming(""));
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
  const imitations = view ? Object.values(view.document.imitations ?? {}).sort((a, b) => b.createdAt.localeCompare(a.createdAt)) : [];

  return <section className="s1-section"><h4>风格档案</h4>
    <p className="s1-hint"><HintTip>本地确定性统计，不调用模型、不改动正文。样本与禁用词供后续草稿生成引用。</HintTip></p>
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
      <ImitationPanel items={imitations} presets={view.presets ?? []} readOnly={readOnly}
        busy={busy || imExtracting} extracting={imExtracting} confirming={confirming}
        label={imLabel} text={imText} consent={imConsent} draft={imDraft} meta={imMeta}
        onLabel={setImLabel} onText={setImText} onConsent={setImConsent}
        onExtract={() => void extractImitation()} onSave={saveImitation}
        onDiscard={() => { setImDraft(null); setImMeta(""); }}
        onConfirm={setConfirming} onRemove={removeImitation} />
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
    <p className="s1-hint"><HintTip>从已定稿正文里挑出最能代表你笔法的段落，粘贴进来。参数只从这些样本统计。</HintTip></p>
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

/** P2-7: extract reusable style features from reference text (never stores the source text). */
function ImitationPanel({
  items, presets, readOnly, busy, extracting, confirming, label, text, consent, draft, meta,
  onLabel, onText, onConsent, onExtract, onSave, onDiscard, onConfirm, onRemove,
}: {
  items: StyleImitationProfile[]; presets: StylePreset[]; readOnly: boolean;
  busy: boolean; extracting: boolean; confirming: string;
  label: string; text: string; consent: boolean; draft: StyleImitationDraft | null; meta: string;
  onLabel: (v: string) => void; onText: (v: string) => void; onConsent: (v: boolean) => void;
  onExtract: () => void; onSave: () => void; onDiscard: () => void;
  onConfirm: (v: string) => void; onRemove: (id: string) => void;
}) {
  const disabled = readOnly || busy;
  return <div className="s1-style-block s1-style-imitation">
    <h5>参考文风提取 <em>{items.length} 份</em></h5>
    <p className="s1-hint">
      <HintTip>粘贴一段想借鉴笔法的参考文本，交给模型提炼叙述、句式、用词、对白等风格特征。只保存提炼出的风格特征，不保存参考原文、不摘抄原句、不指向现实作家；保存后可在「选区改写 → 文风转换」中选用。</HintTip>
    </p>
    {presets.length > 0 && <p className="s1-hint">内置文风预设：{presets.map((item) => item.label).join("、")}（无需提取即可直接使用）。</p>}
    <div className="s1-style-inline">
      <input aria-label="参考文风名称" placeholder="名称，如「冷峻短句」" maxLength={60}
        value={label} disabled={disabled} onChange={(e) => onLabel(e.target.value)} />
    </div>
    <textarea aria-label="参考文本" placeholder="粘贴参考文本（建议 300–3000 字，仅用于本次分析）" maxLength={12000}
      value={text} disabled={disabled} onChange={(e) => onText(e.target.value)} />
    <label className="s1-consent">
      <input type="checkbox" checked={consent} disabled={disabled} aria-label="确认发送参考文本用于文风分析"
        onChange={(e) => onConsent(e.target.checked)} />
      我确认把上述参考文本发送给已配置的模型做文风提炼
    </label>
    <div className="s1-actions">
      <button type="button" className="secondary-button"
        disabled={disabled || !label.trim() || !text.trim() || !consent}
        onClick={onExtract}>{extracting ? "提炼中…" : "提取文风"}</button>
    </div>
    {draft && <div className="s1-result" aria-label="参考文风草稿">
      <h5>文风草稿（尚未保存）{meta && <em> · {meta}</em>}</h5>
      <p><strong>概括：</strong>{draft.summary}</p>
      <p><strong>叙述视角：</strong>{draft.narrative}</p>
      <p><strong>句式节奏：</strong>{draft.sentences}</p>
      <p><strong>用词偏好：</strong>{draft.diction}</p>
      <p><strong>对白风格：</strong>{draft.dialogue}</p>
      <p><strong>氛围与意象：</strong>{draft.atmosphere}</p>
      {draft.techniques.length > 0 && <p><strong>可借鉴手法：</strong>{draft.techniques.join("；")}</p>}
      {draft.avoid.length > 0 && <p><strong>避免：</strong>{draft.avoid.join("；")}</p>}
      <div className="s1-actions">
        <button type="button" className="primary-button" disabled={disabled} onClick={onSave}>保存到风格档案</button>
        <button type="button" className="secondary-button" disabled={busy} onClick={onDiscard}>放弃草稿</button>
      </div>
    </div>}
    {items.length === 0 ? <p className="s1-empty">尚未保存参考文风。</p>
      : <ul className="s1-style-list s1-style-imitation-list">{items.map((item) => {
        const key = `imitation:${item.imitationId}`;
        return <li key={item.imitationId}>
          <span><strong>{item.label}</strong>{item.summary && <em> · {item.summary}</em>}</span>
          {confirming === key
            ? <span className="s1-style-imitation-confirm">
                <button type="button" className="danger-button" disabled={busy} onClick={() => onRemove(item.imitationId)}>确认删除</button>
                <button type="button" className="link-button" onClick={() => onConfirm("")}>取消</button>
              </span>
            : <button type="button" className="link-button" disabled={disabled} onClick={() => onConfirm(key)}>删除</button>}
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
    <p className="s1-hint"><HintTip>粘贴草稿，逐处标出命中的禁用词。只检查，不改写、不落盘。</HintTip></p>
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

