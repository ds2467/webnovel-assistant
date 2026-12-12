import { useState } from "react";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata, Project, Snapshot } from "../types";
import { ComparisonWorkspace } from "./ComparisonWorkspace";
import { ConsistencyWorkspace } from "./ConsistencyWorkspace";
import { ForeshadowWorkspace } from "./ForeshadowWorkspace";
import { Icon } from "./Icon";
import { MaterialWorkspace } from "./MaterialWorkspace";
import { SummaryWorkspace } from "./SummaryWorkspace";

const TABS = [
  ["materials", "素材"], ["summaries", "摘要"], ["foreshadows", "伏笔"],
  ["consistency", "检查"], ["comparison", "对比"],
] as const;

type ToolTab = typeof TABS[number][0];

interface S1ToolsPanelProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  chapter: ChapterMetadata | null;
  snapshots: Snapshot[];
  readOnly: boolean;
}

/** Host the completed S1 review tools behind one real workbench entry. */
export function S1ToolsPanel(props: S1ToolsPanelProps) {
  const [tab, setTab] = useState<ToolTab>("materials");
  if (!props.open) return null;

  return <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="数据与回看">
    <div className="modal-panel s1-panel">
      <button type="button" className="modal-close" aria-label="关闭" onClick={props.onClose}><Icon name="close" /></button>
      <h3 className="modal-title">数据与回看</h3>
      <p className="modal-subtitle">管理创作资料，回看已保存内容；写操作仍受项目只读门禁约束。</p>
      <div className="s1-tabs" role="tablist" aria-label="数据与回看工具">
        {TABS.map(([value, label]) => <button key={value} type="button" role="tab" aria-selected={tab === value}
          className={tab === value ? "is-active" : ""} onClick={() => setTab(value)}>{label}</button>)}
      </div>
      <div className="s1-workspace" role="tabpanel">
        {tab === "materials" && <MaterialWorkspace project={props.project} api={props.api} readOnly={props.readOnly} />}
        {tab === "summaries" && <SummaryWorkspace project={props.project} api={props.api} chapter={props.chapter} readOnly={props.readOnly} />}
        {tab === "foreshadows" && <ForeshadowWorkspace project={props.project} api={props.api} chapter={props.chapter} readOnly={props.readOnly} />}
        {tab === "consistency" && <ConsistencyWorkspace project={props.project} api={props.api} chapter={props.chapter} />}
        {tab === "comparison" && <ComparisonWorkspace project={props.project} api={props.api} chapter={props.chapter} snapshots={props.snapshots} />}
      </div>
    </div>
  </div>;
}
