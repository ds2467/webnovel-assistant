import { memo } from "react";
import type { WorkbenchApi } from "../api/client";
import type { SaveStatus } from "../editor/useChapterEditor";
import { RAIL_TOOLS, toolLabel } from "../scope";
import type { RailTab } from "../useAssistantRail";
import type { QuoteBlock } from "../lib/annotation";
import type { ChapterMetadata, Project, SearchResult, VolumeInfo } from "../types";
import { ContinueWorkspace } from "./ContinueWorkspace";
import { DeflavorWorkspace } from "./DeflavorWorkspace";
import { DraftWorkspace } from "./DraftWorkspace";
import { Icon } from "./Icon";
import { MaterialWorkspace } from "./MaterialWorkspace";
import { ReviewWorkspace } from "./ReviewWorkspace";

interface StatusSidebarProps {
  /** 保存状态等运行信息已移到底部统一状态栏；保留这些字段仅为兼容既有调用方。 */
  status?: SaveStatus;
  message?: string;
  readOnly?: boolean;
  readOnlyReasons?: string[];
  /** 右栏查询区所需；缺失时（例如单测只渲染状态栏）不渲染查询。 */
  project?: Project;
  api?: WorkbenchApi;
  /** 当前打开的章节元数据，供 AI 草稿工作面生成草稿使用。 */
  chapter?: ChapterMetadata | null;
  /** 可用助手工作面与当前工作面（由 Workbench 持有，入口在编辑区顶部动作条）。 */
  railTabs?: readonly RailTab[];
  railTab?: RailTab;
  railDragging?: boolean;
  onRailResizeStart?: (event: React.PointerEvent<HTMLDivElement>) => void;
  /** 分卷列表，供全文检索按卷筛选。 */
  volumes?: VolumeInfo[];
  /** 点击检索结果定位到章节或设定。 */
  onLocateSearch?: (result: SearchResult, keyword: string) => void;
  onClose: () => void;
  onRetry?: () => void;
  onDisposeRecovery?: () => void;
  /** P1-3：待确认任务汇总（右栏顶部条）；运行中/历史视图依赖后端会话列表，暂缓。 */
  pendingTasks?: {
    candidates: number;
    recovery: number;
    conflicts: number;
    memoryPending: number;
    onOpenMemory?: () => void;
  };
  /** P2-4：从正文选区「引用给助手」带来的引用块，只传给目标工作面。 */
  quote?: QuoteBlock | null;
  onClearQuote?: () => void;
  /** P2-2：把 AI 任务（待确认事项）拆到独立窗口（只读快照）。 */
  onOpenAssistantDetached?: () => void;
}

/**
 * 右栏助手槽：整高只承载当前助手工作面（入口是编辑区顶部的 AI 动作条），
 * 保存状态、恢复提示、备份与待处理数全部收进底部状态栏，不再占用助手空间。
 * 各工作面常挂载、hidden 切换，切走不丢输入。
 */
export const StatusSidebar = memo(function StatusSidebar(props: StatusSidebarProps) {
  const showAssistant = RAIL_TOOLS.length > 0 && props.project && props.api;
  const tabs: readonly RailTab[] = props.railTabs?.length
    ? props.railTabs
    : (RAIL_TOOLS as readonly RailTab[]);
  const active: RailTab = props.railTab && tabs.includes(props.railTab) ? props.railTab : (tabs[0] ?? "materials");
  return (
    <aside className="status-sidebar" aria-label="助手">
      {showAssistant && props.onRailResizeStart && (
        <div className={`rail-resizer${props.railDragging ? " is-dragging" : ""}`}
          role="separator" aria-label="拖拽调整助手栏宽度" aria-orientation="vertical"
          onPointerDown={props.onRailResizeStart} />
      )}
      <div className="status-inner">
        <div className="sidebar-heading"><span>{showAssistant ? `助手 · ${toolLabel(active)}` : "助手"}</span>
          <div className="sidebar-heading-actions">
            {props.onOpenAssistantDetached && (
              <button type="button" className="icon-button" onClick={props.onOpenAssistantDetached}
                aria-label="在新窗口打开 AI 任务" title="在新窗口打开 AI 任务（只读快照）">
                <Icon name="popout" className="h-4 w-4" /></button>
            )}
            <button type="button" className="icon-button" onClick={props.onClose} aria-label="收起状态栏">
              <Icon name="close" className="h-4 w-4" /></button>
          </div></div>
        {props.pendingTasks && (() => {
          const { candidates, recovery, conflicts, memoryPending, onOpenMemory } = props.pendingTasks;
          const items: Array<{ label: string; count: number; hint: string; onOpen?: () => void }> = [
            { label: "候选", count: candidates, hint: "在编辑区「项目」菜单的候选与快照中采纳或回退" },
            { label: "待恢复", count: recovery, hint: "正文上方的提示条提供接管与处置" },
            { label: "冲突", count: conflicts, hint: "正文上方的提示条提供冲突解决" },
            { label: "记忆", count: memoryPending, hint: "打开复盘与质检的记忆页签确认入典", onOpen: onOpenMemory },
          ].filter((item) => item.count > 0);
          if (items.length === 0) return null;
          return (
            <div className="assistant-pending" role="status" aria-label="待确认任务">
              {items.map((item) => (
                <button key={item.label} type="button" className="assistant-pending-chip"
                  title={item.hint} disabled={!item.onOpen}
                  onClick={() => item.onOpen?.()}>
                  {item.label} <strong>{item.count}</strong>
                </button>
              ))}
            </div>
          );
        })()}
        {showAssistant && (
          <section className="rail-section" id="assistant-rail-panel" role="tabpanel"
            aria-label={toolLabel(active)}>
            {/* 各工作面始终挂载、用 hidden 切换，切换动作不丢各自的输入与状态。 */}
            <div className="rail-query" hidden={active !== "materials"}>
              <MaterialWorkspace project={props.project!} api={props.api!} readOnly={!!props.readOnly}
                volumes={props.volumes} onLocate={props.onLocateSearch} />
            </div>
            <div className="rail-query" hidden={active !== "continue"}>
              <ContinueWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                api={props.api!} readOnly={!!props.readOnly} active={active === "continue"}
                quote={props.quote?.tab === "continue" ? props.quote : null} onClearQuote={props.onClearQuote} />
            </div>
            <div className="rail-query" hidden={active !== "review"}>
              <ReviewWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                api={props.api!} readOnly={!!props.readOnly} active={active === "review"}
                quote={props.quote?.tab === "review" ? props.quote : null} onClearQuote={props.onClearQuote} />
            </div>
            <div className="rail-query" hidden={active !== "deflavor"}>
              <DeflavorWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                api={props.api!} readOnly={!!props.readOnly} active={active === "deflavor"}
                quote={props.quote?.tab === "deflavor" ? props.quote : null} onClearQuote={props.onClearQuote} />
            </div>
            <div className="rail-pane" hidden={active !== "draft"}>
              <DraftWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                api={props.api!} readOnly={!!props.readOnly} active={active === "draft"}
                quote={props.quote?.tab === "draft" ? props.quote : null} onClearQuote={props.onClearQuote} />
            </div>
          </section>
        )}
      </div>
    </aside>
  );
});
