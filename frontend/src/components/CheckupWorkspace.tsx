import { useEffect, useRef, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata,
  CheckupItem,
  CheckupReport,
  CheckupStatus,
  CheckupVerdict,
  Project,
} from "../types";
import { HintTip } from "./HintTip";

interface CheckupWorkspaceProps {
  project: Project;
  api: WorkbenchApi;
  chapter: ChapterMetadata | null;
  readOnly?: boolean;
}

const STATUS_LABELS: Record<CheckupStatus, string> = { pass: "通过", warn: "警告", fail: "不通过" };
const VERDICT_LABELS: Record<CheckupVerdict, string> = { pass: "通过", warn: "有警告", fail: "不通过" };

/** B4: one-click deterministic chapter checkup (advisory warn/fail report; never blocks saving). */
export function CheckupWorkspace({ project, api, chapter, readOnly = false }: CheckupWorkspaceProps) {
  const [report, setReport] = useState<CheckupReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const requestToken = useRef(0);

  // Switching chapters (or projects) while a checkup is in flight must drop the stale report.
  useEffect(() => {
    requestToken.current += 1;
    setReport(null);
    setError("");
    setBusy(false);
  }, [project.projectId, chapter?.id]);

  const run = async () => {
    if (!chapter) {
      setError("请先在左侧打开一个章节，再运行体检。");
      return;
    }
    const token = requestToken.current + 1;
    requestToken.current = token;
    setBusy(true);
    setError("");
    try {
      const next = await api.runCheckup(project.projectId, chapter.id);
      if (requestToken.current !== token) return;
      setReport(next);
    } catch (err) {
      if (requestToken.current !== token) return;
      setError(err instanceof ApiError ? err.message : "章节体检失败，请稍后重试。");
    } finally {
      if (requestToken.current === token) setBusy(false);
    }
  };

  return <section className="s1-section checkup-workspace">
    <div className="s1-section-heading">
      <div>
        <h4>章节风格体检</h4>
        <p className="s1-hint"><HintTip>按方法论量化规则逐项给出通过 / 警告 / 不通过，只读取当前章节已保存正文，不调用模型、不改写，也不阻止保存与发布。只读项目同样可以体检。</HintTip></p>
      </div>
      <div className="s1-actions">
        <button type="button" className="primary-button" disabled={busy || !chapter}
          onClick={() => void run()}>
          {busy ? "体检中…" : "一键体检"}
        </button>
      </div>
    </div>
    {!chapter && <p className="s1-empty">请先在左侧打开一个章节，再运行体检。</p>}
    {chapter && (
      <p className="s1-hint">
        当前章节：{chapter.title}（{chapter.id}，{chapter.wordCount} 字）
        {readOnly ? " · 只读项目（体检不受影响）" : ""}
      </p>
    )}
    {error && <p className="s1-error" role="alert">{error}</p>}
    {!report && !busy && chapter && (
      <p className="s1-empty">点击「一键体检」生成当前章节的风格体检报告。</p>
    )}
    {report && <CheckupResult report={report} />}
  </section>;
}

function CheckupResult({ report }: { report: CheckupReport }) {
  return <div className="checkup-report s1-report" aria-label="章节体检报告">
    <div className="checkup-summary">
      <span className={`checkup-verdict is-${report.verdict}`} role="status">
        体检结论：{VERDICT_LABELS[report.verdict]}
      </span>
      <span className="s1-report-meta">
        <span>{report.chapterTitle}</span>
        <span>{report.wordCount} 字</span>
        <span>通过 {report.counts.passCount} · 警告 {report.counts.warnCount} · 不通过 {report.counts.failCount}</span>
      </span>
    </div>
    {report.appliedTargets.length > 0 && (
      <div className="checkup-targets">
        <h5>体检依据</h5>
        <ul>{report.appliedTargets.map((line) => <li key={line}>{line}</li>)}</ul>
      </div>
    )}
    <ul className="checkup-list" aria-label="体检条目">
      {report.items.map((item) => <CheckupRow key={item.code} item={item} />)}
    </ul>
    {report.note && <p className="s1-hint">{report.note}</p>}
  </div>;
}

function CheckupRow({ item }: { item: CheckupItem }) {
  return <li className={`checkup-item is-${item.status}`} data-code={item.code}>
    <header>
      <strong>
        <span className="checkup-code">{item.code}</span>{item.name}
        {item.veto && <em className="checkup-veto">否决项</em>}
      </strong>
      <span className={`checkup-status is-${item.status}`}>{STATUS_LABELS[item.status]}</span>
    </header>
    <p className="checkup-values">
      <span>实测：{item.value}</span><span>目标：{item.target}</span>
    </p>
    {item.advice && <p className="checkup-advice">{item.advice}</p>}
  </li>;
}
