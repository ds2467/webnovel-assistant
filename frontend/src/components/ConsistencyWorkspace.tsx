import { useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata, ConsistencyReadiness, ConsistencyReport, Project,
} from "../types";

interface ConsistencyProps {
  project: Project;
  api: WorkbenchApi;
  chapter: ChapterMetadata | null;
}

/** Run ephemeral rule checks against the exact saved chapter versions. */
export function ConsistencyWorkspace({ project, api, chapter }: ConsistencyProps) {
  const [report, setReport] = useState<ConsistencyReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const run = async (chapterId?: string) => {
    setBusy(true);
    setError("");
    try {
      setReport(await api.checkConsistency(project.projectId, chapterId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "一致性检查失败。");
    } finally {
      setBusy(false);
    }
  };

  return <section className="s1-section">
    <div className="s1-section-heading"><div><h4>最小一致性检查</h4>
      <p className="s1-hint">四类输入齐全时才列可疑点；不写入审稿目录，也不构成语义审稿或合规结论。</p></div>
      <div className="s1-actions">
        <button type="button" className="secondary-button" disabled={busy || !chapter}
          onClick={() => void run(chapter?.id)}>检查本章</button>
        <button type="button" className="primary-button" disabled={busy}
          onClick={() => void run()}>检查全书</button>
      </div></div>
    {error && <p className="bible-error" role="alert">{error}</p>}
    {!report && !busy && <p className="s1-empty">选择检查范围，系统只读取当前磁盘已保存版本。</p>}
    {report && !report.readiness.ready && <ReadinessNotice readiness={report.readiness} />}
    {report && report.readiness.ready && <ConsistencyResult report={report} />}
  </section>;
}

/** Explain which inputs are missing instead of emitting noisy findings. */
function ReadinessNotice({ readiness }: { readiness: ConsistencyReadiness }) {
  const missingLabels = readiness.inputs
    .filter((item) => !item.ready)
    .map((item) => item.label);
  return <div className="s1-readiness" role="status">
    <div>
      <p className="s1-readiness-title">依据不足，暂不出具检查报告</p>
      <p className="s1-readiness-hint">
        缺少：{missingLabels.join("、")}。四类输入齐全后才会列出可疑点。
      </p>
    </div>
    <ul className="s1-readiness-list" aria-label="一致性输入">
      {readiness.inputs.map((item) => (
        <li key={item.key} className={item.ready ? "is-ready" : "is-missing"}>
          <strong>{item.label}</strong>
          <span>{item.ready ? `已录入 ${item.count} 条` : "尚未录入"}</span>
        </li>
      ))}
    </ul>
  </div>;
}

/** Present rule findings as suspicious points without suggesting automatic repair. */
function ConsistencyResult({ report }: { report: ConsistencyReport }) {
  const errors = report.issues.filter((issue) => issue.severity === "error").length;
  const warnings = report.issues.length - errors;
  return <div className="s1-report">
    <div className="s1-report-meta"><span>检查 {report.checkedChapterCount} 章</span>
      <span>可疑点 {report.issues.length} 处（需核对 {errors} · 可留意 {warnings}）</span>
      <time>{new Date(report.generatedAt).toLocaleString("zh-CN")}</time></div>
    {report.issues.length === 0
      ? <p className="s1-success">本次规则检查未发现可疑点。</p>
      : <ul className="s1-issue-list">{report.issues.map((issue, index) => (
        <li key={`${issue.code}:${issue.chapterId}:${index}`}>
          <header><strong>{issue.severity === "error" ? "需核对" : "可留意"} · {issue.code}</strong>
            {issue.chapterId && <span>{issue.chapterId}</span>}</header>
          <p>{issue.message}</p>{issue.quote && <blockquote>{issue.quote}</blockquote>}
        </li>))}</ul>}
  </div>;
}
