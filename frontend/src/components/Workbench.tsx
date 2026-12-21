import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import { useChapterEditor } from "../editor/useChapterEditor";
import type {
  BackupStatus, CandidateMode, CandidateView, Project, RewriteAction, SearchResult, Snapshot, TrashEntry, VolumeInfo,
} from "../types";
import { RELEASE_SCOPE, type ToolKey } from "../scope";
import { useAssistantRail, type RailTab } from "../useAssistantRail";
import { ArchivePanel } from "./ArchivePanel";
import { AssistantActionBar } from "./AssistantActionBar";
import { BackupDialog } from "./BackupDialog";
import { BiblePanel, type BibleView } from "./BiblePanel";
import { EmergencePanel } from "./EmergencePanel";
import { MemoPanel } from "./MemoPanel";
import { ChapterSidebar } from "./ChapterSidebar";
import { CommandPalette, type CommandItem } from "./CommandPalette";
import { ComplianceDialog } from "./ComplianceDialog";
import { EditorNotice } from "./EditorNotice";
import { EditorToolbar } from "./EditorToolbar";
import { ExportDialog } from "./ExportDialog";
import {
  FocusModeControls, focusThemeColors, loadFocusSettings, saveFocusSettings, type FocusSettings,
} from "./FocusModeControls";
import { Icon } from "./Icon";
import { OutlinePanel } from "./OutlinePanel";
import { S1ToolsPanel } from "./S1ToolsPanel";
import { SelectionRewriteDialog, type SelectionTarget } from "./SelectionRewriteDialog";
import { StatusSidebar } from "./StatusSidebar";
import { WorkbenchMoreMenu } from "./WorkbenchMoreMenu";
import { WorkbenchLeftRail, WorkbenchToolsPanel } from "./WorkbenchToolsPanel";
import { WritingStatsDialog } from "./WritingStatsDialog";
import { WrapUpDialog } from "./WrapUpDialog";

const SELECTION_ACTIONS: readonly { key: RewriteAction; label: string }[] = [
  { key: "expand", label: "扩写" },
  { key: "shrink", label: "缩写" },
  { key: "polish", label: "润色" },
  { key: "dialogue", label: "改写对话" },
  { key: "style", label: "文风转换" },
];

interface WorkbenchProps {
  api: WorkbenchApi;
  project: Project;
  readOnly?: boolean;
  readOnlyReasons?: string[];
  onRefreshSession?: () => Promise<void>;
  onSelectDirectory: () => Promise<string | null>;
  onOpenProject?: (root: string, name: string) => Promise<boolean>;
  /** 返回作品库（一级页面）——作品页内不展示一级导航，需要显式出口。 */
  onExitLibrary?: () => void;
}

/** Connect project navigation and the chapter editor as one durable workflow. */
export function Workbench({
  api, project, readOnly = false, readOnlyReasons = [], onRefreshSession,
  onSelectDirectory, onOpenProject, onExitLibrary,
}: WorkbenchProps) {
  const [chapters, setChapters] = useState<Awaited<ReturnType<WorkbenchApi["listChapters"]>>>([]);
  const [volumes, setVolumes] = useState<VolumeInfo[]>([]);
  const [statsOpen, setStatsOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [backupOpen, setBackupOpen] = useState(false);
  const [backupStatus, setBackupStatus] = useState<BackupStatus | null>(null);
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [bibleOpen, setBibleOpen] = useState(false);
  const [bibleView, setBibleView] = useState<BibleView>("all");
  const [memoOpen, setMemoOpen] = useState(false);
  const [memoPreview, setMemoPreview] = useState("");
  const [emergenceOpen, setEmergenceOpen] = useState(false);
  const [outlineOpen, setOutlineOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [toolsInitialTool, setToolsInitialTool] = useState<ToolKey | undefined>(undefined);
  const [toolsLeftSnapshot, setToolsLeftSnapshot] = useState<string | null>(null);
  const [complianceOpen, setComplianceOpen] = useState(false);
  const [complianceTab, setComplianceTab] = useState<"check" | "format">("check");
  const [findSignal, setFindSignal] = useState(0);
  const [findPreset, setFindPreset] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const pendingCaretRef = useRef<number | "end" | null>(null);
  const [selection, setSelection] = useState<SelectionTarget | null>(null);
  const [rewriteDialog, setRewriteDialog] = useState<{ action: RewriteAction; selection: SelectionTarget } | null>(null);
  const [toolError, setToolError] = useState("");
  const [wrapupOpen, setWrapupOpen] = useState(false);
  const [wrapupBusy, setWrapupBusy] = useState(false);
  const [wrapupNote, setWrapupNote] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [rightOpen, setRightOpen] = useState(true);
  const [leftCollapsed, setLeftCollapsed] = useState(false);
  const [focusMode, setFocusMode] = useState(false);
  const [focusSettings, setFocusSettings] = useState<FocusSettings>(() => loadFocusSettings());
  const [paletteOpen, setPaletteOpen] = useState(false);
  const commandShortcutRef = useRef<{
    chapters: typeof chapters;
    selectedId: string | null;
    select: ((chapterId: string) => Promise<void>) | null;
    snapshot: (() => void) | null;
  }>({ chapters: [], selectedId: null, select: null, snapshot: null });
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [navigationBusy, setNavigationBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [undoEntry, setUndoEntry] = useState<TrashEntry | null>(null);
  const [undoBusy, setUndoBusy] = useState(false);
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [snapshotLoading, setSnapshotLoading] = useState(false);
  const [snapshotError, setSnapshotError] = useState("");
  const [candidates, setCandidates] = useState<CandidateView[]>([]);
  const [candidateLoading, setCandidateLoading] = useState(false);
  const [candidateError, setCandidateError] = useState("");
  const [candidateBusy, setCandidateBusy] = useState(false);
  const adoptionBases = useRef<Record<string, string>>({});
  const [reloadNonce, setReloadNonce] = useState(0);
  const [railDragging, setRailDragging] = useState(false);
  const railDragStart = useRef<{ x: number; width: number } | null>(null);
  const railAvailable: readonly RailTab[] = useMemo(
    () => ([
      ...(RELEASE_SCOPE.tools.materials ? ["materials" as const] : []),
      ...(RELEASE_SCOPE.tools.continue ? ["continue" as const] : []),
      ...(RELEASE_SCOPE.tools.review ? ["review" as const] : []),
      ...(RELEASE_SCOPE.tools.outline ? ["outline" as const] : []),
      ...(RELEASE_SCOPE.tools.deflavor ? ["deflavor" as const] : []),
      ...(RELEASE_SCOPE.tools.draft ? ["draft" as const] : []),
    ]),
    [],
  );
  const rail = useAssistantRail(railAvailable);
  const selected = useMemo(() => chapters.find((item) => item.id === selectedId) ?? null, [chapters, selectedId]);
  const orderedChapters = useMemo(
    () => [...chapters].sort((left, right) => left.order - right.order),
    [chapters],
  );
  const recoveryChapterCount = useMemo(
    () => chapters.filter((item) => item.hasRecoveryCandidate).length,
    [chapters],
  );
  const editor = useChapterEditor({
    api, projectId: project.projectId, chapter: selected, reloadNonce, projectReadOnly: readOnly,
  });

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
  }, [railDragging, rail]);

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

  const loadVolumes = useCallback(async () => {
    if (typeof api.listVolumes !== "function") return;
    try {
      setVolumes(await api.listVolumes(project.projectId));
    } catch {
      // Volume list is supplementary; chapter catalog still drives the sidebar.
    }
  }, [api, project.projectId]);

  useEffect(() => { void loadVolumes(); }, [loadVolumes]);

  const refreshSnapshots = useCallback(async (chapterId: string) => {
    setSnapshotLoading(true);
    try {
      setSnapshots(await api.listSnapshots(project.projectId, chapterId));
      setSnapshotError("");
    } catch {
      setSnapshotError("快照列表读取失败。");
    } finally {
      setSnapshotLoading(false);
    }
  }, [api, project.projectId]);

  useEffect(() => {
    if (!RELEASE_SCOPE.snapshots) return;
    if (!selectedId) { setSnapshots([]); return; }
    void refreshSnapshots(selectedId);
  }, [refreshSnapshots, selectedId]);

  // 切换章节时，上一章的选区与改写/排版弹窗全部失效。
  useEffect(() => {
    setSelection(null);
    setRewriteDialog(null);
    setComplianceOpen(false);
    setToolError("");
  }, [selectedId]);

  const refreshCandidates = useCallback(async (chapterId: string) => {
    setCandidateLoading(true);
    try {
      setCandidates(await api.listCandidates(project.projectId, chapterId));
      setCandidateError("");
    } catch {
      setCandidateError("候选列表读取失败。");
    } finally {
      setCandidateLoading(false);
    }
  }, [api, project.projectId]);

  useEffect(() => {
    if (!selectedId) { setCandidates([]); return; }
    void refreshCandidates(selectedId);
  }, [refreshCandidates, selectedId]);

  // Saving changes the chapter file hash, so pending candidates may become stale.
  useEffect(() => {
    if (!selectedId || !["clean", "saved"].includes(editor.status)) return;
    void refreshCandidates(selectedId);
  }, [editor.status, selectedId, refreshCandidates]);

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

  const createSnapshot = async (reason: string) => {
    if (!selected || editor.readOnly || navigationBusy || snapshotLoading) return;
    setNavigationBusy(true);
    setSnapshotLoading(true);
    setSnapshotError("");
    try {
      if (!await editor.save()) {
        setSnapshotError("正文尚未安全保存，未创建快照。");
        return;
      }
      await api.createSnapshot(project.projectId, selected.id, reason);
      await refreshSnapshots(selected.id);
    } catch {
      setSnapshotError("快照创建失败，请检查本地书库后重试。");
    } finally {
      setSnapshotLoading(false);
      setNavigationBusy(false);
    }
  };

  const rollbackSnapshot = async (snapshotId: string) => {
    if (!selected || rollbackDisabled || navigationBusy || snapshotLoading) return;
    setNavigationBusy(true);
    setSnapshotLoading(true);
    setSnapshotError("");
    try {
      await api.rollbackSnapshot(project.projectId, snapshotId, editor.fileHash);
      setReloadNonce((value) => value + 1);
      await refreshSnapshots(selected.id);
    } catch (error) {
      setSnapshotError(error instanceof ApiError && error.status === 409
        ? "回滚失败，当前版本已变化或存在待恢复内容。"
        : "回滚失败，请检查本地书库后重试。");
    } finally {
      setSnapshotLoading(false);
      setNavigationBusy(false);
    }
  };
  const rollbackDisabled = editor.readOnly || !["clean", "saved"].includes(editor.status) || !editor.fileHash;

  const renameSnapshot = async (snapshotId: string, name: string) => {
    if (!selected || editor.readOnly || navigationBusy || snapshotLoading) return;
    if (typeof api.renameSnapshot !== "function") return;
    setSnapshotLoading(true);
    setSnapshotError("");
    try {
      await api.renameSnapshot(project.projectId, selected.id, snapshotId, name);
      await refreshSnapshots(selected.id);
    } catch (error) {
      setSnapshotError(error instanceof ApiError && error.status === 409
        ? "命名失败，请刷新快照列表后重试。"
        : "快照命名失败，请检查本地书库后重试。");
    } finally {
      setSnapshotLoading(false);
    }
  };

  const compareSnapshotFromPanel = (snapshotId: string) => {
    setToolsInitialTool("comparison");
    setToolsLeftSnapshot(snapshotId);
    setToolsOpen(true);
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
    if (result.kind === "setting") openBible("all");
  };

  // A9: suggestions live in the candidate inbox; only an explicit adoption writes.
  const createCandidate = async (title: string, text: string): Promise<boolean> => {
    if (!selected || editor.readOnly || candidateBusy) return false;
    setCandidateBusy(true);
    setCandidateError("");
    try {
      // Bind the candidate to the latest saved version so it is not stale at birth.
      if (!["clean", "saved", "recovery"].includes(editor.status) && !await editor.save()) {
        setCandidateError("正文尚未安全保存，未存入候选。");
        return false;
      }
      await api.createCandidate(project.projectId, selected.id, { title, text, source: "manual" });
      await refreshCandidates(selected.id);
      return true;
    } catch (error) {
      setCandidateError(candidateErrorMessage(error, "存入候选失败"));
      return false;
    } finally {
      setCandidateBusy(false);
    }
  };

  const adoptCandidate = async (candidateId: string, mode: CandidateMode) => {
    if (!selected || rollbackDisabled || candidateBusy) return;
    setCandidateBusy(true);
    setCandidateError("");
    adoptionBases.current[candidateId] = editor.body;
    try {
      await api.adoptCandidate(
        project.projectId, selected.id, candidateId, mode, "确认采纳", editor.fileHash,
      );
      setReloadNonce((value) => value + 1);
      await Promise.all([refreshCandidates(selected.id), refreshSnapshots(selected.id)]);
    } catch (error) {
      delete adoptionBases.current[candidateId];
      setCandidateError(candidateErrorMessage(error, "采纳候选失败"));
    } finally {
      setCandidateBusy(false);
    }
  };

  const dismissCandidate = async (candidateId: string) => {
    if (!selected || editor.readOnly || candidateBusy) return;
    setCandidateBusy(true);
    setCandidateError("");
    try {
      await api.dismissCandidate(project.projectId, selected.id, candidateId);
      await refreshCandidates(selected.id);
    } catch (error) {
      setCandidateError(candidateErrorMessage(error, "忽略候选失败"));
    } finally {
      setCandidateBusy(false);
    }
  };

  const rollbackCandidate = async (candidateId: string) => {
    if (!selected || rollbackDisabled || candidateBusy) return;
    setCandidateBusy(true);
    setCandidateError("");
    try {
      await api.rollbackCandidate(project.projectId, selected.id, candidateId, editor.fileHash);
      setReloadNonce((value) => value + 1);
      await Promise.all([refreshCandidates(selected.id), refreshSnapshots(selected.id)]);
    } catch (error) {
      setCandidateError(candidateErrorMessage(error, "回滚候选失败"));
    } finally {
      setCandidateBusy(false);
    }
  };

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

  const refresh = useCallback(async () => {
    try {
      const items = await api.listChapters(project.projectId);
      setChapters(items);
      setSelectedId((current) => current && items.some((item) => item.id === current)
        ? current
        : (items.find((item) => item.hasRecoveryCandidate)?.id ?? items[0]?.id ?? null));
      setActionError("");
    void loadVolumes();
    } catch {
      setActionError("章节目录读取失败，请确认本地服务仍在运行。");
    } finally {
      setCatalogLoading(false);
    }
  }, [api, project.projectId, loadVolumes]);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (!selectedId) return;
    if (!["clean", "saved", "recovery"].includes(editor.status)) return;
    setChapters((items) => {
      const current = items.find((item) => item.id === selectedId);
      if (!current || current.wordCount === editor.wordCount) return items;
      return items.map((item) => item.id === selectedId ? { ...item, wordCount: editor.wordCount } : item);
    });
  }, [editor.wordCount, editor.status, selectedId]);

  const selectChapter = async (chapterId: string) => {
    if (chapterId === selectedId || navigationBusy) return;
    setNavigationBusy(true);
    setActionError("");
    try {
      const canLeave = !selected
        || editor.status === "recovery"
        || editor.status === "conflict"
        || await editor.save();
      if (!canLeave) {
        setActionError("当前章节尚未安全保存，请先处理上方状态提示。");
        return;
      }
      // A conflicted chapter must not be left with an unreplayable log behind:
      // that log would turn the whole project read-only on the next open. Keep
      // the disk version, archive the draft, then move on.
      if (editor.status === "conflict") {
        await api.resolveConflict(project.projectId, selected!.id, "keep_disk");
        await refresh();
      }
      setSelectedId(chapterId);
    } catch {
      setActionError("冲突留档失败，请先在上方提示中处置后再切换章节。");
    } finally {
      setNavigationBusy(false);
    }
  };

  commandShortcutRef.current = {
    chapters: orderedChapters,
    selectedId,
    select: selectChapter,
    snapshot: () => { void createSnapshot("快捷键快照"); },
  };

  useEffect(() => {
    const onShortcut = (event: KeyboardEvent) => {
      const modifier = event.ctrlKey || event.metaKey;
      const key = event.key.toLowerCase();
      if (modifier && !event.altKey && key === "k") {
        event.preventDefault();
        setPaletteOpen((value) => !value);
        return;
      }
      if (modifier && event.shiftKey && key === "f") {
        event.preventDefault();
        setFocusMode((value) => !value);
        return;
      }
      if (modifier && event.altKey && key === "s") {
        event.preventDefault();
        commandShortcutRef.current.snapshot?.();
        return;
      }
      if (event.altKey && !modifier && (event.key === "ArrowUp" || event.key === "ArrowDown")) {
        const current = commandShortcutRef.current;
        const index = current.chapters.findIndex((item) => item.id === current.selectedId);
        if (index < 0) return;
        const target = current.chapters[index + (event.key === "ArrowDown" ? 1 : -1)];
        if (!target) return;
        event.preventDefault();
        void current.select?.(target.id);
      }
    };
    window.addEventListener("keydown", onShortcut);
    return () => window.removeEventListener("keydown", onShortcut);
  }, []);

  /** Resolve a conflict explicitly: keep the disk text or overwrite with the draft. */
  const resolveConflict = async (choice: "keep_disk" | "keep_memory") => {
    if (!selected || navigationBusy) return;
    setNavigationBusy(true);
    setActionError("");
    try {
      const fresh = await api.getChapter(project.projectId, selected.id);
      const result = await api.resolveConflict(
        project.projectId, selected.id, choice, fresh.fileHash,
      );
      setReloadNonce((value) => value + 1);
      await refresh();
      if (onRefreshSession && (readOnly || result.readOnly !== readOnly)) {
        await onRefreshSession();
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        setActionError("书库又发生了变化，请重新加载本章后再选择一次。");
      } else if (error instanceof ApiError && error.status === 422) {
        setActionError(error.message || "这一步没有生效，请重试。");
      } else {
        setActionError("冲突处置失败，请检查书库目录后重试。");
      }
    } finally {
      setNavigationBusy(false);
    }
  };

  const createChapter = async (title: string, volume: string): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      if (selected && editor.status !== "recovery" && !await editor.save()) return false;
      const record = await api.createChapter(project.projectId, title, volume);
      setChapters((items) => [...items, record.metadata]);
      setSelectedId(record.id);
      return true;
    } catch {
      setActionError("章节创建失败，请检查书库目录是否可写。");
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const renameChapter = async (chapterId: string, title: string): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      if (selected?.id === chapterId && !await editor.save()) return false;
      const fresh = await api.getChapter(project.projectId, chapterId);
      const record = await api.renameChapter(project.projectId, chapterId, title, fresh.fileHash);
      setChapters((items) => items.map((item) => item.id === chapterId ? record.metadata : item));
      if (selected?.id === chapterId) setReloadNonce((value) => value + 1);
      return true;
    } catch (error) {
      setActionError(actionErrorMessage(error, "章节重命名失败"));
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const toggleChapterStatus = async (chapterId: string, status: "草稿" | "定稿"): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      if (selected?.id === chapterId && !await editor.save()) return false;
      const fresh = await api.getChapter(project.projectId, chapterId);
      const record = await api.setChapterStatus(project.projectId, chapterId, status, fresh.fileHash);
      setChapters((items) => items.map((item) => item.id === chapterId ? record.metadata : item));
      if (selected?.id === chapterId) setReloadNonce((value) => value + 1);
      return true;
    } catch (error) {
      setActionError(actionErrorMessage(error, "章节状态更新失败"));
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const deleteChapter = async (chapterId: string): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      if (selected?.id === chapterId && !await editor.save()) return false;
      const fresh = await api.getChapter(project.projectId, chapterId);
      const entry = await api.deleteChapter(project.projectId, chapterId, fresh.fileHash);
      setUndoEntry(entry ?? null);
      await refresh();
      return true;
    } catch (error) {
      setActionError(actionErrorMessage(error, "章节删除失败"));
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const createVolume = async (name: string): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      setVolumes(await api.addVolume(project.projectId, name));
      return true;
    } catch (error) {
      setActionError(actionErrorMessage(error, "新建分卷失败"));
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const renameVolume = async (oldName: string, newName: string): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      if (selected && editor.status !== "recovery" && !await editor.save()) return false;
      setVolumes(await api.renameVolume(project.projectId, oldName, newName));
      await refresh();
      setReloadNonce((value) => value + 1);
      return true;
    } catch (error) {
      setActionError(actionErrorMessage(error, "分卷重命名失败"));
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const deleteVolume = async (name: string): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      setVolumes(await api.deleteVolume(project.projectId, name));
      return true;
    } catch (error) {
      setActionError(actionErrorMessage(error, "删除分卷失败"));
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const reorderVolumes = async (names: string[]): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      setVolumes(await api.reorderVolumes(project.projectId, names));
      await refresh();
      return true;
    } catch (error) {
      setActionError(actionErrorMessage(error, "调整分卷顺序失败"));
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const moveChapter = async (chapterId: string, volume: string, position: number): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      if (selected && editor.status !== "recovery" && !await editor.save()) return false;
      await api.moveChapter(project.projectId, chapterId, volume, position);
      await refresh();
      setReloadNonce((value) => value + 1);
      return true;
    } catch (error) {
      setActionError(actionErrorMessage(error, "调整章节顺序失败"));
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  // P2-9: undo a chapter deletion by restoring it from the local recycle bin.
  const undoDeleteChapter = async () => {
    if (!undoEntry || undoBusy || navigationBusy) return;
    setUndoBusy(true);
    setActionError("");
    try {
      // Restoring switches the editor back to the restored chapter; save or
      // archive the currently selected chapter first so edits are not lost.
      const canLeave = !selected
        || editor.status === "recovery"
        || editor.status === "conflict"
        || await editor.save();
      if (!canLeave) {
        setActionError("当前章节尚未安全保存，请先处理上方状态提示。");
        return;
      }
      if (selected && editor.status === "conflict") {
        await api.resolveConflict(project.projectId, selected.id, "keep_disk");
        await refresh();
      }
      await api.restoreTrash(undoEntry.trashId);
      const restoredId = undoEntry.chapterId;
      setUndoEntry(null);
      await refresh();
      if (restoredId) setSelectedId(restoredId);
    } catch (error) {
      setActionError(actionErrorMessage(error, "撤销删除失败：可稍后在作品页的「回收站」中恢复"));
    } finally {
      setUndoBusy(false);
    }
  };

  const adoptRecovery = async () => {
    if (!await editor.adoptRecovery()) return;
    await refresh();
    if (!readOnly || !onRefreshSession) return;
    try {
      // Drain any in-flight edits before the server rotates all page tokens;
      // otherwise queued autosaves could fail with 401/403 after the refresh.
      await editor.save();
      await onRefreshSession();
    } catch {
      setActionError("恢复已保存，但会话状态刷新失败，请重新打开项目。");
    }
  };

  // P0-1 exit hatch: quarantine damaged recovery data with the required
  // confirmation, then reload the catalog, editor and session so the project
  // becomes writable without ever touching authoritative chapter bodies.
  const disposeInvalidRecovery = async () => {
    setNavigationBusy(true);
    setActionError("");
    try {
      await api.disposeRecovery(project.projectId, {
        confirmation: "确认丢弃恢复数据",
        chapterId: selectedId,
      });
      setReloadNonce((value) => value + 1);
      await refresh();
      if (onRefreshSession) {
        await editor.save();  // drain before token rotation
        await onRefreshSession();
      }
    } catch (error) {
      setActionError(error instanceof ApiError && error.status === 422
        ? "处置未生效，请确认后重试。"
        : "恢复数据处置失败，请检查本地书库后重试。");
    } finally {
      setNavigationBusy(false);
    }
  };

  const headerStatus = readOnly
    ? readOnlyReasons.length
      ? `只读保护已启用：${readOnlyReasons.join("、")}`
      : "只读保护已启用，可查看并处理恢复候选"
    : "本地书库已连接";

  const updateFocusSettings = (next: FocusSettings) => {
    setFocusSettings(next);
    saveFocusSettings(next);
  };

  const centerCaret = (textarea: HTMLTextAreaElement) => {
    if (!focusSettings.typewriter) return;
    const computed = Number.parseFloat(window.getComputedStyle(textarea).lineHeight);
    const lineHeight = Number.isFinite(computed)
      ? computed
      : focusSettings.fontSize * focusSettings.lineHeight;
    const line = textarea.value.slice(0, textarea.selectionStart).split("\n").length - 1;
    textarea.scrollTop = Math.max(0, line * lineHeight - textarea.clientHeight / 2);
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

  const openBible = (view: BibleView = "all") => {
    setBibleView(view);
    setBibleOpen(true);
  };

  const openCompliance = (tab: "check" | "format") => {
    setToolError("");
    setComplianceTab(tab);
    setComplianceOpen(true);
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

  const paletteCommands: CommandItem[] = (() => {
    const currentIndex = orderedChapters.findIndex((item) => item.id === selectedId);
    const previous = currentIndex > 0 ? orderedChapters[currentIndex - 1] : null;
    const next = currentIndex >= 0 ? orderedChapters[currentIndex + 1] ?? null : null;
    return [
      {
        id: "save", label: "保存正文", detail: "立即把当前章节写入本地书库", shortcut: "Ctrl S",
        disabled: !selected || editor.readOnly, run: () => { void editor.save(); },
      },
      {
        id: "snapshot", label: "创建版本快照", detail: "先保存正文，再记录一个版本节点", shortcut: "Ctrl Alt S",
        disabled: !selected || editor.readOnly || snapshotLoading,
        run: () => { void createSnapshot("手动快照"); },
      },
      {
        id: "focus", label: focusMode ? "退出专注写作" : "进入专注写作",
        detail: "隐藏侧栏与工具栏，可调字号、主题与番茄钟", shortcut: "Ctrl Shift F",
        run: () => setFocusMode((value) => !value),
      },
      {
        id: "prev", label: "上一章", detail: previous ? previous.title : "已经是第一章",
        shortcut: "Alt ↑", disabled: !previous, run: () => { if (previous) void selectChapter(previous.id); },
      },
      {
        id: "next", label: "下一章", detail: next ? next.title : "已经是最后一章",
        shortcut: "Alt ↓", disabled: !next, run: () => { if (next) void selectChapter(next.id); },
      },
      {
        id: "find", label: "查找替换本章", detail: "打开本章查找替换栏", shortcut: "Ctrl F",
        disabled: !selected, run: () => setFindSignal((value) => value + 1),
      },
      {
        id: "search", label: "全文检索", detail: "打开右侧「查」面板搜索全书、素材与设定", shortcut: "Ctrl K",
        run: () => selectRailTab("materials"),
      },
      {
        id: "bible-characters", label: "打开角色库", detail: "查看角色条目与人物关系图谱",
        run: () => openBible("characters"),
      },
      {
        id: "bible-terms", label: "打开词条库", detail: "查看世界观与专有名词词条",
        run: () => openBible("glossary"),
      },
      { id: "memo", label: "打开备忘录", detail: "记录灵感与伏笔提醒", run: () => setMemoOpen(true) },
      { id: "outline", label: "打开大纲与章卡", detail: "规划分卷、章节与细纲", run: () => setOutlineOpen(true) },
      {
        id: "check", label: "合规检查", detail: "检查风险词、标点与段落", disabled: !selected,
        run: () => openCompliance("check"),
      },
      {
        id: "format", label: "智能排版", detail: "先预览再应用到正文", disabled: !selected,
        run: () => openCompliance("format"),
      },
      { id: "stats", label: "写作统计", detail: "查看字数与写作节奏", run: () => setStatsOpen(true) },
      { id: "export", label: "导出作品", detail: "TXT / DOCX / EPUB / Markdown", run: () => setExportOpen(true) },
      { id: "tools", label: "数据与回看", detail: "风格、摘要、伏笔、检查与版本对比", run: () => setToolsOpen(true) },
      {
        id: "exit-library", label: "返回作品库", detail: "回到一级页面选择其他作品",
        disabled: !onExitLibrary, run: () => onExitLibrary?.(),
      },
    ];
  })();

  const focusPalette = focusThemeColors(focusSettings.theme);

  return <div className={`workbench-shell h-screen overflow-hidden bg-canvas text-ink ${focusMode ? "is-focus-mode" : ""}`}>
    <header className="app-header">
      <div className="flex items-center gap-3">
        {onExitLibrary && (
          <button type="button" className="header-act" onClick={onExitLibrary}
            aria-label="返回作品库" title="返回作品库">← 作品库</button>
        )}
        <span className="header-brand"><Icon name="book" /></span>
        <span className="text-sm font-semibold tracking-[0.16em]">拾墨</span><span className="header-divider" />
        <span className="max-w-64 truncate text-xs text-muted">{project.name}</span></div>
      <div className="header-acts">
        {RELEASE_SCOPE.outline && <button type="button" className="header-act"
          onClick={() => setOutlineOpen(true)}>章卡</button>}
        <button type="button" className="header-act" onClick={() => setStatsOpen(true)}>写作统计</button>
        <button type="button" className="header-act" disabled={!selected}
          onClick={() => openCompliance("check")}>合规排版</button>
        <button type="button" className="header-act" onClick={() => setFocusMode((value) => !value)}
          aria-pressed={focusMode} title="专注写作（Ctrl+Shift+F）">{focusMode ? "退出专注" : "专注写作"}</button>
        {RELEASE_SCOPE.outline && <span className="header-act-sep" />}
        <button type="button" className="header-act header-act-primary" disabled={wrapupBusy}
          onClick={() => void openWrapUp()}>{wrapupBusy ? "保存中…" : "收工"}</button>
      </div>
      <div className="flex items-center gap-2">
        <span className="mr-3 hidden text-[11px] tracking-wide text-muted sm:inline">
          {headerStatus}</span>
        <button type="button" className="save-button" disabled={!selected || editor.readOnly}
          onClick={() => void editor.save()}><Icon name="save" />{editor.status === "saving" ? "保存中" : "保存正文"}
          <kbd>Ctrl S</kbd></button>
        <button type="button" className="icon-button ml-1" aria-label={rightOpen ? "收起右侧状态栏" : "展开右侧状态栏"}
          aria-expanded={rightOpen} aria-controls="chapter-status" onClick={() => setRightOpen((open) => !open)}>
          <Icon name="panel" /></button>
      </div>
    </header>
    {focusMode && <FocusModeControls settings={focusSettings} onChange={updateFocusSettings}
      onExit={() => setFocusMode(false)} />}
    <div className={`workbench-grid ${rightOpen ? "" : "status-collapsed"} ${leftCollapsed ? "left-collapsed" : ""} ${focusMode ? "focus-grid" : ""} ${railDragging ? "is-resizing" : ""}`}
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
            onSelect={selectChapter} onCreate={createChapter}
            onRename={renameChapter} onDelete={deleteChapter}
            onToggleStatus={toggleChapterStatus}
            onCreateVolume={createVolume} onRenameVolume={renameVolume}
            onDeleteVolume={deleteVolume} onReorderVolumes={reorderVolumes}
            onMoveChapter={moveChapter}
            onCollapse={() => setLeftCollapsed(true)}
            topActions={<WorkbenchToolsPanel
              onOpenMemo={() => setMemoOpen(true)}
              onOpenBible={(view) => openBible(view ?? "all")}
              onOpenOutline={() => setOutlineOpen(true)}
              onOpenEmergence={() => setEmergenceOpen(true)}
              memoPreview={memoPreview} />} />
        )}
      </div>
      <main className="editor-column"
        style={focusMode ? { background: focusPalette.background, color: focusPalette.color } : undefined}>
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
            onOpenTools={() => {
              setToolsInitialTool(undefined);
              setToolsLeftSnapshot(null);
              setToolsOpen(true);
            }}
            onOpenArchive={() => setArchiveOpen(true)}
            onOpenExport={() => setExportOpen(true)}
            onOpenBackup={() => setBackupOpen(true)} />} />
        {undoEntry && (
          <div className="undo-toast" role="status">
            <span>已删除章节「{undoEntry.title}」，已移入回收站</span>
            <button type="button" className="undo-toast-action" disabled={undoBusy}
              onClick={() => void undoDeleteChapter()}>{undoBusy ? "恢复中…" : "撤销"}</button>
            <button type="button" className="selection-bar-close" aria-label="关闭撤销提示"
              disabled={undoBusy} onClick={() => setUndoEntry(null)}>×</button>
          </div>
        )}
        {selected ? <>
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
            onOpenBible={(view) => openBible(view)}
            onOpenMemo={() => setMemoOpen(true)}
            onOpenFormat={() => openCompliance("format")}
            onOpenCheck={() => openCompliance("check")}
            onOpenExport={() => setExportOpen(true)} />
          <div className="editor-heading"><p className="eyebrow">{selected.volume} · 第 {selected.order} 章</p>
            <h1>{selected.title}</h1><span className="title-rule" />
            <span className="title-wordcount"><strong>{editor.wordCount.toLocaleString("zh-CN")}</strong>字
              {["pending", "dirty", "saving"].includes(editor.status) && <em>· 保存后更新</em>}</span></div>
          <EditorNotice status={editor.status} message={editor.message} title={editor.title}
            busy={navigationBusy}
            onRetry={editor.retry} onAdoptRecovery={() => void adoptRecovery()}
            onDisposeRecovery={editor.status === "recovery-invalid" ? () => void disposeInvalidRecovery() : undefined}
            onResolveConflict={(choice) => void resolveConflict(choice)}
            onOpenArchive={() => setArchiveOpen(true)} />
          {selection && !editor.readOnly && (
            <div className="selection-bar" role="toolbar" aria-label="选区改写">
              <span className="selection-bar-count">已选中 {selection.text.length} 字</span>
              {SELECTION_ACTIONS.map((item) => (
                <button key={item.key} type="button" className="selection-bar-action"
                  onClick={() => openRewrite(item.key)}>{item.label}</button>
              ))}
              <button type="button" className="selection-bar-close" aria-label="取消选区"
                onClick={() => setSelection(null)}>×</button>
            </div>
          )}
          {toolError && (
            <p className="editor-tool-error" role="alert">
              {toolError}
              <button type="button" className="selection-bar-close" aria-label="关闭提示"
                onClick={() => setToolError("")}>×</button>
            </p>
          )}
          <div className="editor-scroll"><textarea ref={textareaRef} aria-label="章节正文" value={editor.body}
            style={focusMode ? {
              fontSize: `${focusSettings.fontSize}px`, lineHeight: focusSettings.lineHeight,
              background: "transparent", color: focusPalette.color,
            } : undefined}
            readOnly={editor.readOnly}
            onChange={(event) => { editor.changeBody(event.target.value); centerCaret(event.currentTarget); }}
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
            onSelect={(event) => { captureSelection(event.currentTarget); centerCaret(event.currentTarget); }}
            onMouseUp={(event) => { captureSelection(event.currentTarget); centerCaret(event.currentTarget); }}
            onKeyUp={(event) => { captureSelection(event.currentTarget); centerCaret(event.currentTarget); }}
            onCompositionStart={editor.startComposition}
            onCompositionEnd={(event) => editor.endComposition(event.currentTarget.value)}
            onBlur={() => void editor.save()} placeholder={editor.status === "loading" ? "正在读取正文…" : "从这里开始，写下这一幕……"}
            className="manuscript-editor" /></div>
          <footer className="editor-footer"><span aria-live="polite">{["pending", "dirty", "saving"].includes(editor.status)
            ? "有未落盘的改动 · 失焦或 Ctrl S 立即保存"
            : "正文已落盘"}</span>
            <span>{formatSavedAt(editor.lastSavedAt)}{!rightOpen && " · 专注写作"}</span></footer>
        </> : <EmptyCatalog loading={catalogLoading} />}
      </main>
      <div id="chapter-status"><StatusSidebar status={editor.status}
        message={editor.message}
        readOnly={editor.readOnly} readOnlyReasons={readOnlyReasons}
        project={project} api={api} chapter={selected ?? null}
        railTabs={rail.tabs} railTab={rail.active}
        railDragging={railDragging} onRailResizeStart={onRailResizeStart}
        volumes={volumes}
        onLocateSearch={(result, keyword) => void locateSearchResult(result, keyword)}
        onClose={() => setRightOpen(false)} onRetry={editor.retry}
        onDisposeRecovery={editor.status === "recovery-invalid" ? () => void disposeInvalidRecovery() : undefined} /></div>
    </div>
    <ExportDialog open={exportOpen} onClose={() => setExportOpen(false)} project={project} chapters={chapters}
      defaultChapterId={selectedId} api={api} selectDirectory={onSelectDirectory} />
    <WritingStatsDialog open={statsOpen} onClose={() => setStatsOpen(false)} project={project} api={api}
      chapters={chapters} readOnly={readOnly} />
    <BackupDialog open={backupOpen} onClose={() => setBackupOpen(false)} project={project} api={api}
      selectDirectory={onSelectDirectory} prepareBackup={saveBeforeExternalAction}
      onBackupCreated={() => void refreshBackupStatus()}
      onOpenRestored={onOpenProject ? openRestoredProject : undefined} />
    <ArchivePanel open={archiveOpen} onClose={() => setArchiveOpen(false)} project={project} api={api}
      focusChapterId={selectedId} />
    <BiblePanel open={bibleOpen} onClose={() => setBibleOpen(false)} project={project} api={api}
      readOnly={readOnly} initialView={bibleView} />
    <MemoPanel open={memoOpen} onClose={() => setMemoOpen(false)} project={project} api={api}
      readOnly={readOnly} onSaved={(content) => setMemoPreview(content)} />
    <EmergencePanel open={emergenceOpen} onClose={() => setEmergenceOpen(false)}
      project={project} api={api} chapters={chapters} initialChapterId={selectedId}
      readOnly={readOnly}
      onCandidateCreated={(chapterId) => {
        if (chapterId === selectedId) void refreshCandidates(chapterId);
      }} />
    <OutlinePanel open={outlineOpen} onClose={() => setOutlineOpen(false)} project={project} api={api}
      chapters={chapters} readOnly={readOnly} />
    <S1ToolsPanel open={toolsOpen} onClose={() => {
      setToolsOpen(false);
      setToolsInitialTool(undefined);
      setToolsLeftSnapshot(null);
    }} project={project} api={api}
      chapter={selected} snapshots={snapshots} readOnly={readOnly}
      initialTool={toolsInitialTool} initialLeftSnapshotId={toolsLeftSnapshot ?? undefined} />
    <WrapUpDialog open={wrapupOpen} onClose={() => setWrapupOpen(false)}
      chapterTitle={selected?.title ?? null} chapterWords={editor.wordCount}
      lastSavedAt={editor.lastSavedAt}
      recoveryChapters={recoveryChapterCount} snapshots={snapshots}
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
    <CommandPalette open={paletteOpen} commands={paletteCommands}
      onClose={() => setPaletteOpen(false)} />
  </div>;
}

function EmptyCatalog({ loading }: { loading: boolean }) {
  return <div className="empty-catalog"><span><Icon name="book" /></span>
    <h1>{loading ? "正在整理章节…" : "故事，从第一章开始"}</h1>
    {!loading && <p>选择左侧「新建章节」，为这部作品落下第一笔。</p>}</div>;
}

function formatSavedAt(value: Date | null): string {
  if (!value) return "尚未保存";
  return `最后保存 ${new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit" }).format(value)}`;
}

/** Map candidate write failures to actionable text; server Chinese messages pass through. */
function candidateErrorMessage(error: unknown, action: string): string {
  if (error instanceof ApiError) {
    const chinese = /[\u4e00-\u9fff]/.test(error.message);
    if (error.status === 409) {
      return chinese ? `${action}：${error.message}` : `${action}：章节已变化或存在未处置内容，请刷新后重试。`;
    }
    if (error.status === 422) {
      return chinese ? error.message : `${action}：这一步没有生效，请重试。`;
    }
    if (error.status === 404) return `${action}：候选不存在，请刷新候选列表。`;
    if (error.status === 401 || error.status === 403) return `${action}：会话已失效，请重新打开项目后重试。`;
  }
  if (error instanceof TypeError) return `${action}：本地服务连接中断，请确认服务仍在运行。`;
  return `${action}，请检查本地书库后重试。`;
}

/** Route write failures by machine code instead of a blanket 409 message. */
function actionErrorMessage(error: unknown, action: string): string {
  if (error instanceof ApiError) {
    const code = error.code.toUpperCase();
    if (code === "PROJECT_READ_ONLY") {
      return `${action}：项目只读，请先处置恢复候选或修复健康问题。`;
    }
    if (code.startsWith("RECOVERY_")) {
      return `${action}：存在需人工处置的恢复数据，请先在章节内核对并处置。`;
    }
    if (error.status === 422) {
      return `${action}：仍有未接管的恢复内容，请先保存或接管后再操作。`;
    }
    if (code === "STALE_FILE" || error.status === 409) {
      return `${action}：章节已被其他程序修改，请刷新后重试。`;
    }
    if (error.status === 401 || error.status === 403) {
      return `${action}：会话已失效，请重新打开项目后重试。`;
    }
  }
  if (error instanceof TypeError) return `${action}：本地服务连接中断，请确认服务仍在运行。`;
  return `${action}，请检查本地书库后重试。`;
}
