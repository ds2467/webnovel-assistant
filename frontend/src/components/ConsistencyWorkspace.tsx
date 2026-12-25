import { useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata, ConsistencyAiCheckResult, ConsistencyReadiness, ConsistencyReport,
  ContextPreview, Project,
} from "../types";
import { PromptTemplatePicker } from "./PromptTemplatePicker";
import { HintTip } from "./HintTip";

interface ConsistencyProps {
  project: Project;
  api: WorkbenchApi;
  chapter: ChapterMetadata | null;
  readOnly?: boolean;
}

/** Run rule checks plus optional consent-gated AI consistency review. */
export function ConsistencyWorkspace({ project, api, chapter, readOnly = false }: ConsistencyProps) {
  const [report, setReport] = useState<ConsistencyReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [aiScope, setAiScope] = useState<{ chapterId: string | null } | null>(null);
  const [aiPreview, setAiPreview] = useState<ContextPreview | null>(null);
  const [aiResult, setAiResult] = useState<ConsistencyAiCheckResult | null>(null);
  const [aiConsent, setAiConsent] = useState(false);
  const [aiBusy, setAiBusy] = useState(false);
  const [aiError, setAiError] = useState("");
  const [focus, setFocus] = useState("");
  const [template, setTemplate] = useState({ templateTitle: "", templateContent: "" });

  const resetAi = () => {
    setAiScope(null);
    setAiPreview(null);
    setAiResult(null);
    setAiConsent(false);
    setAiError("");
  };

  const run = async (chapterId?: string) => {
    setBusy(true);
    setError("");
    resetAi();
    try {
      setReport(await api.checkConsistency(project.projectId, chapterId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "一致性检查失败。");
    } finally {
      setBusy(false);
    }
  };

  const prepareAi = async (chapterId?: string) => {
    setBusy(true);
    setAiError("");
    resetAi();
    try {
      const scope = { chapterId: chapterId ?? null };
      const nextReport = await api.checkConsistency(project.projectId, chapterId);
      setReport(nextReport);
      setAiScope(scope);
      if (!nextReport.readiness.ready) return;
      setAiPreview(await api.getConsistencyAiContextPreview(project.projectId, chapterId));
    } catch (err) {
      setAiError(err instanceof ApiError ? err.message : "AI 复核上下文准备失败。");
    } finally {
      setBusy(false);
    }
  };

  const generateAi = async () => {
    if (!aiScope) return;
    if (!aiConsent) {
      setAiError("请确认发送本次复核上下文后再开始 AI 复核。");
      return;
    }
    if (readOnly) {
      setAiError("项目处于只读保护，不能调用 AI 复核。");
      return;
    }
    setAiBusy(true);
    setAiError("");
    try {
      const next = await api.checkConsistencyAi(project.projectId, {
        chapterId: aiScope.chapterId,
        focus: focus.trim(),
        ...(template.templateContent.trim()
          ? { templateTitle: template.templateTitle.trim(), templateContent: template.templateContent.trim() }
          : {}),
        consentSendContext: true,
      });
      setAiResult(next);
      if (next.ruleReport) setReport(next.ruleReport);
    } catch (err) {
      setAiError(err instanceof ApiError ? err.message : "AI 一致性复核失败，请检查模型配置后重试。");
    } finally {
      setAiBusy(false);
    }
  };

  return <section className="s1-section">
    <div className="s1-section-heading"><div><h4>一致性检查（规则 + AI 复核）</h4>
      <p className="s1-hint"><HintTip>四类输入齐全时才列可疑点；规则检查不写入审稿目录，AI 复核只读并需逐次确认发送上下文。</HintTip></p></div>
      <div className="s1-actions">
        <button type="button" className="secondary-button" disabled={busy || aiBusy || !chapter}
          onClick={() => void run(chapter?.id)}>检查本章</button>
        <button type="button" className="primary-button" disabled={busy || aiBusy}
          onClick={() => void run()}>检查全书</button>
      </div></div>
    {error && <p className="bible-error" role="alert">{error}</p>}
    {!report && !busy && <p className="s1-empty">选择检查范围，系统只读取当前磁盘已保存版本。</p>}
    {report && !report.readiness.ready && <ReadinessNotice readiness={report.readiness} />}
    {report && report.readiness.ready && <ConsistencyResult report={report} />}

    <div className="s1-ai-review" aria-label="AI 一致性复核">
      <div className="s1-section-heading"><div><h5>AI 一致性复核（可选）</h5>
        <p className="s1-hint"><HintTip>对照设定、章卡、伏笔与摘要复核语义可疑点；只报可疑、不改写正文，也不替代规则检查。</HintTip></p></div>
        <div className="s1-actions">
          <button type="button" className="secondary-button"
            disabled={busy || aiBusy || !chapter || readOnly}
            onClick={() => void prepareAi(chapter?.id)}>准备 AI 复核本章</button>
          <button type="button" className="secondary-button"
            disabled={busy || aiBusy || readOnly}
            onClick={() => void prepareAi()}>准备 AI 复核全书</button>
        </div></div>
      {readOnly && <p className="s1-hint">项目处于只读保护，可查看规则检查，但不能调用 AI 复核。</p>}
      {aiError && <p className="s1-error" role="alert">{aiError}</p>}
      {aiScope && report && !report.readiness.ready && (
        <p className="s1-hint">依据不足，暂不能准备 AI 一致性复核。请先补齐上方缺失的输入。</p>
      )}
      {aiPreview && aiScope && (
        <div className="s1-ai-preview">
          <div className="s1-context-list" aria-label="AI 复核上下文预览">
            {aiPreview.blocks.map((block) => (
              <details key={block.key} className="s1-context-block">
                <summary>{block.label}（{block.chars} 字）</summary>
                <p>{block.text}</p>
              </details>
            ))}
          </div>
          <p className="s1-hint">
            复核范围：{aiScope.chapterId ? `本章 ${aiScope.chapterId}` : "全书（按卷/序号取前若干章节选）"}；
            合计约 {aiPreview.totalChars} 字 / {aiPreview.estimatedPromptTokens} token；包含正文：{aiPreview.containsManuscript ? "是" : "否"}。
          </p>
          <PromptTemplatePicker api={api} value={template} onChange={setTemplate}
            disabled={readOnly || aiBusy}
            hint="提示词模板库：选择一致性复核模板作为核心指令，也可不选直接填写复核侧重。" />
          <label>复核侧重（可选）
            <input value={focus} onChange={(event) => setFocus(event.target.value)}
              placeholder="例如：人物设定冲突、时间线、伏笔回收" aria-label="复核侧重" maxLength={300} />
          </label>
          <label className="s1-consent">
            <input type="checkbox" checked={aiConsent}
              onChange={(event) => setAiConsent(event.target.checked)}
              aria-label="确认发送复核上下文" />
            我确认发送上述上下文（含正文节选）用于 AI 一致性复核
          </label>
          <div className="s1-actions">
            <button type="button" className="primary-button"
              disabled={aiBusy || readOnly || !aiConsent}
              onClick={() => void generateAi()}>{aiBusy ? "复核中…" : "开始 AI 复核"}</button>
          </div>
        </div>
      )}
      {aiResult && <ConsistencyAiResultView result={aiResult} />}
    </div>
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

/** Present AI findings as advisory suspicious points only. */
function ConsistencyAiResultView({ result }: { result: ConsistencyAiCheckResult }) {
  return <div className="s1-result" aria-label="AI 一致性复核结果">
    <h4>AI 一致性复核结果（只报可疑点，未改动正文）</h4>
    <p className="s1-hint">
      模型 {result.model} · {result.totalTokens} token · 约 ¥{result.estimatedCostCny.toFixed(4)}
      · {result.latencyMs}ms · 复核 {result.checkedChapterCount} 章 · 可疑点 {result.findings.length} 条
    </p>
    <p className="s1-cited" aria-label="引用条目">
      {result.citedEntries.length > 0
        ? `引用条目：${result.citedEntries.join("、")}`
        : "未直接引用特定条目；可展开上方上下文核对涉及的设定与伏笔。"}
    </p>
    {result.findings.length === 0
      ? <p className="s1-hint">AI 复核未发现语义可疑点。</p>
      : <ul className="s1-findings" aria-label="AI 一致性可疑点">
        {result.findings.map((finding, index) => (
          <li key={`${finding.category}-${finding.chapterId ?? "book"}-${index}`} className="s1-finding">
            <header>
              <strong>{finding.category}</strong>
              {finding.chapterId && <span>{finding.chapterId}</span>}
              {finding.source && <span>引用：{finding.source}</span>}
            </header>
            {finding.excerpt && <blockquote>{finding.excerpt}</blockquote>}
            <p>{finding.reason}</p>
            {finding.suggestion && <p className="s1-hint">核对方向：{finding.suggestion}</p>}
          </li>
        ))}
      </ul>}
    {result.note && <p className="s1-hint">{result.note}</p>}
    <p className="s1-hint"><HintTip>以上只为可疑点，不构成结论；正文未被修改，请以原文为准核对。</HintTip></p>
  </div>;
}