import { useState } from "react";
import type { WorkbenchApi } from "../api/client";
import { DIALOG_TOOLS, toolLabel, type ToolKey } from "../scope";
import type { ChapterMetadata, Project, Snapshot } from "../types";
import { ComparisonWorkspace } from "./ComparisonWorkspace";
import { DraftWorkspace } from "./DraftWorkspace";
import { ConsistencyWorkspace } from "./ConsistencyWorkspace";
import { ForeshadowWorkspace } from "./ForeshadowWorkspace";
import { ModalWindow } from "./ModalWindow";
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
}

/** 承载「数据与回看」里低频、允许占整屏的工具；素材检索在右栏，不在此处。 */
export function S1ToolsPanel(props: S1ToolsPanelProps) {
  const tabs = props.tabs ?? DIALOG_TOOLS;
  const [picked, setPicked] = useState<ToolKey | null>(null);
  if (!props.open || tabs.length === 0) return null;

  const active = picked && tabs.includes(picked) ? picked : tabs[0];

  return <ModalWindow label="数据与回看" title="数据与回看" panelClassName="s1-panel" onClose={props.onClose}>
      <p className="modal-subtitle">管理创作资料，回看已保存内容；写操作仍受项目只读门禁约束。</p>
      {tabs.length > 1 && <div className="s1-tabs" role="tablist" aria-label="数据与回看工具">
        {tabs.map((value) => <button key={value} type="button" role="tab" aria-selected={active === value}
          className={active === value ? "is-active" : ""} onClick={() => setPicked(value)}>{toolLabel(value)}</button>)}
      </div>}
      <div className="s1-workspace" role="tabpanel" aria-label={toolLabel(active)}>
        {active === "draft" && <DraftWorkspace projectId={props.project.projectId} chapter={props.chapter} api={props.api} readOnly={props.readOnly} />}
        {active === "style" && <StyleProfileWorkspace project={props.project} api={props.api} readOnly={props.readOnly} />}
        {active === "summaries" && <SummaryWorkspace project={props.project} api={props.api} chapter={props.chapter} readOnly={props.readOnly} />}
        {active === "foreshadows" && <ForeshadowWorkspace project={props.project} api={props.api} chapter={props.chapter} readOnly={props.readOnly} />}
        {active === "consistency" && <ConsistencyWorkspace project={props.project} api={props.api} chapter={props.chapter} />}
        {active === "comparison" && <ComparisonWorkspace project={props.project} api={props.api} chapter={props.chapter} snapshots={props.snapshots} />}
      </div>
  </ModalWindow>;
}
