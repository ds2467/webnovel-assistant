import { useEffect, useState } from "react";
import type { WorkbenchApi } from "../api/client";
import { DIALOG_TOOLS, toolLabel, type ToolKey } from "../scope";
import type { ChapterMetadata, Project, Snapshot } from "../types";
import { ComparisonWorkspace } from "./ComparisonWorkspace";
import { ConsistencyWorkspace } from "./ConsistencyWorkspace";
import { CheckupWorkspace } from "./CheckupWorkspace";
import { ForeshadowWorkspace } from "./ForeshadowWorkspace";
import { MemoryWorkspace } from "./MemoryWorkspace";
import { ModalWindow } from "./ModalWindow";
import { ReviewNotesWorkspace } from "./ReviewNotesWorkspace";
import { StyleProfileWorkspace } from "./StyleProfileWorkspace";
import { SummaryWorkspace } from "./SummaryWorkspace";

interface S1ToolsPanelProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  chapter: ChapterMetadata | null;
  snapshots: Snapshot[];
  readOnly: boolean;
  /** 可见子页签，默认取已放开且落在弹窗的工具；测试可注入以覆盖各工作面。 */
  tabs?: readonly ToolKey[];
  /** 外部入口（如快照面板「对比当前」）指定打开的子页签。 */
  initialTool?: ToolKey;
  /** 与「对比当前」配合预选左侧快照。 */
  initialLeftSnapshotId?: string;
}

/** 承载「数据与回看」里低频、允许占整屏的工具；素材检索在右栏，不在此处。 */
export function S1ToolsPanel(props: S1ToolsPanelProps) {
  const tabs = props.tabs ?? DIALOG_TOOLS;
  const [picked, setPicked] = useState<ToolKey | null>(props.initialTool ?? null);
  useEffect(() => {
    if (props.open && props.initialTool && tabs.includes(props.initialTool)) {
      setPicked(props.initialTool);
    }
  }, [props.open, props.initialTool, tabs]);
  if (!props.open || tabs.length === 0) return null;

  const active = picked && tabs.includes(picked) ? picked : tabs[0];

  return <ModalWindow label="数据与回看" title="数据与回看" panelClassName="s1-panel" onClose={props.onClose}>
      <p className="modal-subtitle">管理创作资料，回看已保存内容；写操作仍受项目只读门禁约束。</p>
      {tabs.length > 1 && <div className="s1-tabs" role="tablist" aria-label="数据与回看工具">
        {tabs.map((value) => <button key={value} type="button" role="tab" aria-selected={active === value}
          className={active === value ? "is-active" : ""} onClick={() => setPicked(value)}>{toolLabel(value)}</button>)}
      </div>}
      <div className="s1-workspace" role="tabpanel" aria-label={toolLabel(active)}>
        {active === "style" && <StyleProfileWorkspace project={props.project} api={props.api} readOnly={props.readOnly} />}
        {active === "summaries" && <SummaryWorkspace project={props.project} api={props.api} chapter={props.chapter} readOnly={props.readOnly} />}
        {active === "foreshadows" && <ForeshadowWorkspace project={props.project} api={props.api} chapter={props.chapter} readOnly={props.readOnly} />}
        {active === "memory" && <MemoryWorkspace project={props.project} api={props.api} chapter={props.chapter} readOnly={props.readOnly} />}
        {active === "consistency" && <ConsistencyWorkspace project={props.project} api={props.api}
          chapter={props.chapter} readOnly={props.readOnly} />}
        {active === "comparison" && <ComparisonWorkspace project={props.project} api={props.api}
          chapter={props.chapter} snapshots={props.snapshots}
          initialLeftSnapshotId={props.initialLeftSnapshotId} />}
        {active === "reviewnotes" && <ReviewNotesWorkspace project={props.project} api={props.api}
          chapter={props.chapter} readOnly={props.readOnly} />}
        {active === "checkup" && <CheckupWorkspace project={props.project} api={props.api}
          chapter={props.chapter} readOnly={props.readOnly} />}
      </div>
  </ModalWindow>;
}
