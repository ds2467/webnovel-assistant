import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { WorkbenchApi } from "../api/client";
import type { SaveStatus } from "../editor/useChapterEditor";
import {
  collectInlineTerms,
  findInlineMatches,
  paragraphIndexAt,
  splitSourceLines,
  type InlineMatch,
  type InlineTerm,
} from "../editor/highlight";
import { computeTypewriterScrollTop, measureCaretTop } from "../editor/typewriter";
import { countWords } from "../editor/wordCount";
import { aiScopeLine, AI_SCOPE_NOTE, CHAPTER_STATUS_HINTS } from "../lib/aiScope";
import {
  NOTE_BODY_MAX_CHARS, clipQuote, computeAnnotationDots, locateQuote, paragraphRangeText, quotePreview,
  quoteSourceLabel, type QuoteBlock, type QuoteTarget,
} from "../lib/annotation";
import { buildAssistantSnapshot, buildReviewSnapshot } from "../lib/detached";
import { createDetachedHost } from "../lib/detachedHost";
import { messageOf } from "../lib/errors";
import { APP_THEMES, DENSITIES, UI_SCALES, getAppearance, setAppearance } from "../lib/appearance";
import { matchShortcut, shortcutHint } from "../lib/shortcuts";
import { useEditorEnhancements } from "../editor/useEditorEnhancements";
import type {
  BackupStatus, BibleDocumentResponse, ChapterStatus, ConsistencyReport, Project, ProjectSummary,
  ReviewNote, RewriteAction, SearchResult, SettingEntry,
} from "../types";
import { CHAPTER_STATUSES } from "../types";
import { DIALOG_TOOLS, RAIL_TOOLS, RELEASE_SCOPE, toolDetail, toolLabel, type ToolKey } from "../scope";
import { useAssistantRail, type RailTab } from "../useAssistantRail";
import { useCandidates } from "../workbench/useCandidates";
import { useChapterCatalog } from "../workbench/useChapterCatalog";
import { useSnapshots } from "../workbench/useSnapshots";
import { useWorkbenchDialogs } from "../workbench/useWorkbenchDialogs";
import { AppearanceDialog } from "./AppearanceDialog";
import { ArchivePanel } from "./ArchivePanel";
import { AssistantActionBar } from "./AssistantActionBar";
import { BackupDialog } from "./BackupDialog";
import { CloudSyncDialog } from "./CloudSyncDialog";
import { BiblePanel, type BibleView } from "./BiblePanel";
import { readPreference, readStringArrayPreference, writePreference } from "../lib/preferences";
import { EmergencePanel } from "./EmergencePanel";
import { MarkdownPreviewPane } from "./EditorMarkdownPreview";
import { EditorWordHud } from "./EditorWordHud";
import { MemoPanel } from "./MemoPanel";
import { TodayPanel } from "./TodayPanel";
import { ChapterTabs } from "./ChapterTabs";
import { SplitReference } from "./SplitReference";
import { ChapterSidebar } from "./ChapterSidebar";
import { CommandPalette, type CommandItem } from "./CommandPalette";
import { ComplianceDialog } from "./ComplianceDialog";
import { EditorNotice } from "./EditorNotice";
import { EditorToolbar, type EditorEnhanceControls } from "./EditorToolbar";
import { ExportDialog } from "./ExportDialog";
import {
  FocusModeControls, focusThemeColors, loadFocusSettings, saveFocusSettings, type FocusSettings,
} from "./FocusModeControls";
import { Icon } from "./Icon";
import { LibraryTreePanel } from "./LibraryTreePanel";
import { OutlinePanel } from "./OutlinePanel";
import { ProjectSwitcher } from "./ProjectSwitcher";
import { S1ToolsPanel } from "./S1ToolsPanel";
import { SelectionRewriteDialog, type SelectionTarget } from "./SelectionRewriteDialog";
import { ShortcutHelp } from "./ShortcutHelp";
import { StatusSidebar } from "./StatusSidebar";
import { WorkbenchMoreMenu } from "./WorkbenchMoreMenu";
import { WorkbenchLeftRail, WorkbenchToolsPanel } from "./WorkbenchToolsPanel";
import { WritingStatsDialog } from "./WritingStatsDialog";
import { WorkbenchStatusBar, editorPersistenceLabel } from "./WorkbenchStatusBar";
import { WorkbenchViewMenu } from "./WorkbenchViewMenu";
import { WrapUpDialog } from "./WrapUpDialog";

const EMPTY_READ_ONLY_REASONS: string[] = [];
const EMPTY_COMMANDS: CommandItem[] = [];

// Layout constants that used to be bare numbers sprinkled through the render
// tree; grouping them keeps the annotation/term-card offsets adjustable.
const ANNOTATION_DOT_INSET_PX = 28;
/** 批注点等输入停顿后再测量，避免每次按键都做全文回流。 */
const ANNOTATION_MEASURE_DEBOUNCE_MS = 160;
const TERM_CARD_WIDTH_PX = 300;
const TERM_CARD_HEIGHT_PX = 228;
const TERM_CARD_MARGIN_PX = 12;
const TERM_HIDE_DELAY_MS = 180;
const TERM_BODY_CLIP_CHARS = 110;

const SELECTION_ACTIONS: readonly { key: RewriteAction; label: string }[] = [
  { key: "expand", label: "扩写" },
  { key: "shrink", label: "缩写" },
  { key: "polish", label: "润色" },
  { key: "dialogue", label: "改写对话" },
  { key: "style", label: "文风转换" },
];

const NOTE_FILTERS: readonly { value: "all" | "open" | "resolved"; label: string }[] = [
  { value: "all", label: "全部" },
  { value: "open", label: "待处理" },
  { value: "resolved", label: "已解决" },
];

/** P2-4：编辑器内的批注输入表单状态（打开时把选区固定下来）。 */
interface NoteComposerState {
  selection: SelectionTarget;
  body: string;
  author: string;
  error: string;
  busy: boolean;
}

interface AnnotationDotLayout {
  noteId: string;
  top: number;
  left: number;
}

interface WorkbenchProps {
  api: WorkbenchApi;
  project: Project;
  readOnly?: boolean;
  readOnlyReasons?: string[];
  onRefreshSession?: () => Promise<void>;
  onSelectDirectory: () => Promise<string | null>;
  onOpenProject?: (root: string, name: string) => Promise<boolean>;
  /** Registered by the workbench so the shell can flush/save before switching works. */
  beforeLeaveRef?: { current: (() => Promise<boolean>) | null };
  /** 返回作品库（一级页面）——收进顶栏项目切换器菜单里，不再单占一个顶栏按钮。 */
  onExitLibrary?: () => void;
  accountMenu?: ReactNode;
  /** Whether the workbench is the visible app view; hidden instances stay mounted. */
  active?: boolean;
  /** 书架登记的作品（项目切换器里的「最近作品」，取前 5 个）。 */
  projects?: ProjectSummary[];
  /** 切换到另一个作品（先保存再轮换会话）。 */
  onSwitchProject?: (projectId: string) => Promise<{ ok: boolean; message?: string }>;
  /** 只改当前作品显示名。 */
  onRenameProject?: (name: string) => Promise<{ ok: boolean; message?: string }>;
  /** P2-1：资料树里的「拆书 / 提示词 / 知识卡」跳转到对应模块（由 App 的模块导航提供）。 */
  onOpenModule?: (module: "analysis" | "prompts" | "cards") => void;
}

/** Connect project navigation and the chapter editor as one durable workflow. */
export function Workbench({
  api, project, readOnly = false, readOnlyReasons = EMPTY_READ_ONLY_REASONS, onRefreshSession,
  onSelectDirectory, onOpenProject, beforeLeaveRef, onExitLibrary, accountMenu, active = true,
  projects, onSwitchProject, onRenameProject, onOpenModule,
}: WorkbenchProps) {
  const projectId = project.projectId;
  const [findSignal, setFindSignal] = useState(0);
  const [findPreset, setFindPreset] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const pendingCaretRef = useRef<number | "end" | null>(null);
  const [selection, setSelection] = useState<SelectionTarget | null>(null);
  const [toolError, setToolError] = useState("");
  const [rightOpen, setRightOpen] = useState(true);
  const [leftCollapsed, setLeftCollapsed] = useState(false);
  // P1-4：左栏「章节 | 资料」模式。资料模式把策划对象停靠在左栏，不再遮挡正文；
  // 记住上次的选择，重进作品时保持。
  const [leftMode, setLeftMode] = useState<"chapters" | "planning">(() =>
    readPreference("shimo.left.mode") === "planning" ? "planning" : "chapters");
  // P2-1：资料模式默认落在对象树（「tree」）；点具体对象或快捷入口再切换到对应面板。
  const [planningTool, setPlanningTool] = useState<"tree" | "memo" | "bible" | "outline">("tree");
  useEffect(() => { writePreference("shimo.left.mode", leftMode); }, [leftMode]);

  // P1-1：今日页。空项目/空书库默认打开；「收工」完成后也落到这里。
  const [todayOpen, setTodayOpen] = useState(false);
  const [todayJustWrappedUp, setTodayJustWrappedUp] = useState(false);

  // P1-2：章节标签（最近打开的章节，按作品记忆）与向右拆分的只读参考槽。
  const [openTabs, setOpenTabs] = useState<string[]>([]);
  const [splitOpen, setSplitOpen] = useState(false);
  useEffect(() => {
    setOpenTabs(readStringArrayPreference(`shimo.tabs.${project.projectId}`));
    setSplitOpen(false);
  }, [project.projectId]);
  useEffect(() => {
    writePreference(`shimo.tabs.${project.projectId}`, JSON.stringify(openTabs));
  }, [project.projectId, openTabs]);

  const [focusMode, setFocusMode] = useState(false);
  const [focusSettings, setFocusSettings] = useState<FocusSettings>(() => loadFocusSettings());
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [appearanceOpen, setAppearanceOpen] = useState(false);
  const [reloadNonce, setReloadNonce] = useState(0);
  const [backupStatus, setBackupStatus] = useState<BackupStatus | null>(null);
  const [cloudSyncOpen, setCloudSyncOpen] = useState(false);
  const [railDragging, setRailDragging] = useState(false);
  const railDragStart = useRef<{ x: number; width: number } | null>(null);
  // B5 editor enhancements: inline term highlights/cards, paragraph focus, markdown split and word HUD.
  const [enhance, updateEnhance] = useEditorEnhancements();
  const [bibleEntries, setBibleEntries] = useState<SettingEntry[]>([]);
  const [termCard, setTermCard] = useState<{ term: InlineTerm; left: number; top: number } | null>(null);
  const termHideTimer = useRef<number | null>(null);
  const mirrorInnerRef = useRef<HTMLDivElement>(null);
  const [caretOffset, setCaretOffset] = useState(0);
  const [focusBox, setFocusBox] = useState<{ top: number; bottom: number } | null>(null);

  // P2-4 行内标注与「引用给助手」：选段引用块进助手工作面；批注复用 review-notes 文档。
  const [quote, setQuote] = useState<QuoteBlock | null>(null);
  const quoteTokenRef = useRef(0);
  const [chapterNotes, setChapterNotes] = useState<ReviewNote[]>([]);
  const [notesError, setNotesError] = useState("");
  const [notesPanelOpen, setNotesPanelOpen] = useState(false);
  const [noteFilter, setNoteFilter] = useState<"all" | "open" | "resolved">("all");
  const [noteComposer, setNoteComposer] = useState<NoteComposerState | null>(null);
  const [noteNotice, setNoteNotice] = useState("");
  const [detachedNotice, setDetachedNotice] = useState("");
  const [activeNoteId, setActiveNoteId] = useState<string | null>(null);
  const [confirmingNoteId, setConfirmingNoteId] = useState<string | null>(null);
  const [notesBusy, setNotesBusy] = useState(false);
  const [annotationDots, setAnnotationDots] = useState<AnnotationDotLayout[]>([]);
  const annotationDotsRef = useRef<HTMLDivElement>(null);
  const clearQuote = useCallback(() => setQuote(null), []);

  const clearToolError = useCallback(() => setToolError(""), []);
  const dialogs = useWorkbenchDialogs(clearToolError);
  const {
    statsOpen, setStatsOpen,
    exportOpen, setExportOpen,
    backupOpen, setBackupOpen,
    archiveOpen, setArchiveOpen,
    bibleOpen, setBibleOpen, bibleView, setBibleView, openBible,
    memoOpen, setMemoOpen, memoPreview, setMemoPreview,
    emergenceOpen, setEmergenceOpen,
    outlineOpen, setOutlineOpen,
    toolsOpen, setToolsOpen, toolsInitialTool, setToolsInitialTool,
    toolsLeftSnapshot, setToolsLeftSnapshot, closeTools,
    complianceOpen, setComplianceOpen, complianceTab, openCompliance,
    rewriteDialog, setRewriteDialog,
    wrapupOpen, setWrapupOpen, wrapupBusy, setWrapupBusy, wrapupNote, setWrapupNote,
  } = dialogs;

  const enterPlanning = useCallback((tool: "memo" | "bible" | "outline", view?: BibleView) => {
    setLeftMode("planning");
    setPlanningTool(tool);
    if (tool === "bible" && view) setBibleView(view);
  }, [setBibleView]);

  // P2-1：左栏「章节 | 资料」切换；切到资料先看对象树，已在资料模式时不打断当前对象。
  const changeLeftMode = useCallback((mode: "chapters" | "planning") => {
    if (mode === "chapters") { setLeftMode("chapters"); return; }
    if (leftMode === "planning") return;
    setLeftMode("planning");
    setPlanningTool("tree");
  }, [leftMode]);

  const openLibraryTree = useCallback(() => {
    setLeftCollapsed(false);
    setLeftMode("planning");
    setPlanningTool("tree");
  }, []);

  const openToolsAt = useCallback((key: ToolKey) => {
    setToolsLeftSnapshot(null);
    setToolsInitialTool(key);
    setToolsOpen(true);
  }, [setToolsInitialTool, setToolsLeftSnapshot, setToolsOpen]);

  const catalog = useChapterCatalog({
    api, projectId, readOnly, reloadNonce, setReloadNonce, onRefreshSession,
  });
  const {
    chapters, volumes, selectedId, selected, orderedChapters, recoveryChapterCount,
    catalogLoading, navigationBusy, setNavigationBusy, actionError,
    clearUndoEntry, undoBusy, undoNotice, undoLastAction,
    editor, selectChapter, resolveConflict,
    createChapter, renameChapter, toggleChapterStatus, deleteChapter,
    createVolume, renameVolume, deleteVolume, reorderVolumes, moveChapter,
    adoptRecovery, disposeInvalidRecovery,
  } = catalog;

  // 空书库默认打开今日页（EmptyCatalog 状态由它承接）。
  useEffect(() => {
    if (!catalogLoading && chapters.length === 0) setTodayOpen(true);
  }, [catalogLoading, chapters.length]);

  // P1-3：记忆待确认数（入典确认），其余待确认在候选/恢复/冲突各自入口。
  const [memoryPending, setMemoryPending] = useState(0);
  useEffect(() => {
    let alive = true;
    setMemoryPending(0);
    const fetchMemory = (api as unknown as { getMemory?: WorkbenchApi["getMemory"] }).getMemory;
    if (typeof fetchMemory !== "function") return;
    fetchMemory.call(api, project.projectId)
      .then((view) => { if (alive) setMemoryPending(view.pending.length); })
      .catch(() => { if (alive) setMemoryPending(0); });
    return () => { alive = false; };
  }, [api, project.projectId]);

  // 任何路径打开章节（侧栏/今日页/标签/上一章下一章）都会出现在标签栏。
  useEffect(() => {
    if (!selectedId) return;
    setOpenTabs((prev) => prev.includes(selectedId) ? prev : [...prev.slice(-7), selectedId]);
  }, [selectedId]);

  const railAvailable: readonly RailTab[] = useMemo(
    () => ([
      ...(RELEASE_SCOPE.tools.materials ? ["materials" as const] : []),
      ...(RELEASE_SCOPE.tools.continue ? ["continue" as const] : []),
      ...(RELEASE_SCOPE.tools.review ? ["review" as const] : []),
      ...(RELEASE_SCOPE.tools.deflavor ? ["deflavor" as const] : []),
      ...(RELEASE_SCOPE.tools.draft ? ["draft" as const] : []),
    ]),
    [],
  );
  const rail = useAssistantRail(railAvailable);

  // P2-4：本章批注读取（复用 review-notes 文档）；后端/预览环境没有该接口时保持空列表。
  const reloadChapterNotes = useCallback(async () => {
    const loader = (api as unknown as { listReviewNotes?: WorkbenchApi["listReviewNotes"] }).listReviewNotes;
    if (typeof loader !== "function") { setChapterNotes([]); setNotesError(""); return; }
    try {
      const document = await loader.call(api, project.projectId);
      setChapterNotes(Array.isArray(document?.notes) ? document.notes : []);
      setNotesError("");
    } catch (err) {
      setNotesError(messageOf(err, "批注读取失败。"));
    }
  }, [api, project.projectId]);

  useEffect(() => { void reloadChapterNotes(); }, [reloadChapterNotes, selectedId]);

  // 引用块和批注输入都绑定到某一章：换章即清空，避免把上一章的摘录带进新章。
  useEffect(() => {
    setQuote(null);
    setNoteComposer(null);
    setActiveNoteId(null);
    setConfirmingNoteId(null);
    setNoteNotice("");
    setDetachedNotice("");
  }, [selectedId]);

  const chapterNotesForChapter = useMemo(
    () => (selectedId ? chapterNotes.filter((note) => note.chapterId === selectedId) : []),
    [chapterNotes, selectedId],
  );
  const openChapterNotes = useMemo(
    () => chapterNotesForChapter.filter((note) => note.status === "open"),
    [chapterNotesForChapter],
  );
  const visibleChapterNotes = useMemo(
    () => (noteFilter === "all"
      ? chapterNotesForChapter
      : chapterNotesForChapter.filter((note) => note.status === noteFilter)),
    [chapterNotesForChapter, noteFilter],
  );

  // 段落边缘批注小点：按摘录在正文中的真实像素位置测量；布局不可用（如无布局单测）时不显示。
  useLayoutEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea || !selected || openChapterNotes.length === 0) {
      setAnnotationDots((prev) => (prev.length === 0 ? prev : []));
      return;
    }
    const timer = window.setTimeout(() => {
      const left = textarea.offsetLeft + textarea.clientWidth - ANNOTATION_DOT_INSET_PX;
      const dots = computeAnnotationDots(editor.body, openChapterNotes, (offset) => measureCaretTop(textarea, offset));
      setAnnotationDots(dots.map((dot) => ({ noteId: dot.noteId, top: dot.top, left })));
    }, ANNOTATION_MEASURE_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [selected, openChapterNotes, editor.body, focusMode, focusSettings.fontSize, focusSettings.lineHeight,
    enhance.markdown, rightOpen, leftCollapsed, selectedId]);

  useEffect(() => {
    const textarea = textareaRef.current;
    const layer = annotationDotsRef.current;
    if (!textarea || !layer) return;
    layer.style.transform = `translateY(${-textarea.scrollTop}px)`;
  }, [annotationDots, selectedId]);
  const rollbackDisabled = editor.readOnly
    || !["clean", "saved"].includes(editor.status)
    || !editor.fileHash;
  // 字数与保存态统一由底部状态栏呈现：liveWords 随输入变化，savedWordCount 为已落盘基线。
  const liveWords = useMemo(() => countWords(editor.body), [editor.body]);
  const savedWordCount = editor.wordCount;
  const headerWarning = editor.readOnly
    || ["offline", "conflict", "readonly", "recovery", "recovery-invalid", "error"].includes(editor.status);

  // Load character/glossary entries for inline highlighting; refresh after the bible panel closes.
  useEffect(() => {
    if (bibleOpen) return;
    const loader = (api as unknown as {
      getBible?: (projectId: string) => Promise<BibleDocumentResponse>;
    }).getBible;
    if (typeof loader !== "function") {
      setBibleEntries([]);
      return;
    }
    let active = true;
    void Promise.resolve(loader.call(api, projectId)).then((doc) => {
      if (active) setBibleEntries(doc?.entries ?? []);
    }).catch(() => {
      if (active) setBibleEntries([]);
    });
    return () => { active = false; };
  }, [api, projectId, bibleOpen]);

  const inlineTerms = useMemo(() => collectInlineTerms(bibleEntries), [bibleEntries]);
  const inlineMatches = useMemo(
    () => (enhance.highlight ? findInlineMatches(editor.body, inlineTerms) : []),
    [enhance.highlight, editor.body, inlineTerms],
  );
  const showMirror = (enhance.highlight && inlineMatches.length > 0) || enhance.paragraphFocus;
  const activeParagraphIndex = useMemo(
    () => (enhance.paragraphFocus ? paragraphIndexAt(editor.body, caretOffset) : -1),
    [enhance.paragraphFocus, editor.body, caretOffset],
  );

  // Let the shell drain this editor before opening/closing a session: switching
  // works rotates the page token, so unacked batches must be saved first.
  useEffect(() => {
    if (!beforeLeaveRef) return;
    const guard = async () => {
      if (!selected) return true;
      if (editor.status === "conflict") return false;
      if (editor.status === "recovery") return true;
      return editor.save();
    };
    beforeLeaveRef.current = guard;
    return () => {
      if (beforeLeaveRef.current === guard) beforeLeaveRef.current = null;
    };
  }, [beforeLeaveRef, editor, selected]);

  const compareSnapshotFromPanel = useCallback((snapshotId: string) => {
    setToolsInitialTool("comparison");
    setToolsLeftSnapshot(snapshotId);
    setToolsOpen(true);
  }, [setToolsInitialTool, setToolsLeftSnapshot, setToolsOpen]);

  const {
    snapshots, snapshotLoading, snapshotError, refreshSnapshots,
    createSnapshot, rollbackSnapshot, renameSnapshot,
  } = useSnapshots({
    api, projectId, selectedId, selected, editor, rollbackDisabled,
    navigationBusy, setNavigationBusy, setReloadNonce, onCompareSnapshot: compareSnapshotFromPanel,
  });

  const {
    candidates, candidateLoading, candidateError, candidateBusy, adoptionBases,
    refreshCandidates, createCandidate, adoptCandidate, dismissCandidate, rollbackCandidate,
  } = useCandidates({
    api, projectId, selectedId, selected, editor, rollbackDisabled,
    setReloadNonce, refreshSnapshots,
  });

  // P2-2：可拆离窗口（复盘与质检 / AI 任务）。子窗口不直接访问本地 API（避免吊销本窗口页面令牌），
  // 而是由本窗口通过 postMessage 推送只读快照；子窗口发 hello / refresh 时本窗口回推最新快照。
  const [detachedHost] = useState(() => createDetachedHost());
  const [consistencyPreview, setConsistencyPreview] = useState<ConsistencyReport | null>(null);
  const consistencyLoadRef = useRef<{ chapterId: string | null; at: number } | null>(null);

  const pendingCounts = useMemo(() => ({
    candidates: candidates.filter((item) => item.candidate.status === "pending").length,
    recovery: editor.recoveryCount,
    conflicts: editor.status === "conflict" ? 1 : 0,
    memoryPending,
  }), [candidates, editor.recoveryCount, editor.status, memoryPending]);

  const reviewSnapshot = useMemo(() => buildReviewSnapshot({
    projectName: project.name,
    chapterOrder: selected?.order,
    chapterTitle: selected?.title,
    notes: chapterNotesForChapter,
    pending: pendingCounts,
    consistency: consistencyPreview,
  }), [project.name, selected, chapterNotesForChapter, pendingCounts, consistencyPreview]);

  const assistantSnapshot = useMemo(() => buildAssistantSnapshot({
    projectName: project.name,
    chapterOrder: selected?.order,
    chapterTitle: selected?.title,
    activeWorkspace: rightOpen ? toolLabel(rail.active) : undefined,
    pending: pendingCounts,
  }), [project.name, selected, rightOpen, rail.active, pendingCounts]);

  useEffect(() => { detachedHost.publish(reviewSnapshot); }, [detachedHost, reviewSnapshot]);
  useEffect(() => { detachedHost.publish(assistantSnapshot); }, [detachedHost, assistantSnapshot]);

  // 一致性检查是只读规则检查；仅在拆离复盘窗口打开/刷新时按需读取，失败按「未读取到」显示。
  // 换章即清掉上一章的一致性检查快照（子窗口打开时随之显示「尚未读取」再按需重取）。
  useEffect(() => {
    consistencyLoadRef.current = null;
    setConsistencyPreview(null);
  }, [selectedId]);

  const loadConsistencyPreview = useCallback(async (force = false) => {
    const checker = (api as unknown as { checkConsistency?: WorkbenchApi["checkConsistency"] }).checkConsistency;
    if (typeof checker !== "function") { setConsistencyPreview(null); return; }
    const last = consistencyLoadRef.current;
    if (!force && last && last.chapterId === selectedId && Date.now() - last.at < 5000) return;
    consistencyLoadRef.current = { chapterId: selectedId, at: Date.now() };
    try {
      setConsistencyPreview((await checker.call(api, project.projectId, selectedId || undefined)) ?? null);
    } catch {
      setConsistencyPreview(null);
    }
  }, [api, project.projectId, selectedId]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const request = detachedHost.handleMessage(event);
      if (!request) return;
      if (request.kind === "review") void loadConsistencyPreview(request.type === "refresh");
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [detachedHost, loadConsistencyPreview]);

  const openDetachedReview = useCallback(() => {
    const result = detachedHost.open({
      kind: "review", projectId: project.projectId, projectName: project.name,
      chapterId: selected?.id, chapterTitle: selected?.title, title: "复盘与质检",
    }, reviewSnapshot);
    if (!result.ok) {
      setDetachedNotice("新窗口被浏览器拦截，请允许本站弹出窗口后重试。");
      return;
    }
    setDetachedNotice("");
    void loadConsistencyPreview(true);
  }, [detachedHost, project.projectId, project.name, selected, reviewSnapshot, loadConsistencyPreview]);

  const openDetachedAssistant = useCallback(() => {
    const result = detachedHost.open({
      kind: "assistant", projectId: project.projectId, projectName: project.name,
      chapterId: selected?.id, chapterTitle: selected?.title, title: "AI 任务",
    }, assistantSnapshot);
    if (!result.ok) {
      setDetachedNotice("新窗口被浏览器拦截，请允许本站弹出窗口后重试。");
      return;
    }
    setDetachedNotice("");
  }, [detachedHost, project.projectId, project.name, selected, assistantSnapshot]);

  const commandShortcutRef = useRef<{
    chapters: typeof chapters;
    selectedId: string | null;
    select: ((chapterId: string) => Promise<void>) | null;
    snapshot: (() => void) | null;
    enhance: Record<string, (() => void) | undefined>;
  }>({ chapters: [], selectedId: null, select: null, snapshot: null, enhance: {} });


  // Apply a caret request after controlled body updates (undo/redo/paste/replace).
  useEffect(() => {
    const pending = pendingCaretRef.current;
    if (pending === null) return;
    const textarea = textareaRef.current;
    if (!textarea) return;
    const position = pending === "end"
      ? textarea.value.length
      : Math.max(0, Math.min(pending, textarea.value.length));
    textarea.focus();
    textarea.setSelectionRange(position, position);
    pendingCaretRef.current = null;
    setSelection(null);
  }, [editor.body]);

  // 顶部动作药丸只切换工作面并确保右栏展开；再次点击已激活的药丸不收起，避免误关面板。
  const selectRailTab = useCallback((tab: RailTab) => {
    rail.select(tab);
    setRightOpen(true);
  }, [rail.select]);

  // P2-1：资料树统一检索的服务端命中按来源类型分发到对应入口。
  const openLibrarySearchResult = useCallback((result: SearchResult, keyword: string) => {
    if (result.kind === "chapter" || result.kind === "setting") {
      void locateSearchResultRef.current(result, keyword);
      return;
    }
    if (result.kind === "material") { selectRailTab("materials"); return; }
    if (result.kind === "summary") { openToolsAt("summaries"); return; }
    if (result.kind === "memory") openToolsAt("memory");
  }, [selectRailTab, openToolsAt]);

  // 右栏宽度拖拽：向左拖增宽（起始宽 + 起始X - 当前X），夹紧由 hook 负责。
  const onRailResizeStart = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    railDragStart.current = { x: event.clientX, width: rail.width };
    setRailDragging(true);
    const target = event.currentTarget;
    target.setPointerCapture?.(event.pointerId);
  }, [rail.width]);

  useEffect(() => {
    if (!railDragging) return;
    const onMove = (event: PointerEvent) => {
      if (!railDragStart.current) return;
      rail.resize(railDragStart.current.width + railDragStart.current.x - event.clientX);
    };
    const onUp = () => {
      railDragStart.current = null;
      setRailDragging(false);
      rail.persist();
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
  }, [railDragging, rail.resize]);


  const refreshBackupStatus = useCallback(async () => {
    if (!RELEASE_SCOPE.backups) return;
    try {
      setBackupStatus(await api.getBackupStatus(project.projectId));
    } catch {
      // 备份状态只是提示信息，读取失败不应阻塞写作主链路。
    }
  }, [api, project.projectId]);

  useEffect(() => {
    void refreshBackupStatus();
  }, [refreshBackupStatus]);

  // Daily first-open auto backup: guarded so older test fakes and read-only
  // sessions never trigger an unexpected write.
  useEffect(() => {
    if (!RELEASE_SCOPE.backups || readOnly || typeof api.runAutoBackup !== "function") return;
    let active = true;
    void api.runAutoBackup(project.projectId).then((result) => {
      if (active && result.ran) void refreshBackupStatus();
    }).catch(() => {
      if (active) void refreshBackupStatus();
    });
    return () => { active = false; };
  }, [api, project.projectId, readOnly, refreshBackupStatus]);

  // 切换章节时，上一章的选区与改写/排版弹窗全部失效。
  useEffect(() => {
    setSelection(null);
    setRewriteDialog(null);
    setComplianceOpen(false);
    setToolError("");
    setTermCard(null);
    setFocusBox(null);
    setCaretOffset(0);
  }, [selectedId]);

  const saveBeforeExternalAction = async () => {
    if (navigationBusy) return false;
    setNavigationBusy(true);
    try {
      return await editor.save();
    } finally {
      setNavigationBusy(false);
    }
  };

  const openRestoredProject = async (destination: string) => {
    if (!onOpenProject || !await saveBeforeExternalAction()) return false;
    return onOpenProject(destination, project.name);
  };

  /** 项目切换器「打开其他作品…」：选一个本地目录，按目录末段命名并打开（先保存当前章节）。 */
  const openOtherWork = async () => {
    if (!onOpenProject) return;
    const dir = await onSelectDirectory();
    if (!dir) return;
    const trimmed = dir.replace(/[\\/]+$/, "");
    const name = trimmed.split(/[\\/]/).pop() || "未命名作品";
    const ok = await onOpenProject(trimmed, name);
    if (!ok) setToolError("未能打开所选目录，请确认它是有效的拾墨书库。");
  };

  const locateSearchResult = async (result: SearchResult, keyword: string) => {
    if (result.kind === "chapter") {
      if (result.resourceId !== selectedId) await selectChapter(result.resourceId);
      if (keyword.trim()) {
        setFindPreset(keyword.trim());
        setFindSignal((value) => value + 1);
      }
      return;
    }
    if (result.kind === "setting") enterPlanning("bible", "all");
  };
  // Stable wrappers keep the memoized right sidebar from re-rendering per keystroke.
  const locateSearchResultRef = useRef(locateSearchResult);
  locateSearchResultRef.current = locateSearchResult;
  const handleLocateSearch = useCallback((result: SearchResult, keyword: string) => {
    void locateSearchResultRef.current(result, keyword);
  }, []);
  const closeStatusSidebar = useCallback(() => setRightOpen(false), []);
  const disposeRecoveryRef = useRef(disposeInvalidRecovery);
  disposeRecoveryRef.current = disposeInvalidRecovery;
  const handleDisposeRecovery = useCallback(() => { void disposeRecoveryRef.current(); }, []);

  // 收工是所有检查的汇总点：在这里保存、汇总，绝不打断正在打的字。
  const openWrapUp = async () => {
    if (navigationBusy || wrapupBusy) return;
    setWrapupBusy(true);
    setWrapupNote("");
    try {
      if (selected && !editor.readOnly && editor.status !== "recovery") {
        const saved = await editor.save();
        if (!saved) setWrapupNote("本章这次没有保存成功，下面只反映已经落盘的内容。");
      }
      setWrapupOpen(true);
    } catch {
      setWrapupNote("保存时出错了，下面只反映已经落盘的内容。");
      setWrapupOpen(true);
    } finally {
      setWrapupBusy(false);
    }
  };

  useEffect(() => {
    if (!active) return;
    // P2-3：所有全局快捷键走 lib/shortcuts 注册表，默认绑定与旧版一致，可被用户在「外观与快捷键」里自定义。
    const onShortcut = (event: KeyboardEvent) => {
      const action = matchShortcut(event);
      if (!action) return;
      const snapshot = commandShortcutRef.current;
      switch (action) {
        case "palette":
          event.preventDefault();
          setPaletteOpen((value) => !value);
          return;
        case "today":
          event.preventDefault();
          setTodayOpen((value) => !value);
          return;
        case "focus":
          event.preventDefault();
          setFocusMode((value) => !value);
          return;
        case "snapshot":
          event.preventDefault();
          snapshot.snapshot?.();
          return;
        case "prevChapter":
        case "nextChapter": {
          const index = snapshot.chapters.findIndex((item) => item.id === snapshot.selectedId);
          if (index < 0) return;
          const target = snapshot.chapters[index + (action === "nextChapter" ? 1 : -1)];
          if (!target) return;
          event.preventDefault();
          void snapshot.select?.(target.id);
          return;
        }
        default: {
          const toggle = snapshot.enhance[action];
          if (toggle) {
            event.preventDefault();
            toggle();
          }
        }
      }
    };
    window.addEventListener("keydown", onShortcut);
    return () => window.removeEventListener("keydown", onShortcut);
  }, [active]);

  const updateFocusSettings = (next: FocusSettings) => {
    setFocusSettings(next);
    saveFocusSettings(next);
  };

  const toggleTypewriter = () => {
    updateFocusSettings({ ...focusSettings, typewriter: !focusSettings.typewriter });
  };
  const enhanceControls: EditorEnhanceControls = {
    highlight: enhance.highlight,
    onToggleHighlight: () => updateEnhance({ highlight: !enhance.highlight }),
    typewriter: focusSettings.typewriter,
    onToggleTypewriter: toggleTypewriter,
    markdown: enhance.markdown,
    onToggleMarkdown: () => updateEnhance({ markdown: !enhance.markdown }),
    paragraphFocus: enhance.paragraphFocus,
    onToggleParagraphFocus: () => updateEnhance({ paragraphFocus: !enhance.paragraphFocus }),
    wordHud: enhance.wordHud,
    onToggleWordHud: () => updateEnhance({ wordHud: !enhance.wordHud }),
  };
  // 键名与 lib/shortcuts 的动作 id 对齐（highlight / typewriter / markdown / paragraph / hud）。
  const enhanceToggles: Record<string, () => void> = {
    highlight: enhanceControls.onToggleHighlight,
    typewriter: toggleTypewriter,
    markdown: enhanceControls.onToggleMarkdown,
    paragraph: enhanceControls.onToggleParagraphFocus,
    hud: enhanceControls.onToggleWordHud,
  };

  useEffect(() => {
    commandShortcutRef.current = {
      chapters: orderedChapters,
      selectedId,
      select: selectChapter,
      snapshot: () => { void createSnapshot("快捷键快照"); },
      enhance: enhanceToggles,
    };
  });

  const clearTermHideTimer = () => {
    if (termHideTimer.current !== null) {
      window.clearTimeout(termHideTimer.current);
      termHideTimer.current = null;
    }
  };

  const scheduleTermHide = () => {
    clearTermHideTimer();
    termHideTimer.current = window.setTimeout(() => {
      termHideTimer.current = null;
      setTermCard(null);
    }, TERM_HIDE_DELAY_MS);
  };

  const findTermMark = (target: EventTarget | null): HTMLElement | null => {
    if (!(target instanceof Element)) return null;
    const mark = target.closest(".editor-term-mark");
    return mark instanceof HTMLElement ? mark : null;
  };

  const showTermCard = (mark: HTMLElement) => {
    const key = mark.dataset.termKey ?? "";
    const text = mark.dataset.term ?? "";
    const term = inlineTerms.find((item) => item.key === key && item.text === text);
    if (!term) return;
    clearTermHideTimer();
    const rect = mark.getBoundingClientRect();
    const width = TERM_CARD_WIDTH_PX;
    const viewport = typeof window !== "undefined" ? window.innerWidth : 1024;
    const viewportHeight = typeof window !== "undefined" ? window.innerHeight : 768;
    const left = Math.max(TERM_CARD_MARGIN_PX, Math.min(rect.left, Math.max(TERM_CARD_MARGIN_PX, viewport - width - 16)));
    const top = Math.max(TERM_CARD_MARGIN_PX, Math.min(rect.bottom + 6, viewportHeight - TERM_CARD_HEIGHT_PX));
    setTermCard({ term, left, top });
  };

  const onMirrorMouseOver = (event: React.MouseEvent<HTMLDivElement>) => {
    const mark = findTermMark(event.target);
    if (!mark) return;
    showTermCard(mark);
  };

  const onMirrorMouseOut = (event: React.MouseEvent<HTMLDivElement>) => {
    const mark = findTermMark(event.target);
    if (!mark) return;
    const related = event.relatedTarget as Node | null;
    if (related && mark.contains(related)) return;
    scheduleTermHide();
  };

  const onMirrorClick = (event: React.MouseEvent<HTMLDivElement>) => {
    const mark = findTermMark(event.target);
    if (!mark) return;
    const start = Number(mark.dataset.start ?? "0");
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.focus();
    textarea.setSelectionRange(start, start);
    setCaretOffset(start);
  };

  useEffect(() => {
    if (!termCard) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setTermCard(null);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [termCard]);

  useEffect(() => () => clearTermHideTimer(), []);

  useEffect(() => {
    if (!enhance.highlight) setTermCard(null);
  }, [enhance.highlight]);

  /** Keep the highlight mirror and annotation dots aligned with the textarea's scroll offset. */
  const syncMirrorScroll = () => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    const shift = `translateY(${-textarea.scrollTop}px)`;
    if (mirrorInnerRef.current) mirrorInnerRef.current.style.transform = shift;
    if (annotationDotsRef.current) annotationDotsRef.current.style.transform = shift;
  };

  useEffect(() => {
    if (!showMirror) return;
    const textarea = textareaRef.current;
    const inner = mirrorInnerRef.current;
    if (!textarea || !inner) return;
    const align = () => {
      if (textarea.clientWidth > 0) {
        inner.style.width = `${textarea.clientWidth}px`;
        inner.style.marginLeft = `${textarea.offsetLeft}px`;
        inner.style.marginRight = "0";
      }
      inner.style.transform = `translateY(${-textarea.scrollTop}px)`;
    };
    align();
    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(align);
      observer.observe(textarea);
      return () => observer.disconnect();
    }
    window.addEventListener("resize", align);
    return () => window.removeEventListener("resize", align);
  }, [showMirror, selectedId, focusMode, focusSettings.fontSize, focusSettings.lineHeight, enhance.markdown]);

  // Paragraph focus: measure the active paragraph's real line box in the mirror and mask the rest.
  useLayoutEffect(() => {
    if (!showMirror || !enhance.paragraphFocus || activeParagraphIndex < 0) {
      setFocusBox(null);
      return;
    }
    const inner = mirrorInnerRef.current;
    if (!inner) {
      setFocusBox(null);
      return;
    }
    const nodes = inner.querySelectorAll<HTMLElement>(".editor-para");
    const target = nodes[activeParagraphIndex];
    if (!target) {
      setFocusBox(null);
      return;
    }
    const innerRect = inner.getBoundingClientRect();
    const rects = target.getClientRects();
    if (rects.length === 0 || innerRect.height <= 0) {
      setFocusBox(null);
      return;
    }
    let top = Number.POSITIVE_INFINITY;
    let bottom = Number.NEGATIVE_INFINITY;
    for (const rect of Array.from(rects)) {
      if (rect.top < top) top = rect.top;
      if (rect.bottom > bottom) bottom = rect.bottom;
    }
    setFocusBox({
      top: Math.max(0, top - innerRect.top),
      bottom: Math.max(0, bottom - innerRect.top),
    });
  }, [showMirror, enhance.paragraphFocus, activeParagraphIndex, editor.body, focusMode,
    focusSettings.fontSize, focusSettings.lineHeight, enhance.markdown]);

  const mirrorContent = useMemo(() => {
    if (!showMirror) return null;
    const lines = splitSourceLines(editor.body);
    const activeMatches: InlineMatch[] = enhance.highlight ? inlineMatches : [];
    const nodes: ReactNode[] = [];
    let matchIndex = 0;
    let paraIndex = 0;
    lines.forEach((line, lineIndex) => {
      if (lineIndex > 0) nodes.push("\n");
      const lineEnd = line.start + line.text.length;
      const pieces: ReactNode[] = [];
      let cursor = line.start;
      while (matchIndex < activeMatches.length && activeMatches[matchIndex].start < lineEnd) {
        const match = activeMatches[matchIndex];
        matchIndex += 1;
        if (match.start < line.start || match.end > lineEnd) continue;
        if (match.start > cursor) {
          pieces.push(line.text.slice(cursor - line.start, match.start - line.start));
        }
        pieces.push(
          <mark key={`${lineIndex}:${match.start}`} className={`editor-term-mark is-${match.term.kind}`}
            data-term-key={match.term.key} data-term={match.term.text}
            data-start={match.start} data-end={match.end}>
            {line.text.slice(match.start - line.start, match.end - line.start)}
          </mark>,
        );
        cursor = match.end;
      }
      if (cursor < lineEnd) pieces.push(line.text.slice(cursor - line.start));
      if (line.text.trim().length > 0) {
        nodes.push(
          <span key={`para-${lineIndex}`} className="editor-para" data-para-index={paraIndex}>
            {pieces}
          </span>,
        );
        paraIndex += 1;
      } else if (pieces.length > 0) {
        nodes.push(<span key={`blank-${lineIndex}`}>{pieces}</span>);
      }
    });
    return nodes;
  }, [showMirror, editor.body, inlineMatches, enhance.highlight]);

  const centerCaret = (textarea: HTMLTextAreaElement) => {
    if (!focusSettings.typewriter) return;
    const computed = Number.parseFloat(window.getComputedStyle(textarea).lineHeight);
    const lineHeight = Number.isFinite(computed)
      ? computed
      : focusSettings.fontSize * focusSettings.lineHeight;
    const line = textarea.value.slice(0, textarea.selectionStart).split("\n").length - 1;
    const caretTop = measureCaretTop(textarea, textarea.selectionStart) ?? line * lineHeight;
    textarea.scrollTop = computeTypewriterScrollTop(caretTop, textarea.clientHeight, textarea.scrollHeight);
    syncMirrorScroll();
  };

  /** Track the textarea selection so the 选区改写 bar only appears with an excerpt. */
  const captureSelection = (element: HTMLTextAreaElement) => {
    const { selectionStart, selectionEnd, value } = element;
    if (selectionEnd <= selectionStart) { setSelection(null); return; }
    const text = value.slice(selectionStart, selectionEnd);
    if (!text.trim()) { setSelection(null); return; }
    setSelection({ start: selectionStart, end: selectionEnd, text });
  };

  const openRewrite = (action: RewriteAction) => {
    if (!selection || !selected || editor.readOnly) return;
    if (editor.body.slice(selection.start, selection.end) !== selection.text) {
      setSelection(null);
      setToolError("选中的文字已经变化，请重新选中后再试。");
      return;
    }
    setToolError("");
    setRewriteDialog({ action, selection });
  };

  /** P2-4：把当前选区作为带来源的引用块送进助手工作面（仍需在生成前勾选确认）。 */
  const quoteSelection = () => {
    if (!selection || !selected || editor.readOnly) return;
    if (editor.body.slice(selection.start, selection.end) !== selection.text) {
      setSelection(null);
      setToolError("选中的文字已经变化，请重新选中后再试。");
      return;
    }
    const activeTab = rail.active;
    const target: QuoteTarget = activeTab === "review" || activeTab === "deflavor" || activeTab === "draft"
      ? activeTab
      : "continue";
    quoteTokenRef.current += 1;
    setQuote({
      token: quoteTokenRef.current,
      tab: target,
      text: clipQuote(selection.text),
      source: quoteSourceLabel(selected.order, selected.title, editor.body, selection.start, selection.end),
    });
    setToolError("");
    setSelection(null);
    setNoteComposer(null);
    setNoteNotice("");
    selectRailTab(target);
  };

  /** P2-4：在当前选区上打开批注输入表单。 */
  const openNoteComposer = () => {
    if (!selection || !selected || editor.readOnly) return;
    if (editor.body.slice(selection.start, selection.end) !== selection.text) {
      setSelection(null);
      setToolError("选中的文字已经变化，请重新选中后再试。");
      return;
    }
    setToolError("");
    setNoteNotice("");
    setNoteComposer({ selection, body: "", author: "", error: "", busy: false });
  };

  const submitNote = async () => {
    if (!noteComposer || !selected || editor.readOnly || noteComposer.busy) return;
    const body = noteComposer.body.trim();
    if (!body) {
      setNoteComposer({ ...noteComposer, error: "请填写批注内容。" });
      return;
    }
    const creator = (api as unknown as { createReviewNote?: WorkbenchApi["createReviewNote"] }).createReviewNote;
    if (typeof creator !== "function") {
      setNoteComposer({ ...noteComposer, error: "当前环境不支持保存批注。" });
      return;
    }
    setNoteComposer({ ...noteComposer, busy: true, error: "" });
    try {
      const document = await creator.call(api, project.projectId, {
        chapterId: selected.id,
        author: noteComposer.author.trim(),
        quote: clipQuote(noteComposer.selection.text),
        body,
      });
      const notes: ReviewNote[] = Array.isArray(document?.notes) ? document.notes : [];
      setChapterNotes(notes);
      setNoteComposer(null);
      setSelection(null);
      setNotesError("");
      setActiveNoteId(null);
      setNotesPanelOpen(true);
      setNoteFilter("all");
      setNoteNotice(`批注已保存（本章 ${notes.filter((note) => note.chapterId === selected.id && note.status === "open").length} 条待处理）。`);
    } catch (err) {
      setNoteComposer({ ...noteComposer, busy: false, error: messageOf(err, "批注保存失败。") });
    }
  };

  const toggleNoteStatus = async (note: ReviewNote) => {
    if (editor.readOnly || notesBusy) return;
    const updater = (api as unknown as { updateReviewNote?: WorkbenchApi["updateReviewNote"] }).updateReviewNote;
    if (typeof updater !== "function") { setNotesError("当前环境不支持更新批注。"); return; }
    setNotesBusy(true); setNotesError("");
    try {
      const document = await updater.call(api, project.projectId, note.id, {
        status: note.status === "open" ? "resolved" : "open",
      });
      setChapterNotes(Array.isArray(document?.notes) ? document.notes : []);
    } catch (err) {
      setNotesError(messageOf(err, "批注状态更新失败。"));
    } finally {
      setNotesBusy(false);
    }
  };

  const removeNote = async (noteId: string) => {
    if (editor.readOnly || notesBusy) return;
    const deleter = (api as unknown as { deleteReviewNote?: WorkbenchApi["deleteReviewNote"] }).deleteReviewNote;
    if (typeof deleter !== "function") { setNotesError("当前环境不支持删除批注。"); return; }
    setNotesBusy(true); setNotesError("");
    try {
      const document = await deleter.call(api, project.projectId, noteId);
      setChapterNotes(Array.isArray(document?.notes) ? document.notes : []);
      setConfirmingNoteId(null);
      setActiveNoteId((current) => (current === noteId ? null : current));
    } catch (err) {
      setNotesError(messageOf(err, "批注删除失败。"));
    } finally {
      setNotesBusy(false);
    }
  };

  /** P2-4：在正文里定位批注摘录（摘录已改动时给出提示，不擅自改动正文）。 */
  const locateNote = (note: ReviewNote) => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    const needle = note.quote.trim();
    const offset = locateQuote(editor.body, needle);
    if (offset < 0) {
      setNoteNotice("原文已改动，未能在本章正文中定位这条批注的摘录。");
      return;
    }
    setNoteNotice("");
    textarea.focus();
    textarea.setSelectionRange(offset, offset + needle.length);
    setCaretOffset(offset);
    setSelection({ start: offset, end: offset + needle.length, text: needle });
    const top = measureCaretTop(textarea, offset);
    if (top !== null) textarea.scrollTop = Math.max(0, top - textarea.clientHeight * 0.35);
    syncMirrorScroll();
    setActiveNoteId(note.id);
  };

  /**
   * Apply a text replacement locally: save current text → snapshot → splice
   * through replaceRange → save. Returns true only when the new text is on disk.
   */
  const applyReplacement = async (
    start: number, end: number, expected: string, replacement: string, snapshotReason: string,
  ): Promise<boolean> => {
    if (!selected || navigationBusy || editor.readOnly) return false;
    if (editor.body.slice(start, end) !== expected) {
      setToolError("正文在生成或预览期间发生了变化，本次改动未应用，请重新操作。");
      return false;
    }
    setNavigationBusy(true);
    setToolError("");
    try {
      if (!await editor.save()) {
        setToolError("正文尚未安全保存，本次改动未应用，请先处理上方状态提示。");
        return false;
      }
      await api.createSnapshot(project.projectId, selected.id, snapshotReason);
      await refreshSnapshots(selected.id);
      if (!editor.replaceRange(start, end, replacement)) {
        setToolError("当前编辑器状态不允许替换，请检查上方提示后再试。");
        return false;
      }
      setSelection(null);
      const saved = await editor.save(true);
      if (!saved) {
        setToolError("改动已进入编辑器，但保存失败，请按状态提示保存正文。");
        return false;
      }
      return true;
    } catch {
      setToolError("应用改动失败，请检查本地书库后重试。");
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const undoEditor = () => {
    if (!editor.canUndo || editor.readOnly) return;
    pendingCaretRef.current = "end";
    editor.undo();
  };

  const redoEditor = () => {
    if (!editor.canRedo || editor.readOnly) return;
    pendingCaretRef.current = "end";
    editor.redo();
  };

  // Building ~50 command objects on every keystroke was pure waste: only the
  // open palette consumes them, so the list is built on demand.
  const paletteCommands: CommandItem[] = paletteOpen
    ? (() => {
    const currentIndex = orderedChapters.findIndex((item) => item.id === selectedId);
    const previous = currentIndex > 0 ? orderedChapters[currentIndex - 1] : null;
    const next = currentIndex >= 0 ? orderedChapters[currentIndex + 1] ?? null : null;
    return [
      {
        id: "save", label: "保存正文", detail: "立即把当前章节写入本地书库", shortcut: "Ctrl S",
        disabled: !selected || editor.readOnly, run: () => { void editor.save(); },
      },
      {
        id: "snapshot", label: "创建版本快照", detail: "先保存正文，再记录一个版本节点", shortcut: shortcutHint("snapshot"),
        disabled: !selected || editor.readOnly || snapshotLoading,
        run: () => { void createSnapshot("手动快照"); },
      },
      {
        id: "focus", label: focusMode ? "退出专注写作" : "进入专注写作",
        detail: "隐藏侧栏与工具栏，可调字号、主题与番茄钟", shortcut: shortcutHint("focus"),
        run: () => setFocusMode((value) => !value),
      },
      {
        id: "toggle-highlight", label: enhance.highlight ? "关闭行内高亮浮卡" : "开启行内高亮浮卡",
        detail: "标出正文中的人物与词条，悬停查看设定浮卡", shortcut: shortcutHint("highlight"),
        run: enhanceControls.onToggleHighlight,
      },
      {
        id: "toggle-typewriter", label: focusSettings.typewriter ? "关闭打字机滚动" : "开启打字机滚动",
        detail: "让光标所在行保持编辑区中部", shortcut: shortcutHint("typewriter"),
        run: toggleTypewriter,
      },
      {
        id: "toggle-markdown", label: enhance.markdown ? "关闭 Markdown 即时预览" : "开启 Markdown 即时预览",
        detail: "分屏渲染 Markdown，存储仍是纯文本", shortcut: shortcutHint("markdown"),
        run: enhanceControls.onToggleMarkdown,
      },
      {
        id: "toggle-paragraph", label: enhance.paragraphFocus ? "关闭段落聚焦" : "开启段落聚焦",
        detail: "只突出光标所在段落，淡化其他段落", shortcut: shortcutHint("paragraph"),
        run: enhanceControls.onToggleParagraphFocus,
      },
      {
        id: "toggle-hud", label: enhance.wordHud ? "隐藏字数 HUD" : "显示字数 HUD",
        detail: "显示本章实时字数与日更目标进度", shortcut: shortcutHint("hud"),
        run: enhanceControls.onToggleWordHud,
      },
      {
        id: "prev", label: "上一章", detail: previous ? previous.title : "已经是第一章",
        shortcut: shortcutHint("prevChapter"), disabled: !previous, run: () => { if (previous) void selectChapter(previous.id); },
      },
      {
        id: "next", label: "下一章", detail: next ? next.title : "已经是最后一章",
        shortcut: shortcutHint("nextChapter"), disabled: !next, run: () => { if (next) void selectChapter(next.id); },
      },
      {
        id: "find", label: "查找替换本章", detail: "打开本章查找替换栏", shortcut: "Ctrl F",
        disabled: !selected, run: () => setFindSignal((value) => value + 1),
      },
      {
        id: "search", label: "全文检索", detail: "打开右侧「检索」面板搜索全书、素材与设定", shortcut: "Ctrl K",
        run: () => selectRailTab("materials"),
      },
      {
        id: "bible-characters", label: "打开角色库", detail: "查看角色条目与人物关系图谱",
        run: () => enterPlanning("bible", "characters"),
      },
      {
        id: "bible-terms", label: "打开词条库", detail: "查看世界观与专有名词词条",
        run: () => enterPlanning("bible", "glossary"),
      },
      { id: "memo", label: "打开备忘录", detail: "记录灵感与伏笔提醒", run: () => enterPlanning("memo") },
      { id: "outline", label: "打开大纲与章卡", detail: "规划分卷、章节与细纲", run: () => enterPlanning("outline") },
      {
        id: "check", label: "合规检查", detail: "检查风险词、标点与段落", disabled: !selected,
        run: () => openCompliance("check"),
      },
      {
        id: "format", label: "智能排版", detail: "先预览再应用到正文", disabled: !selected,
        run: () => openCompliance("format"),
      },
      {
        id: "today", label: todayOpen ? "回到正文" : "打开今日页",
        detail: todayOpen ? "继续写当前章节" : "今日进度、下一步建议与待处理", shortcut: shortcutHint("today"),
        run: () => setTodayOpen((value) => !value),
      },
      { id: "stats", label: "写作统计", detail: "查看字数与写作节奏", run: () => setStatsOpen(true) },
      { id: "export", label: "导出作品", detail: "TXT / DOCX / EPUB / Markdown", run: () => setExportOpen(true) },
      {
        id: "tools", label: "复盘与质检", detail: "摘要、伏笔、记忆、一致性、对比、审稿、章节体检与风格档案",
        run: () => { setToolsInitialTool(undefined); setToolsLeftSnapshot(null); setToolsOpen(true); },
      },
      // P2-3：命令面板覆盖全部工具与面板动作（A 组助手工作面 / B 组复盘与质检 / 外观）。
      ...RAIL_TOOLS.map((key) => ({
        id: `rail-${key}`, label: `助手 · ${toolLabel(key)}`, detail: toolDetail(key),
        run: () => selectRailTab(key as RailTab),
      })),
      ...DIALOG_TOOLS.map((key) => ({
        id: `tool-${key}`, label: `复盘与质检 · ${toolLabel(key)}`, detail: toolDetail(key),
        run: () => openToolsAt(key),
      })),
      {
        id: "window-review", label: "窗口 · 在新窗口打开复盘与质检",
        detail: "把本章批注、一致性检查与待确认任务拆到独立窗口（只读快照）",
        run: () => openDetachedReview(),
      },
      {
        id: "window-assistant", label: "窗口 · 在新窗口打开 AI 任务",
        detail: "把待确认的候选、恢复版本、冲突与记忆拆到独立窗口（只读快照）",
        run: () => openDetachedAssistant(),
      },
      {
        id: "library-tree", label: "资料 · 打开资料对象树",
        detail: "设定 / 角色 / 词条 / 大纲 / 备忘录 / 记录 / 资料 / 资产 与统一检索",
        run: () => openLibraryTree(),
      },
      {
        id: "appearance", label: "外观与快捷键", detail: "主题 · 密度 · 字号 · 快捷键自定义",
        run: () => setAppearanceOpen(true),
      },
      ...APP_THEMES.map((theme) => ({
        id: `theme-${theme.key}`, label: `主题 · ${theme.label}`,
        detail: theme.key === "paper" ? "恢复默认纸张主题" : `切换到${theme.label}主题（${theme.detail}）`,
        hint: getAppearance().theme === theme.key ? "当前" : "",
        run: () => setAppearance({ theme: theme.key }),
      })),
      ...DENSITIES.map((item) => ({
        id: `density-${item.key}`, label: `界面密度 · ${item.label}`, detail: item.detail,
        hint: getAppearance().density === item.key ? "当前" : "",
        run: () => setAppearance({ density: item.key }),
      })),
      ...UI_SCALES.map((item) => ({
        id: `ui-scale-${item.key}`, label: `界面字号 · ${item.label}`, detail: item.detail,
        hint: getAppearance().uiScale === item.key ? "当前" : "",
        run: () => setAppearance({ uiScale: item.key }),
      })),
      {
        id: "exit-library", label: "返回作品库", detail: "回到一级页面选择其他作品",
        disabled: !onExitLibrary, run: () => onExitLibrary?.(),
      },
    ];
  })()
    : EMPTY_COMMANDS;


  // Stable identity keeps the memoised right rail from re-rendering on every
  // unrelated keystroke.
  const pendingTasks = useMemo(() => ({
    candidates: candidates.filter((item) => item.candidate.status === "pending").length,
    recovery: editor.recoveryCount,
    conflicts: editor.status === "conflict" ? 1 : 0,
    memoryPending,
    onOpenMemory: () => openToolsAt("memory"),
  }), [candidates, editor.recoveryCount, editor.status, memoryPending, openToolsAt]);

  const focusPalette = focusThemeColors(focusSettings.theme);

  return <div className={`workbench-shell h-screen overflow-hidden bg-canvas text-ink ${focusMode ? "is-focus-mode" : ""}`}>
    <header className="app-header workbench-header">
      <div className="header-left">
        <ProjectSwitcher project={project} projects={projects}
          onSwitchProject={onSwitchProject}
          onOpenOther={onOpenProject ? openOtherWork : undefined}
          onRenameProject={onRenameProject}
          onExitLibrary={onExitLibrary} />
        <span className="header-divider" />
        <span className="header-crumb" title={selected ? `${selected.volume} · 第 ${selected.order} 章 ${selected.title}` : undefined}>
          <span className="header-crumb-current">{selected ? selected.title : "未选择章节"}</span>
        </span>
      </div>
      <div className="header-center">
        <span className={`header-save ${headerWarning ? "is-warning" : ""}`}
          title={editorPersistenceLabel(editor.status)}>
          <span className="header-save-dot" aria-hidden="true" />
          <span className="header-save-text">{headerSaveLabel(editor.status, liveWords !== savedWordCount)}</span>
        </span>
      </div>
      <div className="header-right">
        <button type="button" className="header-today-button" aria-pressed={todayOpen}
          title="今日 · 开工落点与收工总结" onClick={() => setTodayOpen((value) => !value)}>
          今日
        </button>
        <button type="button" className="icon-button header-focus-button" aria-pressed={focusMode}
          aria-label={focusMode ? "退出专注写作" : "专注写作"} title="专注写作（Ctrl+Shift+F）"
          onClick={() => setFocusMode((value) => !value)}>
          <Icon name={focusMode ? "minimize" : "maximize"} />
        </button>
        <WorkbenchViewMenu focusMode={focusMode} onToggleFocus={() => setFocusMode((value) => !value)}
          onOpenStats={() => setStatsOpen(true)}
          onOpenCompliance={(tab) => openCompliance(tab)}
          onOpenExport={() => setExportOpen(true)}
          onOpenTool={openToolsAt}
          enhancements={enhanceControls} focusSettings={focusSettings}
          onFocusSettingsChange={updateFocusSettings}
          onOpenAppearanceSettings={() => setAppearanceOpen(true)} />
        {accountMenu}
        <button type="button" className="save-button header-save-body" disabled={!selected || editor.readOnly}
          onClick={() => void editor.save()}><Icon name="save" />{editor.status === "saving" ? "保存中" : "保存正文"}
          <kbd>Ctrl S</kbd></button>
        <button type="button" className="header-act header-act-primary header-wrapup" disabled={wrapupBusy}
          onClick={() => void openWrapUp()}>{wrapupBusy ? "保存中…" : "收工"}</button>
        <button type="button" className="icon-button ml-1" aria-label={rightOpen ? "收起右侧状态栏" : "展开右侧状态栏"}
          aria-expanded={rightOpen} aria-controls="chapter-status" onClick={() => setRightOpen((open) => !open)}>
          <Icon name="panel" /></button>
      </div>
    </header>
    {focusMode && <FocusModeControls settings={focusSettings} onChange={updateFocusSettings}
      onExit={() => setFocusMode(false)} />}
    <div className={`workbench-grid ${rightOpen ? "" : "status-collapsed"} ${leftCollapsed ? "left-collapsed" : ""} ${!leftCollapsed && leftMode === "planning" ? "left-planning" : ""} ${focusMode ? "focus-grid" : ""} ${railDragging ? "is-resizing" : ""}`}
      style={{ "--rail-width": `${rail.width}px` } as React.CSSProperties}>
      <div className={`workbench-left ${leftCollapsed ? "is-collapsed" : ""}`}>
        {leftCollapsed ? (
          <WorkbenchLeftRail
            onExpand={() => setLeftCollapsed(false)}
            onOpenChapters={() => setLeftCollapsed(false)}
            onOpenMemo={() => setMemoOpen(true)}
            onOpenBible={() => openBible("all")}
            onOpenOutline={() => setOutlineOpen(true)}
            onOpenEmergence={() => setEmergenceOpen(true)} />
        ) : (
          <ChapterSidebar projectName={project.name} chapters={chapters} volumes={volumes} selectedId={selectedId}
            busy={navigationBusy} readOnly={readOnly} error={actionError}
            mode={leftMode} onModeChange={changeLeftMode}
            onSelect={selectChapter}
            onCreate={async (title, volume) => {
              const created = await createChapter(title, volume);
              // Creating the first chapter from the empty-library Today page must
              // land in the editor instead of leaving the user on the digest.
              if (created) {
                setTodayOpen(false);
                setTodayJustWrappedUp(false);
              }
              return created;
            }}
            onRename={renameChapter} onDelete={deleteChapter}
            onToggleStatus={toggleChapterStatus}
            onCreateVolume={createVolume} onRenameVolume={renameVolume}
            onDeleteVolume={deleteVolume} onReorderVolumes={reorderVolumes}
            onMoveChapter={moveChapter}
            onCollapse={() => setLeftCollapsed(true)}
            topActions={<WorkbenchToolsPanel
              onOpenMemo={() => enterPlanning("memo")}
              onOpenBible={(view) => enterPlanning("bible", view ?? "all")}
              onOpenOutline={() => enterPlanning("outline")}
              onOpenEmergence={() => setEmergenceOpen(true)}
              activeTool={leftMode === "planning" && planningTool !== "tree" ? planningTool : null}
              memoPreview={memoPreview} />}
            chaptersHidden={leftMode === "planning"}
            dock={<>
              <LibraryTreePanel
                active={leftMode === "planning" && planningTool === "tree"}
                projectId={project.projectId} api={api}
                onOpenBible={(view) => enterPlanning("bible", view)}
                onOpenOutline={() => enterPlanning("outline")}
                onOpenMemo={() => enterPlanning("memo")}
                onOpenTool={openToolsAt}
                onOpenRail={() => selectRailTab("materials")}
                onOpenSearchResult={openLibrarySearchResult}
                onOpenModule={onOpenModule}
                onClose={() => setLeftMode("chapters")} />
              <MemoPanel open={leftMode === "planning" || memoOpen}
                docked={leftMode === "planning" && !memoOpen}
                dockHidden={leftMode === "planning" && planningTool !== "memo"}
                onBackToTree={() => setPlanningTool("tree")}
                onExpand={() => setMemoOpen(true)}
                onClose={() => { if (memoOpen) setMemoOpen(false); else setLeftMode("chapters"); }}
                project={project} api={api} readOnly={readOnly}
                onSaved={(content) => setMemoPreview(content)} />
              {RELEASE_SCOPE.bible && (
                <BiblePanel open={leftMode === "planning" || bibleOpen}
                  docked={leftMode === "planning" && !bibleOpen}
                  dockHidden={leftMode === "planning" && planningTool !== "bible"}
                  onBackToTree={() => setPlanningTool("tree")}
                  onExpand={() => openBible(bibleView)}
                  onClose={() => { if (bibleOpen) setBibleOpen(false); else setLeftMode("chapters"); }}
                  project={project} api={api} readOnly={readOnly} initialView={bibleView} />
              )}
              {RELEASE_SCOPE.outline && (
                <OutlinePanel open={leftMode === "planning" || outlineOpen}
                  docked={leftMode === "planning" && !outlineOpen}
                  dockHidden={leftMode === "planning" && planningTool !== "outline"}
                  onBackToTree={() => setPlanningTool("tree")}
                  onExpand={() => setOutlineOpen(true)}
                  onClose={() => { if (outlineOpen) setOutlineOpen(false); else setLeftMode("chapters"); }}
                  project={project} api={api} chapters={chapters} readOnly={readOnly} />
              )}
            </>} />
        )}
      </div>
      <main className={`editor-column ${splitOpen && !todayOpen ? "is-split" : ""}`} aria-label="写作区"
        style={focusMode ? { background: focusPalette.background, color: focusPalette.color } : undefined}>
        <a className="skip-link" href="#manuscript-editor" onClick={(event) => {
          event.preventDefault();
          textareaRef.current?.focus();
        }}>跳到正文</a>
        <ChapterTabs
          openTabs={openTabs
            .map((id) => chapters.find((item) => item.id === id))
            .filter((item): item is NonNullable<typeof item> => Boolean(item))}
          activeId={selectedId} todayOpen={todayOpen} splitOpen={splitOpen}
          onSelectTab={(chapterId) => { setTodayOpen(false); void selectChapter(chapterId); }}
          onSelectToday={() => setTodayOpen(true)}
          onCloseTab={(chapterId) => setOpenTabs((prev) => prev.filter((id) => id !== chapterId))}
          onToggleSplit={() => setSplitOpen((value) => !value)} />
        <AssistantActionBar tabs={rail.tabs} active={rail.active} open={rightOpen}
          onSelect={selectRailTab}
          menu={<WorkbenchMoreMenu
            status={editor.status} recoveryCount={editor.recoveryCount}
            recoveryChapters={recoveryChapterCount} recoveryBody={editor.recoveryBody}
            onAdoptRecovery={() => void adoptRecovery()}
            snapshots={snapshots} snapshotLoading={snapshotLoading} snapshotError={snapshotError}
            rollbackDisabled={rollbackDisabled} readOnly={editor.readOnly}
            onCreateSnapshot={createSnapshot} onRollbackSnapshot={(id) => void rollbackSnapshot(id)}
            onRenameSnapshot={(id, name) => void renameSnapshot(id, name)}
            onCompareSnapshot={compareSnapshotFromPanel}
            chapterId={selectedId ?? ""} chapterBody={editor.body}
            candidates={candidates} candidateLoading={candidateLoading} candidateError={candidateError}
            candidateBusy={candidateBusy} candidateAdoptDisabled={rollbackDisabled}
            candidateBaselineFor={(id) => adoptionBases.current[id] ?? null}
            onCreateCandidate={createCandidate}
            onAdoptCandidate={(id, mode) => void adoptCandidate(id, mode)}
            onDismissCandidate={(id) => void dismissCandidate(id)}
            onRollbackCandidate={(id) => void rollbackCandidate(id)}
            backupStatus={backupStatus}
            onOpenArchive={() => setArchiveOpen(true)}
            onOpenExport={() => setExportOpen(true)}
            onOpenBackup={() => setBackupOpen(true)}
            onOpenCloudSync={() => setCloudSyncOpen(true)} />} />
        {undoNotice && (
          <div className="undo-toast" role="status">
            <span>{undoNotice.message}</span>
            <button type="button" className="undo-toast-action" disabled={undoBusy}
              onClick={() => void undoLastAction()}>{undoBusy ? "恢复中…" : "撤销"}</button>
            <button type="button" className="selection-bar-close" aria-label="关闭撤销提示"
              disabled={undoBusy} onClick={clearUndoEntry}>×</button>
          </div>
        )}
        {splitOpen && !todayOpen && (
          <SplitReference api={api} projectId={project.projectId} chapters={chapters}
            excludeChapterId={selectedId} onClose={() => setSplitOpen(false)} />
        )}
        {/* P1-1：今日页打开时编辑器让位；状态保留在 hook，回到写作即恢复。 */}
        {todayOpen ? null : selected ? <>
          <EditorToolbar body={editor.body} readOnly={editor.readOnly}
            canUndo={editor.canUndo} canRedo={editor.canRedo}
            textareaRef={textareaRef} openSearchToken={findSignal}
            searchPreset={findPreset} onSearchPresetConsumed={() => setFindPreset("")}
            onUndo={undoEditor} onRedo={redoEditor}
            onReplaceRange={(start, end, text) => editor.replaceRange(start, end, text)}
            onSelectionChange={(next) => {
              if (!next) { setSelection(null); return; }
              if (editor.body.slice(next.start, next.end) !== next.text) return;
              setSelection(next);
            }}
            onCaretRequest={(position) => { pendingCaretRef.current = position; }}
            onOpenBible={(view) => enterPlanning("bible", view)}
            onOpenMemo={() => enterPlanning("memo")}
            onOpenFormat={() => openCompliance("format")}
            onOpenCheck={() => openCompliance("check")}
            onOpenExport={() => setExportOpen(true)}
            enhancements={enhanceControls} />
          <div className="editor-heading"><p className="eyebrow">{selected.volume} · 第 {selected.order} 章</p>
            <h1>{selected.title}</h1><span className="title-rule" />
            <span className="title-wordcount"><strong>{editor.wordCount.toLocaleString("zh-CN")}</strong>字
              {["pending", "dirty", "saving"].includes(editor.status) && <em>· 保存后更新</em>}</span>
            <div className="editor-heading-meta">
              <span className={`editor-status-chip ${editor.readOnly || navigationBusy ? "is-disabled" : ""}`}
                title={CHAPTER_STATUS_HINTS[selected.status]}>
                <span className="chapter-status-dot" data-status={selected.status} aria-hidden="true" />
                <select className="editor-status-select" aria-label="章节状态" value={selected.status}
                  disabled={editor.readOnly || navigationBusy}
                  onChange={(event) => {
                    const next = event.target.value as ChapterStatus;
                    if (next !== selected.status) void toggleChapterStatus(selected.id, next);
                  }}>
                  {CHAPTER_STATUSES.map((item) => <option key={item} value={item}>{item}</option>)}
                </select>
              </span>
              <button type="button" className="annotation-toggle" aria-expanded={notesPanelOpen}
                onClick={() => setNotesPanelOpen((value) => !value)}>
                本章批注 <strong>{openChapterNotes.length}</strong>
                {chapterNotesForChapter.length > openChapterNotes.length
                  ? <span> / {chapterNotesForChapter.length}</span> : null}
              </button>
              <span className="ai-scope-note" title={AI_SCOPE_NOTE}>{aiScopeLine()}</span>
            </div>
          </div>
          <EditorNotice status={editor.status} message={editor.message} title={editor.title}
            busy={navigationBusy}
            onRetry={editor.retry} onAdoptRecovery={() => void adoptRecovery()}
            onDisposeRecovery={editor.status === "recovery-invalid" ? () => void disposeInvalidRecovery() : undefined}
            onResolveConflict={(choice) => void resolveConflict(choice)}
            onOpenArchive={() => setArchiveOpen(true)} />
          {noteNotice && (
            <p className="annotation-notice" role="status">
              {noteNotice}
              <button type="button" className="selection-bar-close" aria-label="关闭批注提示"
                onClick={() => setNoteNotice("")}>×</button>
            </p>
          )}
          {detachedNotice && (
            <p className="annotation-notice detached-notice" role="alert">
              {detachedNotice}
              <button type="button" className="selection-bar-close" aria-label="关闭窗口提示"
                onClick={() => setDetachedNotice("")}>×</button>
            </p>
          )}
          {notesPanelOpen && (
            <section className="annotation-panel" aria-label="本章批注列表">
              <header className="annotation-panel-head">
                <strong>本章批注</strong>
                <span className="annotation-panel-count">
                  {openChapterNotes.length} 待处理 / 共 {chapterNotesForChapter.length} 条
                </span>
                <button type="button" className="annotation-detach" aria-label="在新窗口打开复盘与质检"
                  title="把本章批注、一致性检查与待确认任务拆到独立窗口（只读快照）"
                  onClick={openDetachedReview}>
                  <Icon name="popout" className="h-3.5 w-3.5" />在新窗口打开
                </button>
                <div className="annotation-filter" role="group" aria-label="批注筛选">
                  {NOTE_FILTERS.map((item) => (
                    <button key={item.value} type="button" className="annotation-filter-chip"
                      aria-pressed={noteFilter === item.value}
                      onClick={() => setNoteFilter(item.value)}>{item.label}</button>
                  ))}
                </div>
                <button type="button" className="selection-bar-close" aria-label="关闭批注列表"
                  onClick={() => setNotesPanelOpen(false)}>×</button>
              </header>
              {notesError && <p className="annotation-error" role="alert">{notesError}</p>}
              {visibleChapterNotes.length === 0 ? (
                <p className="annotation-empty">
                  {chapterNotesForChapter.length === 0
                    ? "本章还没有批注。选中正文后点「添加批注」，即可在段落边缘留下标记。"
                    : "当前筛选下没有批注。"}
                </p>
              ) : (
                <ul className="annotation-list">
                  {visibleChapterNotes.map((note) => (
                    <li key={note.id}
                      className={`annotation-item${note.status === "resolved" ? " is-resolved" : ""}${activeNoteId === note.id ? " is-active" : ""}`}>
                      {note.quote && <blockquote>“{quotePreview(note.quote, 60)}”</blockquote>}
                      <p>{note.body}</p>
                      <footer>
                        <span>{note.author || "未署名"} · {note.status === "open" ? "待处理" : "已解决"}</span>
                        <div className="annotation-item-actions">
                          {note.quote && (
                            <button type="button" className="link-button" onClick={() => locateNote(note)}>定位</button>
                          )}
                          <button type="button" className="link-button" disabled={editor.readOnly || notesBusy}
                            onClick={() => void toggleNoteStatus(note)}>
                            {note.status === "open" ? "标记已解决" : "重新打开"}
                          </button>
                          {confirmingNoteId === note.id ? (
                            <>
                              <button type="button" className="danger-button" disabled={editor.readOnly || notesBusy}
                                onClick={() => void removeNote(note.id)}>确认删除</button>
                              <button type="button" className="link-button" onClick={() => setConfirmingNoteId(null)}>取消</button>
                            </>
                          ) : (
                            <button type="button" className="link-button" disabled={editor.readOnly || notesBusy}
                              onClick={() => setConfirmingNoteId(note.id)}>删除</button>
                          )}
                        </div>
                      </footer>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
          {selection && !editor.readOnly && !noteComposer && (
            <div className="selection-bar" role="toolbar" aria-label="选区改写">
              <span className="selection-bar-count">已选中 {selection.text.length} 字</span>
              {SELECTION_ACTIONS.map((item) => (
                <button key={item.key} type="button" className="selection-bar-action"
                  onClick={() => openRewrite(item.key)}>{item.label}</button>
              ))}
              <button type="button" className="selection-bar-action" onClick={quoteSelection}>引用给助手</button>
              <button type="button" className="selection-bar-action" onClick={openNoteComposer}>添加批注</button>
              <button type="button" className="selection-bar-close" aria-label="取消选区"
                onClick={() => setSelection(null)}>×</button>
            </div>
          )}
          {noteComposer && !editor.readOnly && (
            <form className="annotation-composer" aria-label="添加批注"
              onSubmit={(event) => { event.preventDefault(); void submitNote(); }}>
              <p className="annotation-composer-quote">
                “{quotePreview(noteComposer.selection.text, 120)}”
                <span>{paragraphRangeText(editor.body, noteComposer.selection.start, noteComposer.selection.end)}</span>
              </p>
              <textarea aria-label="批注内容" placeholder="写下对这一段的批注…" value={noteComposer.body}
                maxLength={NOTE_BODY_MAX_CHARS} disabled={noteComposer.busy}
                onChange={(event) => setNoteComposer({ ...noteComposer, body: event.target.value, error: "" })} />
              <input aria-label="批注审稿人" placeholder="审稿人（可选），如：编辑 / 书友甲" value={noteComposer.author}
                maxLength={80} disabled={noteComposer.busy}
                onChange={(event) => setNoteComposer({ ...noteComposer, author: event.target.value })} />
              {noteComposer.error && <p className="annotation-error" role="alert">{noteComposer.error}</p>}
              <div className="annotation-composer-actions">
                <button type="submit" className="primary-button"
                  disabled={noteComposer.busy || !noteComposer.body.trim()}>
                  {noteComposer.busy ? "保存中…" : "保存批注"}
                </button>
                <button type="button" className="secondary-button" disabled={noteComposer.busy}
                  onClick={() => setNoteComposer(null)}>取消</button>
              </div>
            </form>
          )}
          {toolError && (
            <p className="editor-tool-error" role="alert">
              {toolError}
              <button type="button" className="selection-bar-close" aria-label="关闭提示"
                onClick={() => setToolError("")}>×</button>
            </p>
          )}
          <div className="editor-scroll">
            <div className={`editor-stage ${enhance.markdown ? "is-markdown-split" : ""} ${enhance.paragraphFocus ? "is-paragraph-focus" : ""}`}>
              <div className="editor-pane">
                <textarea ref={textareaRef} id="manuscript-editor"
                  aria-label="章节正文" aria-describedby="editor-status-hint"
                  aria-keyshortcuts="Control+S Control+F Alt+ArrowUp Alt+ArrowDown" value={editor.body}
                  style={focusMode ? {
                    fontSize: `${focusSettings.fontSize}px`, lineHeight: focusSettings.lineHeight,
                    background: "transparent", color: focusPalette.color,
                  } : undefined}
                  readOnly={editor.readOnly}
                  onChange={(event) => {
                    editor.changeBody(event.target.value);
                    setCaretOffset(event.currentTarget.selectionStart);
                    centerCaret(event.currentTarget);
                  }}
                  onKeyDown={(event) => {
                    const modifier = event.ctrlKey || event.metaKey;
                    if (!modifier || editor.readOnly) return;
                    const key = event.key.toLowerCase();
                    if (key === "z") {
                      event.preventDefault();
                      if (event.shiftKey) redoEditor(); else undoEditor();
                    } else if (key === "y") {
                      event.preventDefault();
                      redoEditor();
                    } else if (key === "f") {
                      event.preventDefault();
                      setFindSignal((value) => value + 1);
                    }
                  }}
                  onSelect={(event) => {
                    setCaretOffset(event.currentTarget.selectionStart);
                    captureSelection(event.currentTarget);
                    centerCaret(event.currentTarget);
                  }}
                  onMouseUp={(event) => {
                    setCaretOffset(event.currentTarget.selectionStart);
                    captureSelection(event.currentTarget);
                    centerCaret(event.currentTarget);
                  }}
                  onKeyUp={(event) => {
                    setCaretOffset(event.currentTarget.selectionStart);
                    captureSelection(event.currentTarget);
                    centerCaret(event.currentTarget);
                  }}
                  onScroll={syncMirrorScroll}
                  onCompositionStart={editor.startComposition}
                  onCompositionEnd={(event) => editor.endComposition(event.currentTarget.value)}
                  onBlur={() => void editor.save()} placeholder={editor.status === "loading" ? "正在读取正文…" : "从这里开始，写下这一幕……"}
                  className="manuscript-editor" />
                {showMirror && (
                  <div className="editor-mirror" aria-hidden="true"
                    onMouseOver={onMirrorMouseOver} onMouseOut={onMirrorMouseOut} onClick={onMirrorClick}>
                    <div ref={mirrorInnerRef} className="manuscript-editor editor-mirror-inner"
                      style={focusMode ? {
                        fontSize: `${focusSettings.fontSize}px`, lineHeight: focusSettings.lineHeight,
                      } : undefined}>
                      {mirrorContent}
                      {enhance.paragraphFocus && focusBox && (
                        <>
                          <span className="editor-focus-mask is-top" aria-hidden="true"
                            style={{ top: 0, height: `${focusBox.top}px`, background: focusPalette.background }} />
                          <span className="editor-focus-mask is-bottom" aria-hidden="true"
                            style={{ top: `${focusBox.bottom}px`, bottom: 0, background: focusPalette.background }} />
                        </>
                      )}
                    </div>
                  </div>
                )}
                {annotationDots.length > 0 && (
                  <div ref={annotationDotsRef} className="annotation-dots" aria-label="正文批注标记">
                    {annotationDots.map((dot) => {
                      const note = chapterNotesForChapter.find((item) => item.id === dot.noteId);
                      return (
                        <button key={dot.noteId} type="button"
                          className={`annotation-dot${activeNoteId === dot.noteId ? " is-active" : ""}`}
                          style={{ top: dot.top, left: dot.left }}
                          aria-label={`批注：${quotePreview(note?.quote ?? "", 20)}`}
                          title={note ? `${note.author || "未署名"}：${quotePreview(note.body, 60)}` : "批注"}
                          onClick={() => { setActiveNoteId(dot.noteId); setNotesPanelOpen(true); }} />
                      );
                    })}
                  </div>
                )}
              </div>
              {enhance.markdown && (
                <MarkdownPreviewPane source={editor.body}
                  onClose={() => updateEnhance({ markdown: false })} />
              )}
            </div>
          </div>
          {enhance.wordHud && (
            <EditorWordHud api={api} projectId={project.projectId} body={editor.body}
              savedWordCount={editor.wordCount}
              savedToken={editor.lastSavedAt ? editor.lastSavedAt.getTime() : 0}
              onOpenStats={() => setStatsOpen(true)}
              onClose={() => updateEnhance({ wordHud: false })} />
          )}
          {termCard && (
            <aside className="editor-term-card" role="tooltip" aria-label="设定浮卡"
              style={{ left: termCard.left, top: termCard.top }}
              onMouseEnter={clearTermHideTimer} onMouseLeave={scheduleTermHide}>
              <header className="editor-term-head">
                <strong>{termCard.term.entry.name}</strong>
                <span className={`editor-term-kind is-${termCard.term.kind}`}>
                  {termKindLabel(termCard.term.entry.type)}
                </span>
              </header>
              {termCard.term.entry.aliases?.length > 0 && (
                <p className="editor-term-aliases">别名：{termCard.term.entry.aliases.join("、")}</p>
              )}
              {Object.entries(termCard.term.entry.fields ?? {}).slice(0, 3).map(([label, value]) => (
                String(value).trim()
                  ? <p key={label} className="editor-term-field"><span>{label}</span>{String(value)}</p>
                  : null
              ))}
              {termCard.term.entry.body && (
                <p className="editor-term-body">
                  {termCard.term.entry.body.length > 110
                    ? `${termCard.term.entry.body.slice(0, TERM_BODY_CLIP_CHARS)}…`
                    : termCard.term.entry.body}
                </p>
              )}
              <div className="editor-term-actions">
                <button type="button" className="secondary-button"
                  onClick={() => {
                    const kind = termCard.term.kind;
                    setTermCard(null);
                    enterPlanning("bible", kind === "character" ? "characters" : "glossary");
                  }}>
                  打开{termCard.term.kind === "character" ? "角色库" : "词条库"}
                </button>
              </div>
            </aside>
          )}
        </> : <EmptyCatalog loading={catalogLoading} />}
        {todayOpen && (
          <TodayPanel project={project} api={api} chapters={chapters} selectedId={selectedId}
            savedToken={editor.lastSavedAt ? editor.lastSavedAt.getTime() : 0}
            pendingCandidates={candidates.filter((item) => item.candidate.status === "pending").length}
            recoveryCount={editor.recoveryCount} recoveryChapters={recoveryChapterCount}
            backupStatus={backupStatus} readOnly={readOnly}
            justWrappedUp={todayJustWrappedUp}
            onOpenChapter={(chapterId) => { setTodayOpen(false); setTodayJustWrappedUp(false); void selectChapter(chapterId); }}
            onOpenPlanning={(tool) => enterPlanning(tool)}
            onOpenStats={() => setStatsOpen(true)}
            onOpenBackup={RELEASE_SCOPE.backups ? () => setBackupOpen(true) : undefined}
            onStartWriting={() => { setTodayOpen(false); setTodayJustWrappedUp(false); }} />
        )}
      </main>
      <div id="chapter-status"><StatusSidebar
        readOnly={editor.readOnly}
        project={project} api={api} chapter={selected ?? null}
        railTabs={rail.tabs} railTab={rail.active}
        quote={quote} onClearQuote={clearQuote}
        onOpenAssistantDetached={openDetachedAssistant}
        railDragging={railDragging} onRailResizeStart={onRailResizeStart}
        volumes={volumes}
        onLocateSearch={handleLocateSearch}
        pendingTasks={pendingTasks}
        onClose={closeStatusSidebar} /></div>
    </div>
    <WorkbenchStatusBar api={api} project={project} chapter={selected ?? null}
      liveWords={liveWords} savedWordCount={savedWordCount}
      status={editor.status} message={editor.message} lastSavedAt={editor.lastSavedAt}
      readOnly={editor.readOnly} readOnlyReasons={readOnlyReasons}
      savedToken={editor.lastSavedAt ? editor.lastSavedAt.getTime() : 0}
      backupStatus={backupStatus}
      pendingCandidates={candidates.filter((item) => item.candidate.status === "pending").length}
      recoveryCount={editor.recoveryCount} recoveryChapters={recoveryChapterCount}
      onOpenStats={() => setStatsOpen(true)}
      onOpenBackup={RELEASE_SCOPE.backups ? () => setBackupOpen(true) : undefined}
      onRetry={editor.retry}
      onDisposeRecovery={editor.status === "recovery-invalid" ? handleDisposeRecovery : undefined} />
    <ExportDialog open={exportOpen} onClose={() => setExportOpen(false)} project={project} chapters={chapters}
      defaultChapterId={selectedId} api={api} selectDirectory={onSelectDirectory} />
    <WritingStatsDialog open={statsOpen} onClose={() => setStatsOpen(false)} project={project} api={api}
      chapters={chapters} readOnly={readOnly} />
    <BackupDialog open={backupOpen} onClose={() => setBackupOpen(false)} project={project} api={api}
      selectDirectory={onSelectDirectory} prepareBackup={saveBeforeExternalAction}
      onBackupCreated={() => void refreshBackupStatus()}
      onOpenRestored={onOpenProject ? openRestoredProject : undefined} />
    <CloudSyncDialog open={cloudSyncOpen} onClose={() => setCloudSyncOpen(false)}
      project={project} api={api} selectDirectory={onSelectDirectory}
      prepareBackup={saveBeforeExternalAction} readOnly={readOnly}
      onOpenRestored={onOpenProject ? openRestoredProject : undefined} />
    <ArchivePanel open={archiveOpen} onClose={() => setArchiveOpen(false)} project={project} api={api}
      focusChapterId={selectedId} />
    <EmergencePanel open={emergenceOpen} onClose={() => setEmergenceOpen(false)}
      project={project} api={api} chapters={chapters} initialChapterId={selectedId}
      readOnly={readOnly}
      onCandidateCreated={(chapterId) => {
        if (chapterId === selectedId) void refreshCandidates(chapterId);
      }} />
    <S1ToolsPanel open={toolsOpen} onClose={closeTools} project={project} api={api}
      chapter={selected} snapshots={snapshots} readOnly={readOnly}
      initialTool={toolsInitialTool} initialLeftSnapshotId={toolsLeftSnapshot ?? undefined} />
    <WrapUpDialog open={wrapupOpen} onClose={() => setWrapupOpen(false)}
      onDone={() => { setWrapupOpen(false); setTodayJustWrappedUp(true); setTodayOpen(true); }}
      chapterTitle={selected?.title ?? null} chapterWords={editor.wordCount}
      chapterStatus={selected?.status ?? null}
      lastSavedAt={editor.lastSavedAt}
      recoveryChapters={recoveryChapterCount} snapshots={snapshots}
      statusBusy={navigationBusy}
      onChangeStatus={(status) => selected
        ? toggleChapterStatus(selected.id, status)
        : Promise.resolve(false)}
      readOnly={editor.readOnly} note={wrapupNote} />
    {selected && rewriteDialog && (
      <SelectionRewriteDialog projectId={project.projectId} chapter={selected} api={api}
        readOnly={editor.readOnly} initialAction={rewriteDialog.action} selection={rewriteDialog.selection}
        onClose={() => setRewriteDialog(null)}
        onApply={(target, replacement) => applyReplacement(
          target.start, target.end, target.text, replacement, "AI 选区改写前",
        )} />
    )}
    {selected && complianceOpen && (
      <ComplianceDialog projectId={project.projectId} chapter={selected} api={api}
        body={editor.body} readOnly={editor.readOnly} initialTab={complianceTab}
        onClose={() => setComplianceOpen(false)}
        onApplyFormat={(formatted) => applyReplacement(
          0, editor.body.length, editor.body, formatted, "一键排版前",
        )} />
    )}
    {!focusMode && <ShortcutHelp />}
    <AppearanceDialog open={appearanceOpen} onClose={() => setAppearanceOpen(false)} />
    <CommandPalette open={paletteOpen} commands={paletteCommands}
      onClose={() => setPaletteOpen(false)} />
  </div>;
}

function EmptyCatalog({ loading }: { loading: boolean }) {
  return <div className="empty-catalog"><span><Icon name="book" /></span>
    <h1>{loading ? "正在整理章节…" : "故事，从第一章开始"}</h1>
    {!loading && <p>选择左侧「新建章节」，为这部作品落下第一笔。</p>}</div>;
}

/** 顶栏中段的轻量保存态：一个点 + 四个字以内，详细文案与动作在底部状态栏。 */
function headerSaveLabel(status: SaveStatus, dirty: boolean): string {
  if (status === "loading") return "读取正文…";
  if (status === "saving") return "保存中…";
  if (status === "offline") return "离线 · 未落盘";
  if (status === "error") return "保存失败";
  if (status === "conflict") return "版本冲突";
  if (status === "recovery" || status === "recovery-invalid") return "待恢复 · 只读";
  if (status === "readonly") return "只读保护";
  if (dirty || !["clean", "saved"].includes(status)) return "有未保存改动";
  return "已保存";
}

const TERM_KIND_LABELS: Record<SettingEntry["type"], string> = {
  worldview: "世界观",
  storyline: "故事线",
  ending: "结局",
  character: "人物",
  relationship: "关系",
  timeline: "时间线",
  rule: "规则",
};

function termKindLabel(type: SettingEntry["type"]): string {
  return TERM_KIND_LABELS[type] ?? "词条";
}

