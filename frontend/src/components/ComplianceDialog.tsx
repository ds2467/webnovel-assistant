import { useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ChapterMetadata, ComplianceCheckResult, ComplianceIssue, FormatResult } from "../types";
import { ModalWindow } from "./ModalWindow";

interface ComplianceDialogProps {
  projectId: string;
  chapter: ChapterMetadata;
  api: WorkbenchApi;
  /** Current editor buffer (may include unsaved edits); checked locally. */
  body: string;
  readOnly: boolean;
  onClose: () => void;
  /** Apply formatted text to the editor buffer; resolves true when saved. */
  onApplyFormat: (formatted: string) => Promise<boolean>;
  /** Toolbar shortcuts may open directly on formatting instead of compliance. */
  initialTab?: "check" | "format";
}

const CATEGORY_LABELS: Record<ComplianceIssue["category"], string> = {
  risk: "风险词",
  typo: "错别字",
  repetition: "重复字",
  punctuation: "标点",
  paragraph: "段落",
};

const SEVERITY_LABELS: Record<ComplianceIssue["severity"], string> = {
  high: "高",
  medium: "中",
  low: "低",
};

interface FormatOptions {
  indent: boolean;
  normalizePunctuation: boolean;
  trimTrailing: boolean;
  collapseBlankLines: boolean;
}

/**
 * P0-2: local compliance check + one-click formatting dialog.
 * Both actions are deterministic local computations — no model call, no upload,
 * no cost. Formatting returns a preview; only「应用排版」writes to the editor
 * (Workbench snapshots first, then saves through the normal editor chain).
 */
export function ComplianceDialog({
  projectId, chapter, api, body, readOnly, onClose, onApplyFormat, initialTab = "check",
}: ComplianceDialogProps) {
  const [tab, setTab] = useState<"check" | "format">(initialTab);
  const [report, setReport] = useState<ComplianceCheckResult | null>(null);
  const [checking, setChecking] = useState(false);
  const [checkError, setCheckError] = useState("");
  const [options, setOptions] = useState<FormatOptions>({
    indent: true, normalizePunctuation: true, trimTrailing: true, collapseBlankLines: true,
  });
  const [preview, setPreview] = useState<FormatResult | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [formatError, setFormatError] = useState("");
  const [applying, setApplying] = useState(false);
  const [applied, setApplied] = useState(false);

  const runCheck = async () => {
    setChecking(true); setCheckError("");
    try {
      setReport(await api.checkCompliance(projectId, body));
    } catch (err) {
      setCheckError(messageOf(err, "合规检查失败，请确认本地服务仍在运行。"));
    } finally {
      setChecking(false);
    }
  };

  useEffect(() => {
    void runCheck();
    // Run once when the dialog opens against the captured buffer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (tab !== "format") return;
    let cancelled = false;
    const run = async () => {
      if (!body.trim()) { setPreview(null); return; }
      setPreviewing(true); setFormatError("");
      try {
        const next = await api.previewFormat(projectId, { text: body, ...options });
        if (!cancelled) setPreview(next);
      } catch (err) {
        if (!cancelled) setFormatError(messageOf(err, "排版预览失败，请确认本地服务仍在运行。"));
      } finally {
        if (!cancelled) setPreviewing(false);
      }
    };
    void run();
    return () => { cancelled = true; };
  }, [api, projectId, tab, body, options]);

  const toggle = (key: keyof FormatOptions) =>
    setOptions((current) => ({ ...current, [key]: !current[key] }));

  const applyFormat = async () => {
    if (!preview || applying || readOnly || preview.changedParagraphs === 0) return;
    setApplying(true); setFormatError("");
    try {
      const ok = await onApplyFormat(preview.text);
      if (ok) setApplied(true);
      else setFormatError("排版未能应用：当前编辑器状态不允许替换，或正文发生了变化。");
    } finally {
      setApplying(false);
    }
  };

  const empty = !body.trim();
  const changed = !!preview && preview.text !== body;

  return (
    <ModalWindow label="合规与排版" title={`合规与排版 · ${chapter.title}`} panelClassName="s1-panel compliance-panel" onClose={onClose}>
      <div className="s1-section compliance-dialog">
        <div className="outline-tabs" role="tablist" aria-label="合规与排版切换">
          <button type="button" role="tab" aria-selected={tab === "check"}
            className={tab === "check" ? "is-active" : ""} onClick={() => setTab("check")}>合规检查</button>
          <button type="button" role="tab" aria-selected={tab === "format"}
            className={tab === "format" ? "is-active" : ""} onClick={() => setTab("format")}>一键排版</button>
        </div>

        {tab === "check" && (
          <>
            <p className="s1-hint">只检查当前编辑器里的本章正文，在本机完成，不上传、不调用模型、不产生费用。</p>
            <div className="s1-actions">
              <button type="button" className="secondary-button" disabled={checking || empty}
                onClick={() => void runCheck()}>{checking ? "检查中…" : "重新检查"}</button>
              {report && <span className="s1-hint">
                共 {report.issueCount} 项：高风险 {report.highCount} · 需留意 {report.mediumCount} · 提示 {report.lowCount}
              </span>}
            </div>
            {empty && <p className="s1-hint">本章还没有正文，无法检查。</p>}
            {checkError && <p className="s1-error" role="alert">{checkError}</p>}
            {report && report.issues.length === 0 && !checking && (
              <p className="library-status">未发现明显问题（已检查风险词、错别字、重复字、标点与段落规范）。</p>
            )}
            {report && report.issues.length > 0 && (
              <ul className="compliance-issues" aria-label="合规检查结果">
                {report.issues.map((issue, index) => (
                  <li key={`${issue.category}-${issue.start}-${index}`} className={`compliance-issue is-${issue.severity}`}>
                    <div className="compliance-issue-head">
                      <span className={`compliance-badge is-${issue.severity}`}>{SEVERITY_LABELS[issue.severity]}</span>
                      <span className="compliance-category">{CATEGORY_LABELS[issue.category]}</span>
                      <span>{issue.message}</span>
                    </div>
                    {issue.excerpt && <p className="compliance-excerpt">…{issue.excerpt}…</p>}
                    {issue.suggestion && <p className="s1-hint">建议：{issue.suggestion}</p>}
                  </li>
                ))}
              </ul>
            )}
          </>
        )}

        {tab === "format" && (
          <>
            <p className="s1-hint">按网文常用格式整理当前正文（本地计算）：段首缩进两格、中文标点全角化、清理空白行。先预览，点「应用排版」才会写入正文。</p>
            <fieldset className="compliance-options">
              <legend className="field-label">排版选项</legend>
              <label><input type="checkbox" checked={options.indent} onChange={() => toggle("indent")} />段首缩进两格（全角空格）</label>
              <label><input type="checkbox" checked={options.normalizePunctuation} onChange={() => toggle("normalizePunctuation")} />中文标点全角化（含省略号与成对引号）</label>
              <label><input type="checkbox" checked={options.trimTrailing} onChange={() => toggle("trimTrailing")} />清除每段首尾空白</label>
              <label><input type="checkbox" checked={options.collapseBlankLines} onChange={() => toggle("collapseBlankLines")} />去除空行，按段连续排版</label>
            </fieldset>
            {empty && <p className="s1-hint">本章还没有正文，无法排版。</p>}
            {formatError && <p className="s1-error" role="alert">{formatError}</p>}
            {preview && (
              <>
                <p className="s1-hint">
                  共 {preview.totalParagraphs} 段，{preview.changedParagraphs === 0 ? "无需调整" : `将调整 ${preview.changedParagraphs} 段`}。
                </p>
                <pre className="s1-draft-text compliance-preview" aria-label="排版预览">{preview.text}</pre>
              </>
            )}
            {previewing && <p className="s1-hint">正在生成预览…</p>}
            <div className="s1-actions">
              <button type="button" className="primary-button"
                disabled={applying || readOnly || !changed || empty || previewing}
                onClick={() => void applyFormat()}>
                {applying ? "应用中…" : "应用排版"}
              </button>
              <button type="button" className="secondary-button" onClick={onClose}>关闭</button>
            </div>
            {applied && <p className="library-status" role="status">排版已应用到正文并保存，可在快照面板回滚。</p>}
            {!applied && changed && (
              <p className="s1-hint">应用时会先创建「一键排版前」快照，可随时回滚；不改动正文以外任何文件。</p>
            )}
            {!applied && !changed && preview && !previewing && !empty && (
              <p className="s1-hint">当前正文已经是排版后的样子。</p>
            )}
          </>
        )}
      </div>
    </ModalWindow>
  );
}

function messageOf(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message || fallback;
  return error instanceof Error ? error.message || fallback : fallback;
}