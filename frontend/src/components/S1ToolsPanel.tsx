import { useState } from "react";
import type { WorkbenchApi } from "../api/client";
import { ENABLED_TOOLS, toolLabel, type ToolKey } from "../scope";
import type { ChapterMetadata, Project, Snapshot } from "../types";
import { ComparisonWorkspace } from "./ComparisonWorkspace";
import { ConsistencyWorkspace } from "./ConsistencyWorkspace";
import { ForeshadowWorkspace } from "./ForeshadowWorkspace";
import { Icon } from "./Icon";
import { MaterialWorkspace } from "./MaterialWorkspace";
import { SummaryWorkspace } from "./SummaryWorkspace";

interface S1ToolsPanelProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  chapter: ChapterMetadata | null;
  snapshots: Snapshot[];
  readOnly: boolean;
  /** 可见子页签，默认取已放开的开关；测试可注入全量以覆盖各工作面。 */
  tabs?: readonly ToolKey[];
}

/** Host the completed S1 review tools behind one real workbench entry. */
export function S1ToolsPanel(props: S1ToolsPanelProps) {
  const tabs = props.tabs ?? ENABLED_TOOLS;
  const [picked, setPicked] = useState<ToolKey | null>(null);
  if (!props.open || tabs.length === 0) return null;

  const active = picked && tabs.includes(picked) ? picked : tabs[0];

  return <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="数据与回看">
    <div className="modal-panel s1-panel">
      <button type="button" className="modal-close" aria-label="关闭" onClick={props.onClose}><Icon name="close" /></button>
      <h3 className="modal-title">数据与回看</h3>
      <p className="modal-subtitle">管理创作资料，回看已保存内容；写操作仍受项目只读门禁约束。</p>
      {tabs.length > 1 && <div className="s1-tabs" role="tablist" aria-label="数据与回看工具">
        {tabs.map((value) => <button key={value} type="button" role="tab" aria-selected={active === value}
          className={active === value ? "is-active" : ""} onClick={() => setPicked(value)}>{toolLabel(value)}</button>)}
      </div>}
      <div className="s1-workspace" role="tabpanel" aria-label={toolLabel(active)}>
        {active === "materials" && <MaterialWorkspace project={props.project} api={props.api} readOnly={props.readOnly} />}
        {active === "summaries" && <SummaryWorkspace project={props.project} api={props.api} chapter={props.chapter} readOnly={props.readOnly} />}
        {active === "foreshadows" && <ForeshadowWorkspace project={props.project} api={props.api} chapter={props.chapter} readOnly={props.readOnly} />}
        {active === "consistency" && <ConsistencyWorkspace project={props.project} api={props.api} chapter={props.chapter} />}
        {active === "comparison" && <ComparisonWorkspace project={props.project} api={props.api} chapter={props.chapter} snapshots={props.snapshots} />}
      </div>
    </div>
  </div>;
}
