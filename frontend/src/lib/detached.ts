/**
 * P2-2 多窗口 / 可拆离工作区（只读快照分支）。
 *
 * 后端会话是「单窗口」不变量：子窗口若自行 openSession 会吊销主窗口的页面令牌，
 * 所以拆离窗口不直接访问本地 API，而是由主窗口通过 window.open + postMessage
 * 推送只读快照（复盘与质检 / AI 任务 / 拆书报告）；子窗口把自身的窗口 bounds
 * 记进浏览器缓存，主窗口下次开窗时按记忆的位置与尺寸打开。
 * 这里只放纯函数：URL 规格、bounds 校验、消息协议与三类快照构建。
 */
import type { BookAnalysisRecord, ConsistencyReport, ReviewNote } from "../types";

export type DetachedKind = "review" | "assistant" | "analysis";

export const DETACHED_KINDS: readonly DetachedKind[] = ["review", "assistant", "analysis"];

export const DETACHED_CHANNEL = "shimo-detached";
export const DETACHED_BOUNDS_PREFIX = "shimo.window.bounds.";

export const DETACHED_KIND_LABELS: Record<DetachedKind, string> = {
  review: "复盘与质检",
  assistant: "AI 任务",
  analysis: "拆书报告",
};

export interface DetachedSpec {
  kind: DetachedKind;
  projectId: string;
  projectName: string;
  chapterId?: string;
  chapterTitle?: string;
  analysisId?: string;
  /** 快照到达前的窗口标题（由主窗口给出）。 */
  title?: string;
}

export interface DetachedItem {
  id: string;
  title: string;
  detail?: string;
  badge?: string;
  tone?: "info" | "ok" | "warn" | "danger";
}

export interface DetachedSection {
  id: string;
  title: string;
  items: DetachedItem[];
  /** items 为空时的说明文案。 */
  empty?: string;
}

export interface DetachedSnapshot {
  kind: DetachedKind;
  title: string;
  subtitle?: string;
  /** 主窗口生成这份快照的时间（ISO）。 */
  updatedAt: string;
  sections: DetachedSection[];
  note?: string;
}

export interface WindowBounds {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** 各拆离面的默认尺寸；最小尺寸防止被压到不可读。 */
export const DETACHED_DEFAULT_SIZE: Record<DetachedKind, { width: number; height: number }> = {
  review: { width: 760, height: 860 },
  assistant: { width: 560, height: 720 },
  analysis: { width: 880, height: 880 },
};
export const DETACHED_MIN_WIDTH = 420;
export const DETACHED_MIN_HEIGHT = 360;

function isDetachedKind(value: unknown): value is DetachedKind {
  return typeof value === "string" && (DETACHED_KINDS as string[]).includes(value);
}

/** 从 location.search 解析拆离规格；不是拆离页或参数无效时返回 null。 */
export function parseDetachedSpec(search: string): DetachedSpec | null {
  const params = new URLSearchParams(search);
  const kind = params.get("detached");
  if (!isDetachedKind(kind)) return null;
  const projectId = params.get("projectId") ?? "";
  const projectName = params.get("projectName") ?? "";
  if (kind !== "analysis" && !projectId) return null;
  const spec: DetachedSpec = { kind, projectId, projectName };
  const chapterId = params.get("chapterId");
  const chapterTitle = params.get("chapterTitle");
  const analysisId = params.get("analysisId");
  const title = params.get("title");
  if (chapterId) spec.chapterId = chapterId;
  if (chapterTitle) spec.chapterTitle = chapterTitle;
  if (analysisId) spec.analysisId = analysisId;
  if (title) spec.title = title;
  return spec;
}

/** 生成拆离页地址：沿用当前入口页面（workbench.html / preview.html），只带拆离参数。 */
export function buildDetachedUrl(baseHref: string, spec: DetachedSpec): string {
  const url = new URL(baseHref);
  url.search = "";
  url.hash = "";
  const params = url.searchParams;
  params.set("detached", spec.kind);
  params.set("projectId", spec.projectId);
  params.set("projectName", spec.projectName);
  if (spec.chapterId) params.set("chapterId", spec.chapterId);
  if (spec.chapterTitle) params.set("chapterTitle", spec.chapterTitle);
  if (spec.analysisId) params.set("analysisId", spec.analysisId);
  if (spec.title) params.set("title", spec.title);
  return url.toString();
}

export function detachedWindowName(kind: DetachedKind): string {
  return `shimo-detached-${kind}`;
}

export function boundsStorageKey(kind: DetachedKind): string {
  return `${DETACHED_BOUNDS_PREFIX}${kind}`;
}

function boundedSize(value: unknown, min: number, max: number): number | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  const rounded = Math.round(value);
  return rounded < min || rounded > max ? null : rounded;
}

/** 校验并规范化窗口 bounds（坏数据或过小尺寸一律丢弃，不做静默夹取）。 */
export function normalizeBounds(raw: unknown): WindowBounds | null {
  if (!raw || typeof raw !== "object") return null;
  const source = raw as Record<string, unknown>;
  const width = boundedSize(source.width, DETACHED_MIN_WIDTH, 10000);
  const height = boundedSize(source.height, DETACHED_MIN_HEIGHT, 10000);
  if (width === null || height === null) return null;
  const left = typeof source.left === "number" && Number.isFinite(source.left) ? Math.round(source.left) : null;
  const top = typeof source.top === "number" && Number.isFinite(source.top) ? Math.round(source.top) : null;
  if (left === null || top === null) return null;
  return { left, top, width, height };
}

export function parseWindowBounds(raw: string | null | undefined): WindowBounds | null {
  if (!raw) return null;
  try {
    return normalizeBounds(JSON.parse(raw));
  } catch {
    return null;
  }
}

/** 从窗口对象读取当前 bounds（jsdom 等尺寸为 0 的环境返回 null，不覆盖已记住的位置）。 */
export function captureWindowBounds(view: {
  screenX?: number; screenY?: number; outerWidth?: number; outerHeight?: number;
}): WindowBounds | null {
  return normalizeBounds({
    left: view.screenX, top: view.screenY, width: view.outerWidth, height: view.outerHeight,
  });
}

/**
 * 生成 window.open 的 features：有记住的 bounds 就用记住的，
 * 否则按各面默认尺寸在工作区内居中。屏幕过小时收缩到工作区以内。
 */
export function windowFeatures(
  kind: DetachedKind,
  saved: WindowBounds | null,
  screen?: { availWidth: number; availHeight: number; availLeft?: number; availTop?: number },
): string {
  const fallback = DETACHED_DEFAULT_SIZE[kind];
  const width = Math.max(DETACHED_MIN_WIDTH, saved?.width ?? fallback.width);
  const height = Math.max(DETACHED_MIN_HEIGHT, saved?.height ?? fallback.height);
  const area = screen && screen.availWidth > 0 && screen.availHeight > 0 ? screen : undefined;
  let left: number;
  let top: number;
  if (saved && (!area || isVisibleOnScreen(area, { left: saved.left, top: saved.top, width, height }))) {
    left = saved.left;
    top = saved.top;
  } else if (area) {
    const originLeft = area.availLeft ?? 0;
    const originTop = area.availTop ?? 0;
    const fitWidth = Math.min(width, area.availWidth);
    const fitHeight = Math.min(height, area.availHeight);
    return `popup=yes,resizable=yes,scrollbars=yes,width=${fitWidth},height=${fitHeight},`
      + `left=${Math.round(originLeft + (area.availWidth - fitWidth) / 2)},`
      + `top=${Math.round(originTop + (area.availHeight - fitHeight) / 2)}`;
  } else {
    left = 80;
    top = 60;
  }
  return `popup=yes,resizable=yes,scrollbars=yes,width=${Math.round(width)},height=${Math.round(height)},left=${Math.round(left)},top=${Math.round(top)}`;
}

/**
 * A remembered position is only reusable while a usable slice of it is still on
 * screen; after a monitor change `window.open` would silently open off-screen.
 */
function isVisibleOnScreen(
  screen: { availWidth: number; availHeight: number; availLeft?: number; availTop?: number },
  bounds: WindowBounds,
): boolean {
  const left = screen.availLeft ?? 0;
  const top = screen.availTop ?? 0;
  const visibleWidth = Math.min(bounds.left + bounds.width, left + screen.availWidth)
    - Math.max(bounds.left, left);
  const visibleHeight = Math.min(bounds.top + bounds.height, top + screen.availHeight)
    - Math.max(bounds.top, top);
  return visibleWidth >= DETACHED_MIN_WIDTH / 2 && visibleHeight >= DETACHED_MIN_HEIGHT / 2;
}

/* ------------------------------ 消息协议 ------------------------------ */

export interface HostSnapshotMessage {
  channel: typeof DETACHED_CHANNEL;
  from: "host";
  type: "snapshot";
  kind: DetachedKind;
  snapshot: DetachedSnapshot;
}

export interface ViewHelloMessage {
  channel: typeof DETACHED_CHANNEL;
  from: "view";
  type: "hello" | "refresh";
  kind: DetachedKind;
}

export type DetachedMessage = HostSnapshotMessage | ViewHelloMessage;

export function hostSnapshotMessage(kind: DetachedKind, snapshot: DetachedSnapshot): HostSnapshotMessage {
  return { channel: DETACHED_CHANNEL, from: "host", type: "snapshot", kind, snapshot };
}

export function viewSignalMessage(kind: DetachedKind, type: "hello" | "refresh"): ViewHelloMessage {
  return { channel: DETACHED_CHANNEL, from: "view", type, kind };
}

export function parseDetachedMessage(data: unknown): DetachedMessage | null {
  if (!data || typeof data !== "object") return null;
  const source = data as Record<string, unknown>;
  if (source.channel !== DETACHED_CHANNEL) return null;
  if (!isDetachedKind(source.kind)) return null;
  if (source.from === "host" && source.type === "snapshot") {
    const snapshot = source.snapshot as DetachedSnapshot | undefined;
    if (!snapshot || typeof snapshot !== "object" || snapshot.kind !== source.kind) return null;
    if (typeof snapshot.title !== "string" || !Array.isArray(snapshot.sections)) return null;
    // Validate the nested shape too: a section without `items` used to crash the
    // detached window while rendering.
    const sectionsValid = snapshot.sections.every((section) =>
      Boolean(section)
      && typeof section === "object"
      && Array.isArray((section as { items?: unknown }).items)
      && (section as { items: unknown[] }).items.every((item) => Boolean(item) && typeof item === "object"),
    );
    if (!sectionsValid) return null;
    return source as unknown as HostSnapshotMessage;
  }
  if (source.from === "view" && (source.type === "hello" || source.type === "refresh")) {
    return source as unknown as ViewHelloMessage;
  }
  return null;
}

/* ------------------------------ 快照构建 ------------------------------ */

export interface PendingCounts {
  candidates: number;
  recovery: number;
  conflicts: number;
  memoryPending: number;
}

function clipText(text: string, limit: number): string {
  const clean = (text ?? "").replace(/\s+/g, " ").trim();
  return clean.length <= limit ? clean : `${clean.slice(0, limit - 1)}…`;
}

function clockOf(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getMonth() + 1}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function pendingItems(pending: PendingCounts): DetachedItem[] {
  const items: DetachedItem[] = [];
  if (pending.candidates > 0) {
    items.push({
      id: "pending:candidates", badge: "候选", tone: "warn", title: `${pending.candidates} 份候选稿待采纳或放弃`,
      detail: "回到主窗口编辑区「项目」菜单的候选与快照里处理。",
    });
  }
  if (pending.recovery > 0) {
    items.push({
      id: "pending:recovery", badge: "待恢复", tone: "warn", title: `${pending.recovery} 份未落盘的恢复版本`,
      detail: "回到主窗口正文上方的恢复提示条接管或处置。",
    });
  }
  if (pending.conflicts > 0) {
    items.push({
      id: "pending:conflicts", badge: "冲突", tone: "danger", title: `${pending.conflicts} 处版本冲突待解决`,
      detail: "回到主窗口正文上方的冲突提示条选择保留哪一版。",
    });
  }
  if (pending.memoryPending > 0) {
    items.push({
      id: "pending:memory", badge: "记忆", tone: "warn", title: `${pending.memoryPending} 条记忆待确认入典`,
      detail: "回到主窗口「复盘与质检 · 记忆」确认后才写入长期记忆。",
    });
  }
  return items;
}

function chapterSuffix(chapterOrder?: number, chapterTitle?: string): string {
  if (!chapterTitle) return "";
  return chapterOrder ? ` · 第 ${chapterOrder} 章 ${chapterTitle}` : ` · ${chapterTitle}`;
}

export interface ReviewSnapshotInput {
  projectName: string;
  chapterOrder?: number;
  chapterTitle?: string;
  /** 仅当前章的批注。 */
  notes: readonly ReviewNote[];
  pending: PendingCounts;
  consistency: ConsistencyReport | null;
  now?: string;
}

/** 复盘 / 质检快照：本章批注 + 一致性检查 + 待确认任务。 */
export function buildReviewSnapshot(input: ReviewSnapshotInput): DetachedSnapshot {
  const openCount = input.notes.filter((note) => note.status === "open").length;
  const noteItems: DetachedItem[] = input.notes.map((note) => {
    const quote = note.quote ? `原文：“${clipText(note.quote, 48)}” · ` : "";
    return {
      id: `note:${note.id}`,
      badge: note.status === "open" ? "待处理" : "已解决",
      tone: note.status === "open" ? "warn" : "ok",
      title: clipText(note.body, 120) || "（无正文）",
      detail: `${quote}${note.author || "未署名"}`,
    };
  });
  const consistencyItems: DetachedItem[] = (input.consistency?.issues ?? []).map((issue, index) => ({
    id: `issue:${index}:${issue.code}`,
    badge: issue.severity === "error" ? "错误" : "提醒",
    tone: issue.severity === "error" ? "danger" : "warn",
    title: issue.message,
    detail: [issue.code, issue.quote ? `“${clipText(issue.quote, 40)}”` : ""].filter(Boolean).join(" · ") || undefined,
  }));
  const consistencyEmpty = input.consistency
    ? input.consistency.issues.length === 0
      ? `规则检查没有发现一致性问题（已检查 ${input.consistency.checkedChapterCount} 章）。`
      : undefined
    : "尚未读取到一致性检查结果（可能未运行或本地接口不可用）。";
  const pending = pendingItems(input.pending);
  const generatedAt = input.consistency?.generatedAt ? clockOf(input.consistency.generatedAt) : "";
  return {
    kind: "review",
    title: `复盘与质检${chapterSuffix(input.chapterOrder, input.chapterTitle)}`,
    subtitle: [input.projectName, `${openCount} 条批注待处理`].filter(Boolean).join(" · "),
    updatedAt: input.now ?? new Date().toISOString(),
    sections: [
      {
        id: "notes", title: `本章批注（${input.notes.length}）`, items: noteItems,
        empty: "本章还没有批注。回到主窗口选中正文即可添加批注或引用给助手。",
      },
      {
        id: "consistency",
        title: `一致性检查${input.consistency && generatedAt ? `（${generatedAt}）` : ""}`,
        items: consistencyItems, empty: consistencyEmpty,
      },
      {
        id: "pending", title: "待确认任务", items: pending,
        empty: "没有待确认的任务。",
      },
    ],
    note: "这里是主窗口的只读快照；批注处理、冲突解决与记忆入典请回到主窗口操作。",
  };
}

export interface AssistantSnapshotInput {
  projectName: string;
  chapterOrder?: number;
  chapterTitle?: string;
  /** 当前打开的助手工作面名称（如「审查」「续写」）；未打开时为空。 */
  activeWorkspace?: string;
  pending: PendingCounts;
  now?: string;
}

/** AI 任务快照：当前只汇总待确认事项与当前工作面（运行中/历史会话尚未接入）。 */
export function buildAssistantSnapshot(input: AssistantSnapshotInput): DetachedSnapshot {
  const pending = pendingItems(input.pending);
  const total = pending.length;
  return {
    kind: "assistant",
    title: "AI 任务 · 待确认事项",
    subtitle: [input.projectName, chapterSuffix(input.chapterOrder, input.chapterTitle).replace(/^ · /, "")]
      .filter(Boolean).join(" · "),
    updatedAt: input.now ?? new Date().toISOString(),
    sections: [
      {
        id: "pending", title: `待确认任务（${total} 项）`, items: pending,
        empty: "当前没有待确认的 AI 任务。生成候选、出现恢复版本、版本冲突或记忆待确认后会出现在这里。",
      },
      {
        id: "workspace", title: "当前工作面",
        items: [{
          id: "workspace:active",
          badge: input.activeWorkspace ? "打开中" : "未打开",
          tone: input.activeWorkspace ? "info" : undefined,
          title: input.activeWorkspace ? `助手 · ${input.activeWorkspace}` : "右栏助手未打开",
          detail: "运行中任务与历史会话尚未接入拆离视图；需要你确认的事项会实时同步到这里。",
        }],
      },
    ],
    note: "这里是主窗口的只读快照，随主窗口状态刷新；生成、采纳与回退请回到主窗口操作。",
  };
}

/** 拆书报告快照：拆书元信息 + 结构化报告全文（只读）。 */
export function buildAnalysisSnapshot(
  record: BookAnalysisRecord | null,
  options: { subtitle?: string; now?: string } = {},
): DetachedSnapshot {
  const now = options.now ?? new Date().toISOString();
  if (!record) {
    return {
      kind: "analysis",
      title: "拆书报告",
      subtitle: options.subtitle,
      updatedAt: now,
      sections: [{
        id: "empty", title: "报告", items: [],
        empty: "主窗口当前没有选中的拆书记录。请在拆书模块选择一本已拆解的书后再拆离。",
      }],
      note: "这里是主窗口的只读快照。",
    };
  }
  const report = record.report;
  const overview: DetachedItem[] = [
    { id: "overview:file", badge: "原书", title: record.filename || record.title },
    { id: "overview:size", badge: "体量", title: `${record.charCount.toLocaleString("zh-CN")} 字 · ${record.chapterCount} 章` },
    { id: "overview:model", badge: "模型", title: record.model || "未记录", detail: `${record.totalTokens} token · 约 ¥${record.estimatedCostCny.toFixed(4)}` },
  ];
  if (record.excerpt) {
    overview.push({ id: "overview:excerpt", badge: "节选", title: clipText(record.excerpt, 160) });
  }
  const sections: DetachedSection[] = [{ id: "overview", title: "概览", items: overview }];
  if (!report) {
    sections.push({
      id: "report", title: "拆书报告", items: [],
      empty: "这本书还没有生成拆书报告。请回到主窗口的拆书模块生成后再拆离。",
    });
  } else {
    const textSection = (id: string, title: string, text: string): DetachedSection => ({
      id, title, items: text ? [{ id: `${id}:text`, title: text }] : [],
      empty: text ? undefined : "报告未包含这一部分。",
    });
    sections.push(textSection("summary", "总评", report.summary));
    sections.push(textSection("structure", "结构布局", report.structure));
    sections.push(textSection("pacing", "节奏与爽点", report.pacing));
    sections.push(textSection("style", "文风特征", report.style));
    sections.push({
      id: "characters", title: `关键人物（${report.characters.length}）`,
      items: report.characters.map((item, index) => ({
        id: `character:${index}`, badge: item.role || undefined, title: item.name, detail: item.arc || undefined,
      })),
      empty: "报告未包含关键人物。",
    });
    sections.push({
      id: "hooks", title: `钩子 / 爽点（${report.hooks.length}）`,
      items: report.hooks.map((text, index) => ({ id: `hook:${index}`, title: text })),
      empty: "报告未包含钩子 / 爽点。",
    });
    sections.push({
      id: "techniques", title: `可借鉴技巧（${report.techniques.length}）`,
      items: report.techniques.map((text, index) => ({ id: `technique:${index}`, title: text })),
      empty: "报告未包含可借鉴技巧。",
    });
    sections.push({
      id: "advice", title: `写作建议（${report.advice.length}）`,
      items: report.advice.map((text, index) => ({ id: `advice:${index}`, title: text })),
      empty: "报告未包含写作建议。",
    });
  }
  return {
    kind: "analysis",
    title: `拆书报告 · ${record.title}`,
    subtitle: options.subtitle,
    updatedAt: now,
    sections,
    note: "这里是主窗口的只读快照；重新拆解、套用模板与导出请回到主窗口的拆书模块操作。",
  };
}
