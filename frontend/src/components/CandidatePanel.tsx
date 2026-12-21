import { useState } from "react";
import { appendCandidateBody, diffLines, diffSummary, type LineDiffRow } from "../lib/diff";
import type { CandidateMode, CandidateView, TextCandidate } from "../types";
import { Icon } from "./Icon";

const STATUS_LABEL: Record<TextCandidate["status"], string> = {
  pending: "待定",
  adopted: "已采纳",
  dismissed: "已忽略",
  rolled_back: "已回滚",
};

const SOURCE_LABEL: Record<TextCandidate["source"], string> = {
  manual: "手动",
  ai: "AI",
};

const MODE_LABEL: Record<CandidateMode, string> = {
  replace: "替换全文",
  append: "追加到末尾",
};

const PREVIEW_LIMIT = 140;
const DIFF_ROW_LIMIT = 80;

interface CandidatePanelProps {
  candidates: CandidateView[];
  loading: boolean;
  error?: string;
  busy: boolean;
  readOnly: boolean;
  /** True while the editor cannot safely hand over a saved file hash. */
  adoptDisabled: boolean;
  rollbackDisabled: boolean;
  /** Saved body of the open chapter, used for pending-candidate diff previews. */
  chapterBody: string;
  /** Body captured right before an adoption, so the adopted diff can be shown. */
  baselineFor?: (candidateId: string) => string | null;
  /** Optional controlled open state (used when opening from the collapsed rail). */
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  onCreate: (title: string, text: string) => Promise<boolean>;
  onAdopt: (candidateId: string, mode: CandidateMode) => void;
  onDismiss: (candidateId: string) => void;
  onRollback: (candidateId: string) => void;
}

/**
 * Candidate inbox for the open chapter. Suggestions land here and never touch
 * the manuscript until an explicit adoption; an adopted candidate shows what
 * changed and can be rolled back in one step.
 */
export function CandidatePanel(props: CandidatePanelProps) {
  const [innerOpen, setInnerOpen] = useState(false);
  const open = props.open ?? innerOpen;
  const setOpen = (next: boolean) => {
    if (props.onOpenChange) props.onOpenChange(next);
    else setInnerOpen(next);
  };
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [diffId, setDiffId] = useState<string | null>(null);
  const [adoptId, setAdoptId] = useState<string | null>(null);
  const [adoptMode, setAdoptMode] = useState<CandidateMode>("replace");
  const [rollbackId, setRollbackId] = useState<string | null>(null);

  const pendingCount = props.candidates.filter((view) => view.candidate.status === "pending").length;
  const busy = props.busy || submitting;

  if (!open) {
    return <button type="button" className="future-action is-active" onClick={() => setOpen(true)}>
      <Icon name="edit" /><span>候选<small>{pendingCount > 0 ? `${pendingCount} 个待定` : `${props.candidates.length} 个`}</small></span><em>点击管理</em></button>;
  }

  const submit = async () => {
    const trimmed = text.trim();
    if (!trimmed || busy || props.readOnly) return;
    setSubmitting(true);
    try {
      if (await props.onCreate(title.trim(), trimmed)) {
        setTitle("");
        setText("");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return <section className="candidate-panel" aria-label="候选区">
    <div className="flex items-center justify-between">
      <p className="section-kicker !mb-0">候选区</p>
      <button type="button" className="text-muted hover:text-ink" onClick={() => setOpen(false)} aria-label="收起候选">收起</button>
    </div>
    <p className="candidate-hint">建议只进这里，采纳才写入正文；不采纳不会改动正文一个字节。</p>

    <div className="candidate-create">
      <input className="snapshot-input" aria-label="候选标题" placeholder="候选标题（可选）"
        value={title} maxLength={200} disabled={props.readOnly}
        onChange={(event) => setTitle(event.target.value)} />
      <textarea aria-label="候选正文" placeholder="粘贴或写下候选正文…"
        value={text} disabled={props.readOnly}
        onChange={(event) => setText(event.target.value)} />
      <div className="candidate-actions">
        <button type="button" className="primary-button" disabled={busy || props.readOnly || !text.trim()}
          onClick={() => void submit()}>{busy ? "处理中" : "存入候选"}</button>
      </div>
    </div>

    {props.error && <p className="candidate-error" role="alert">{props.error}</p>}

    <ul className="candidate-list">
      {props.candidates.length === 0 && !props.loading && (
        <li className="candidate-empty">还没有候选。建议先存在这里，确认后再采纳。</li>
      )}
      {props.candidates.map(({ candidate, stale }) => {
        const id = candidate.candidateId;
        const expanded = expandedId === id;
        const truncated = candidate.truncated === true;
        const mode = adoptId === id ? adoptMode : "replace";
        const baseline = candidate.status === "adopted" ? props.baselineFor?.(id) ?? null : null;
        const showDiff = diffId === id;
        return <li key={id} className="candidate-item" data-status={candidate.status}>
          <div className="candidate-head">
            <strong>{candidate.title || "未命名候选"}</strong>
            <span className={`candidate-badge is-${candidate.status}`}>{STATUS_LABEL[candidate.status]}</span>
            <span className="candidate-badge is-source">{SOURCE_LABEL[candidate.source]}</span>
          </div>
          <p className="candidate-meta">{formatTime(candidate.createdAt)}
            {candidate.status === "pending" && stale && <em className="candidate-stale">已过期</em>}
            {candidate.status === "pending" && truncated && <em className="candidate-stale">AI 输出被截断</em>}
          </p>
          {candidate.status === "pending" && stale && (
            <p className="candidate-hint is-warn">正文已变化，此候选基于旧版，不能再采纳；可以忽略它。</p>
          )}
          {candidate.status === "pending" && truncated && (
            <p className="candidate-hint is-warn">生成时达到模型输出上限，文本可能不完整；为防止截断章节，只能追加到末尾。</p>
          )}
          <p className={`candidate-text ${expanded ? "is-expanded" : ""}`}>{candidate.text}</p>
          {candidate.text.length > PREVIEW_LIMIT && (
            <button type="button" className="link-button" onClick={() => setExpandedId(expanded ? null : id)}>
              {expanded ? "收起" : "展开全文"}</button>
          )}

          {candidate.status === "adopted" && candidate.adoption && (
            <p className="candidate-note">
              已采纳（{MODE_LABEL[candidate.adoption.mode]}），采纳前版本存为快照 {candidate.adoption.snapshotId.slice(0, 16)}…，
              可一键回滚；之后若正文又有改动，请到版本快照中回滚。
            </p>
          )}
          {candidate.status === "rolled_back" && (
            <p className="candidate-note">已回滚到采纳前的快照{candidate.rolledBackAt ? `（${formatTime(candidate.rolledBackAt)}）` : ""}。</p>
          )}

          <div className="candidate-actions">
            {candidate.status === "pending" && (
              <>
                <button type="button" className="link-button" onClick={() => setDiffId(showDiff ? null : id)}>
                  {showDiff ? "收起差异" : "看差异"}</button>
                <button type="button" className="secondary-button"
                  disabled={busy || props.readOnly || props.adoptDisabled || stale}
                  title={stale ? "候选已过期，不能再采纳"
                    : props.adoptDisabled ? "请先保存当前正文再采纳"
                    : truncated ? "输出被截断，只能追加到末尾" : "把候选写入正文"}
                  onClick={() => { setAdoptId(adoptId === id ? null : id); setAdoptMode(truncated ? "append" : "replace"); setRollbackId(null); }}>
                  采纳</button>
                <button type="button" className="link-button" disabled={busy || props.readOnly}
                  onClick={() => props.onDismiss(id)}>忽略</button>
              </>
            )}
            {candidate.status === "adopted" && (
              <>
                {baseline !== null && (
                  <button type="button" className="link-button" onClick={() => setDiffId(showDiff ? null : id)}>
                    {showDiff ? "收起差异" : "看差异"}</button>
                )}
                <button type="button" className="secondary-button"
                  disabled={busy || props.readOnly || props.rollbackDisabled}
                  title={props.rollbackDisabled ? "请先保存当前正文再回滚" : "回滚到采纳前的快照"}
                  onClick={() => setRollbackId(rollbackId === id ? null : id)}>回滚采纳</button>
              </>
            )}
          </div>

          {showDiff && (candidate.status === "pending" || baseline !== null) && (
            <CandidateDiff
              before={candidate.status === "pending" ? props.chapterBody : baseline!}
              after={candidate.status === "pending"
                ? (mode === "append" ? appendCandidateBody(props.chapterBody, candidate.text) : candidate.text)
                : props.chapterBody}
              label={candidate.status === "pending"
                ? `按「${MODE_LABEL[mode]}」写入后的差异`
                : "采纳前 → 当前正文的差异"} />
          )}

          {adoptId === id && candidate.status === "pending" && (
            <div className="candidate-confirm">
              <p>采纳后会写入正文，写入前自动创建快照；写入后可在这里一键回滚。</p>
              <div className="candidate-mode">
                <label><input type="radio" name={`candidate-mode-${id}`} checked={adoptMode === "replace"}
                  disabled={truncated}
                  onChange={() => setAdoptMode("replace")} />替换全文</label>
                <label><input type="radio" name={`candidate-mode-${id}`} checked={adoptMode === "append"}
                  onChange={() => setAdoptMode("append")} />追加到末尾</label>
              </div>
              {truncated && <p className="candidate-hint is-warn">该候选生成时达到模型输出上限，文本可能不完整；为防止截断章节，只能追加到末尾。</p>}
              {props.adoptDisabled && <p className="candidate-hint is-warn">请先保存当前正文，再采纳候选。</p>}
              <div className="candidate-actions">
                <button type="button" className="primary-button" disabled={busy || props.adoptDisabled}
                  onClick={() => { props.onAdopt(id, adoptMode); setAdoptId(null); }}>确认采纳</button>
                <button type="button" className="secondary-button" onClick={() => setAdoptId(null)}>取消</button>
              </div>
            </div>
          )}

          {rollbackId === id && candidate.status === "adopted" && (
            <div className="candidate-confirm">
              <p>将把正文恢复到采纳前的快照，并把这枚候选标记为已回滚。</p>
              {props.rollbackDisabled && <p className="candidate-hint is-warn">请先保存当前正文，再回滚。</p>}
              <div className="candidate-actions">
                <button type="button" className="primary-button" disabled={busy || props.rollbackDisabled}
                  onClick={() => { props.onRollback(id); setRollbackId(null); }}>确认回滚</button>
                <button type="button" className="secondary-button" onClick={() => setRollbackId(null)}>取消</button>
              </div>
            </div>
          )}
        </li>;
      })}
    </ul>
  </section>;
}

function CandidateDiff({ before, after, label }: { before: string; after: string; label: string }) {
  const rows = diffLines(before, after);
  const { added, removed } = diffSummary(rows);
  if (added === 0 && removed === 0) {
    return <div className="candidate-diff" aria-label="候选差异">
      <p className="candidate-hint">{label}：两边内容一致，没有差异。</p>
    </div>;
  }
  const visible = rows.slice(0, DIFF_ROW_LIMIT);
  return <div className="candidate-diff" aria-label="候选差异">
    <p className="candidate-diff-caption">{label}：新增 {added} 行，删除 {removed} 行</p>
    <div className="candidate-diff-rows">
      {visible.map((row, index) => <DiffRow key={index} row={row} />)}
    </div>
    {rows.length > visible.length && (
      <p className="candidate-hint">差异较长，仅显示前 {visible.length} 行；完整对比请到版本快照。</p>
    )}
  </div>;
}

function DiffRow({ row }: { row: LineDiffRow }) {
  const mark = row.op === "insert" ? "+" : row.op === "delete" ? "−" : " ";
  return <p className={`candidate-diff-row is-${row.op}`}><span>{mark}</span>{row.text || " "}</p>;
}

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.getMonth() + 1}/${date.getDate()} ${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
}
