import { useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata,
  InlineDiff,
  ParagraphDiff,
  Project,
  SentenceDiff,
  Snapshot,
  VersionComparison,
} from "../types";
import { HintTip } from "./HintTip";

interface ComparisonProps {
  project: Project;
  api: WorkbenchApi;
  chapter: ChapterMetadata | null;
  snapshots: Snapshot[];
  initialLeftSnapshotId?: string;
}

/** Compare two saved versions without reading or merging the editor buffer. */
export function ComparisonWorkspace({
  project, api, chapter, snapshots, initialLeftSnapshotId,
}: ComparisonProps) {
  const [leftId, setLeftId] = useState("");
  const [rightId, setRightId] = useState("current");
  const [result, setResult] = useState<VersionComparison | null>(null);
  const [showEqual, setShowEqual] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const preselected = snapshots.some((item) => item.snapshotId === initialLeftSnapshotId)
      ? initialLeftSnapshotId!
      : (snapshots[0]?.snapshotId ?? "");
    setLeftId(preselected);
    setRightId("current");
    setResult(null);
    setError("");
  }, [chapter?.id, snapshots, initialLeftSnapshotId]);

  const compare = async () => {
    if (!chapter || !leftId || leftId === rightId) return;
    setBusy(true);
    setError("");
    try {
      const right = rightId === "current" ? undefined : rightId;
      setResult(await api.compareVersions(project.projectId, chapter.id, leftId, right));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "版本对比失败。");
    } finally {
      setBusy(false);
    }
  };

  return <section className="s1-section"><h4>两版对比</h4>
    <p className="s1-hint"><HintTip>仅比较快照与磁盘已保存正文，不读取未保存内容，不自动合并。</HintTip></p>
    <div className="s1-compare-controls">
      <SnapshotSelect label="左侧快照" value={leftId} snapshots={snapshots}
        onChange={(value) => { setLeftId(value); setResult(null); }} />
      <label><span>右侧版本</span><select aria-label="右侧版本" value={rightId}
        onChange={(event) => { setRightId(event.target.value); setResult(null); }}><option value="current">当前已保存版本</option>
        {snapshots.map((item) => <option key={item.snapshotId} value={item.snapshotId}>
          {snapshotLabel(item)}</option>)}</select></label>
      <button type="button" className="primary-button" onClick={() => void compare()}
        disabled={busy || !chapter || !leftId || leftId === rightId}>开始对比</button>
    </div>
    {snapshots.length === 0 && <p className="s1-empty">请先在右侧状态栏创建版本快照。</p>}
    {leftId && leftId === rightId && <p className="s1-hint">请选择两个不同的版本。</p>}
    {error && <p className="bible-error" role="alert">{error}</p>}
    {result && <ComparisonResult result={result} showEqual={showEqual} onToggle={() => setShowEqual((value) => !value)} />}
  </section>;
}

interface SnapshotSelectProps {
  label: string;
  value: string;
  snapshots: Snapshot[];
  onChange: (value: string) => void;
}

/** Select a snapshot using its persisted identifier. */
function SnapshotSelect({ label, value, snapshots, onChange }: SnapshotSelectProps) {
  return <label><span>{label}</span><select aria-label={label} value={value}
    onChange={(event) => onChange(event.target.value)}><option value="">请选择快照</option>
    {snapshots.map((item) => <option key={item.snapshotId} value={item.snapshotId}>
      {snapshotLabel(item)}</option>)}</select></label>;
}

/** Render paragraph statistics and a bounded, optional equal-paragraph view. */
function ComparisonResult({ result, showEqual, onToggle }: {
  result: VersionComparison; showEqual: boolean; onToggle: () => void;
}) {
  const operations = result.operations.filter((item) => showEqual || item.op !== "equal");
  return <div className="s1-comparison">
    <div className="s1-report-meta"><span>{result.left.label}</span><span>对比</span><span>{result.right.label}</span></div>
    <p className="s1-diff-stats">新增 {result.stats.addedParagraphs} · 删除 {result.stats.deletedParagraphs} · 修改 {result.stats.changedParagraphs} · 未变 {result.stats.equalParagraphs}</p>
    <button type="button" className="link-button" onClick={onToggle}>{showEqual ? "隐藏未变化段落" : "显示未变化段落"}</button>
    <div className="s1-diff-list">{operations.map((item, index) => <DiffParagraph key={`${item.leftStart}:${item.rightStart}:${index}`} operation={item} />)}
      {operations.length === 0 && <p className="s1-success">两个版本没有段落差异。</p>}</div>
  </div>;
}

/** Show both sides of one paragraph operation. */
function DiffParagraph({ operation }: { operation: ParagraphDiff }) {
  return <article className={`s1-diff-row is-${operation.op}`}>
    <ParagraphText operation={operation} side="left" />
    <ParagraphText operation={operation} side="right" />
  </article>;
}

/** Prefer sentence-level details when the backend supplied them. */
function ParagraphText({ operation, side }: { operation: ParagraphDiff; side: "left" | "right" }) {
  if (operation.sentences.length === 0) {
    return <pre>{side === "left" ? operation.leftText : operation.rightText}</pre>;
  }
  return <pre>{operation.sentences.map((sentence, index) => <SentenceText key={index} sentence={sentence} side={side} />)}</pre>;
}

/** Render one sentence with Unicode-safe inline highlights from the API. */
function SentenceText({ sentence, side }: { sentence: SentenceDiff; side: "left" | "right" }) {
  if (sentence.inline.length === 0) {
    return <span className={`is-${sentence.op}`}>{side === "left" ? sentence.leftText : sentence.rightText}</span>;
  }
  return <>{sentence.inline.map((part: InlineDiff, index) => <span key={index} className={`is-${part.op}`}>
    {side === "left" ? part.leftText : part.rightText}</span>)}</>;
}

function snapshotLabel(snapshot: Snapshot): string {
  const time = new Date(snapshot.timestamp).toLocaleString("zh-CN");
  return `${snapshot.name || snapshot.reason || "未命名快照"} · ${time}`;
}
