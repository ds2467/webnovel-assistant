import { memo } from "react";
import type { WorkbenchApi } from "../api/client";
import type { SaveStatus } from "../editor/useChapterEditor";
import { RAIL_TOOLS, toolLabel } from "../scope";
import type { RailTab } from "../useAssistantRail";
import type { ChapterMetadata, Project, SearchResult, VolumeInfo } from "../types";
import { ContinueWorkspace } from "./ContinueWorkspace";
import { DeflavorWorkspace } from "./DeflavorWorkspace";
import { DraftWorkspace } from "./DraftWorkspace";
import { Icon } from "./Icon";
import { MaterialWorkspace } from "./MaterialWorkspace";
import { OutlineWorkspace } from "./OutlineWorkspace";
import { ReviewWorkspace } from "./ReviewWorkspace";

interface StatusSidebarProps {
  status: SaveStatus;
  message: string;
  readOnly?: boolean;
  /** Server-reported reason codes that keep the project read-only. */
  readOnlyReasons?: string[];
  /** 右栏查询区所需；缺失时（例如单测只渲染状态栏）不渲染查询。 */
  project?: Project;
  api?: WorkbenchApi;
  /** 当前打开的章节元数据，供 AI 助手工作面生成草稿使用。 */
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
  onRetry: () => void;
  onDisposeRecovery?: () => void;
}

const statusText: Record<SaveStatus, string> = {
  loading: "正在读取章节", clean: "正文已保存", pending: "正在记录编辑",
  dirty: "恢复日志已记录", saving: "正在保存正文", saved: "正文已保存",
  offline: "本地连接中断", conflict: "检测到版本冲突",
  readonly: "项目处于只读保护", recovery: "存在待恢复版本",
  "recovery-invalid": "恢复数据需处置", error: "写入尚未完成",
};

/** Human-readable, actionable hints for server read-only reason codes. */
const REASON_HINTS: Record<string, string> = {
  RECOVERY_CANDIDATES: "有未接管的恢复候选，请打开章节接管或以磁盘为准丢弃。",
  RECOVERY_INVALID: "恢复日志校验失败，请在章节内处置损坏的恢复数据。",
  RECOVERY_LOG_INVALID: "恢复日志格式损坏，请以磁盘为准丢弃。",
  RECOVERY_CHAIN_BROKEN: "恢复日志哈希链断裂，请以磁盘为准丢弃。",
  RECOVERY_CHECKSUM_MISMATCH: "恢复日志校验和不匹配，请以磁盘为准丢弃。",
  JOURNAL_RECOVERY_FAILED: "中断事务恢复失败，请检查书库目录。",
  BIBLE_INVALID: "作品设定文件校验失败，请修复设定圣经。",
  HEALTH_CHECK_FAILED: "数据体检未通过，请查看健康报告。",
};

const EMPTY_REASONS: string[] = [];

/**
 * 右栏助手槽：只承载当前工作面（入口是编辑区顶部的 AI 动作条），
 * 下方是本章状态与版本入口。六个工作面常挂载、hidden 切换，切走不丢输入。
 * P2-22: memoized so long-chapter typing only re-renders the editor chrome
 * when save status actually changes, not all six hidden workspaces per key.
 */
export const StatusSidebar = memo(function StatusSidebar(props: StatusSidebarProps) {
  const warning = ["offline", "conflict", "readonly", "recovery", "recovery-invalid", "error"].includes(props.status);
  const reasons = props.readOnlyReasons ?? EMPTY_REASONS;
  const showAssistant = RAIL_TOOLS.length > 0 && props.project && props.api;
  const tabs: readonly RailTab[] = props.railTabs?.length
    ? props.railTabs
    : (RAIL_TOOLS as readonly RailTab[]);
  const active: RailTab = props.railTab && tabs.includes(props.railTab) ? props.railTab : (tabs[0] ?? "materials");
  return (
    <aside className="status-sidebar" aria-label="助手与章节状态">
      {showAssistant && props.onRailResizeStart && (
        <div className={`rail-resizer${props.railDragging ? " is-dragging" : ""}`}
          role="separator" aria-label="拖拽调整助手栏宽度" aria-orientation="vertical"
          onPointerDown={props.onRailResizeStart} />
      )}
      <div className="status-inner">
        <div className="sidebar-heading"><span>{showAssistant ? `助手 · ${toolLabel(active)}` : "助手"}</span>
          <button type="button" className="icon-button" onClick={props.onClose} aria-label="收起状态栏">
            <Icon name="close" className="h-4 w-4" /></button></div>
        {showAssistant && (
          <>
            {/* 各工作面始终挂载、用 hidden 切换，切换动作不丢各自的输入与状态。 */}
            <section className="rail-section" id="assistant-rail-panel" role="tabpanel"
              aria-label={toolLabel(active)}>
              <div className="rail-query" hidden={active !== "materials"}>
                <MaterialWorkspace project={props.project!} api={props.api!} readOnly={!!props.readOnly}
                  volumes={props.volumes} onLocate={props.onLocateSearch} />
              </div>
              <div className="rail-query" hidden={active !== "continue"}>
                <ContinueWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                  api={props.api!} readOnly={!!props.readOnly} active={active === "continue"} />
              </div>
              <div className="rail-query" hidden={active !== "review"}>
                <ReviewWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                  api={props.api!} readOnly={!!props.readOnly} active={active === "review"} />
              </div>
              <div className="rail-query" hidden={active !== "outline"}>
                <OutlineWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                  api={props.api!} readOnly={!!props.readOnly} active={active === "outline"} />
              </div>
              <div className="rail-query" hidden={active !== "deflavor"}>
                <DeflavorWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                  api={props.api!} readOnly={!!props.readOnly} active={active === "deflavor"} />
              </div>
              <div className="rail-pane" hidden={active !== "draft"}>
                <DraftWorkspace projectId={props.project!.projectId} chapter={props.chapter ?? null}
                  api={props.api!} readOnly={!!props.readOnly} active={active === "draft"} />
              </div>
            </section>
          </>
        )}
        <section className="px-5 py-6">
          {/* 正常保存态由底栏「正文已保存 · 最后保存时间」呈现，右栏只在异常或有处置动作时展开说明，避免同一状态重复出现 */}
          {(warning || reasons.length > 0 || (props.status !== "clean" && props.status !== "saved")) && (
            <div className={`save-state ${warning ? "is-warning" : ""}`}>
              <span className="state-icon"><Icon name={warning ? "alert" : "check"} /></span>
              <div><h2>{statusText[props.status]}</h2>
                <p>{props.message || stateDescription(props.status)}</p></div>
            </div>
          )}
          {["offline", "error"].includes(props.status)
            && <button type="button" className="secondary-button mt-5 w-full" onClick={props.onRetry}>
            <Icon name="retry" className="h-4 w-4" />重试本地连接</button>}
          {props.status === "recovery-invalid" && props.onDisposeRecovery && (
            <button type="button" className="secondary-button mt-5 w-full" onClick={props.onDisposeRecovery}>
              <Icon name="recovery" className="h-4 w-4" />以磁盘为准并处置恢复数据</button>
          )}
          {reasons.length > 0 && (
            <ul className="readonly-reasons mt-4 space-y-1">
              {reasons.map((code) => (
                <li key={code}><code>{code}</code><span>{REASON_HINTS[code] ?? "请按提示处理后重试。"}</span></li>
              ))}
            </ul>
          )}
          <div className={`recovery-indicator ${warning || reasons.length > 0 ? "" : "mt-0 border-t-0 pt-0"}`}>
            <span className={warning ? "bg-accent" : "bg-[#6e8973]"} />
            {warning ? "自动写入保护已启用" : "恢复日志与 Markdown 存储正常"}</div>
        </section>
        <div className="mt-auto px-5 pb-6">
          <div className="shortcut-note"><p><kbd>Ctrl</kbd><span>+</span><kbd>S</kbd><span>立即保存</span></p>
            <p><kbd>Ctrl</kbd><span>+</span><kbd>K</kbd><span>命令面板</span></p>
            <p><kbd>Ctrl</kbd><span>+</span><kbd>Shift</kbd><span>+</span><kbd>F</kbd><span>专注写作</span></p>
            <p><kbd>Alt</kbd><span>+</span><kbd>↑</kbd><span>/</span><kbd>↓</kbd><span>切换章节</span></p>
            <p>失焦保存 · 30 秒空闲自动保存</p></div>
        </div>
      </div>
    </aside>
  );
});

function stateDescription(status: SaveStatus): string {
  if (status === "dirty") return "编辑已持久化，保存后更新 Markdown。";
  if (status === "recovery") return "为避免覆盖，当前正文已设为只读。";
  if (status === "recovery-invalid") return "磁盘正文可查看；损坏的恢复日志需人工处置后才能写入。";
  if (status === "readonly") return "项目只读已启用，请按上方原因处理后继续。";
  if (status === "pending" || status === "saving") return "请稍候，正在确认本地写入。";
  return "所有已确认修改均已写入本地书库。";
}
