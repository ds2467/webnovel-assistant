import { useCallback, useEffect, useMemo, useState, type Dispatch, type SetStateAction } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import { useChapterEditor } from "../editor/useChapterEditor";
import type { ChapterStatus, TrashEntry, VolumeInfo } from "../types";

interface UseChapterCatalogOptions {
  api: WorkbenchApi;
  projectId: string;
  readOnly: boolean;
  reloadNonce: number;
  setReloadNonce: Dispatch<SetStateAction<number>>;
  onRefreshSession?: () => Promise<void>;
}

type CatalogUndoAction =
  | { kind: "rename"; chapterId: string; label: string; previousTitle: string; nextTitle: string }
  | {
    kind: "status"; chapterId: string; label: string;
    previousStatus: ChapterStatus; nextStatus: ChapterStatus;
  };

export interface CatalogUndoNotice {
  message: string;
  run: () => Promise<void>;
}

/** Chapter catalog, volume mutations, chapter lifecycle and recovery/conflict actions. */
export function useChapterCatalog({
  api, projectId, readOnly, reloadNonce, setReloadNonce, onRefreshSession,
}: UseChapterCatalogOptions) {
  const [chapters, setChapters] = useState<Awaited<ReturnType<WorkbenchApi["listChapters"]>>>([]);
  const [volumes, setVolumes] = useState<VolumeInfo[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [navigationBusy, setNavigationBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [undoEntry, setUndoEntry] = useState<TrashEntry | null>(null);
  const [undoAction, setUndoAction] = useState<CatalogUndoAction | null>(null);
  const [undoBusy, setUndoBusy] = useState(false);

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
    api, projectId, chapter: selected, reloadNonce, projectReadOnly: readOnly,
  });

  const loadVolumes = useCallback(async () => {
    if (typeof api.listVolumes !== "function") return;
    try {
      setVolumes(await api.listVolumes(projectId));
    } catch {
      // Volume list is supplementary; chapter catalog still drives the sidebar.
    }
  }, [api, projectId]);

  useEffect(() => { void loadVolumes(); }, [loadVolumes]);

  const refresh = useCallback(async () => {
    try {
      const items = await api.listChapters(projectId);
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
  }, [api, projectId, loadVolumes]);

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
        await api.resolveConflict(projectId, selected!.id, "keep_disk");
        await refresh();
      }
      setSelectedId(chapterId);
    } catch {
      setActionError("冲突留档失败，请先在上方提示中处置后再切换章节。");
    } finally {
      setNavigationBusy(false);
    }
  };

  /** Resolve a conflict explicitly: keep the disk text or overwrite with the draft. */
  const resolveConflict = async (choice: "keep_disk" | "keep_memory") => {
    if (!selected || navigationBusy) return;
    setNavigationBusy(true);
    setActionError("");
    try {
      const fresh = await api.getChapter(projectId, selected.id);
      const result = await api.resolveConflict(
        projectId, selected.id, choice, fresh.fileHash,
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
      const record = await api.createChapter(projectId, title, volume);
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

  const applyRename = async (chapterId: string, title: string, offerUndo: boolean): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      const previousTitle = chapters.find((item) => item.id === chapterId)?.title;
      if (selected?.id === chapterId && !await editor.save()) return false;
      const fresh = await api.getChapter(projectId, chapterId);
      const record = await api.renameChapter(projectId, chapterId, title, fresh.fileHash);
      setChapters((items) => items.map((item) => item.id === chapterId ? record.metadata : item));
      if (selected?.id === chapterId) setReloadNonce((value) => value + 1);
      if (offerUndo && previousTitle && previousTitle !== title) {
        setUndoEntry(null);
        setUndoAction({
          kind: "rename", chapterId, label: previousTitle,
          previousTitle, nextTitle: title,
        });
      } else if (!offerUndo) {
        setUndoAction(null);
      }
      return true;
    } catch (error) {
      setActionError(actionErrorMessage(error, "章节重命名失败"));
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const renameChapter = (chapterId: string, title: string): Promise<boolean> =>
    applyRename(chapterId, title, true);

  const applyStatus = async (
    chapterId: string, status: ChapterStatus, offerUndo: boolean,
  ): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      const previousStatus = chapters.find((item) => item.id === chapterId)?.status;
      if (selected?.id === chapterId && !await editor.save()) return false;
      const fresh = await api.getChapter(projectId, chapterId);
      const record = await api.setChapterStatus(projectId, chapterId, status, fresh.fileHash);
      setChapters((items) => items.map((item) => item.id === chapterId ? record.metadata : item));
      if (selected?.id === chapterId) setReloadNonce((value) => value + 1);
      if (offerUndo && previousStatus && previousStatus !== status) {
        setUndoEntry(null);
        setUndoAction({
          kind: "status", chapterId, label: record.metadata.title,
          previousStatus, nextStatus: status,
        });
      } else if (!offerUndo) {
        setUndoAction(null);
      }
      return true;
    } catch (error) {
      setActionError(actionErrorMessage(error, "章节状态更新失败"));
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const toggleChapterStatus = (chapterId: string, status: ChapterStatus): Promise<boolean> =>
    applyStatus(chapterId, status, true);

  const deleteChapter = async (chapterId: string): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      if (selected?.id === chapterId && !await editor.save()) return false;
      const fresh = await api.getChapter(projectId, chapterId);
      const entry = await api.deleteChapter(projectId, chapterId, fresh.fileHash);
      setUndoEntry(entry ?? null);
      setUndoAction(null);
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
      setVolumes(await api.addVolume(projectId, name));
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
      setVolumes(await api.renameVolume(projectId, oldName, newName));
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
      setVolumes(await api.deleteVolume(projectId, name));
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
      setVolumes(await api.reorderVolumes(projectId, names));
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
      await api.moveChapter(projectId, chapterId, volume, position);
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
        await api.resolveConflict(projectId, selected.id, "keep_disk");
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

  // P1-13: chapter lifecycle ops share one short-lived undo slot. A newer
  // rename/status/delete replaces the previous banner to avoid stale actions.
  const undoLastAction = async () => {
    if (undoBusy || navigationBusy) return;
    if (undoEntry) return undoDeleteChapter();
    if (!undoAction) return;
    setUndoBusy(true);
    setActionError("");
    try {
      const ok = undoAction.kind === "rename"
        ? await applyRename(undoAction.chapterId, undoAction.previousTitle, false)
        : await applyStatus(undoAction.chapterId, undoAction.previousStatus, false);
      if (ok) setUndoAction(null);
    } finally {
      setUndoBusy(false);
    }
  };

  const clearUndo = () => {
    setUndoEntry(null);
    setUndoAction(null);
  };

  const undoNotice: CatalogUndoNotice | null = undoEntry
    ? {
      message: `已删除章节「${undoEntry.title}」，已移入回收站`,
      run: undoDeleteChapter,
    }
    : undoAction
      ? {
        message: undoAction.kind === "rename"
          ? `已重命名为「${undoAction.nextTitle}」`
          : `已将「${undoAction.label}」标记为${undoAction.nextStatus}`,
        run: undoLastAction,
      }
      : null;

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
      await api.disposeRecovery(projectId, {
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

  return {
    chapters, volumes, selectedId, selected, orderedChapters, recoveryChapterCount,
    catalogLoading, navigationBusy, setNavigationBusy, actionError,
    undoEntry, clearUndoEntry: clearUndo, undoBusy, undoDeleteChapter,
    undoNotice, undoLastAction,
    editor, refresh,
    selectChapter, resolveConflict,
    createChapter, renameChapter, toggleChapterStatus, deleteChapter,
    createVolume, renameVolume, deleteVolume, reorderVolumes, moveChapter,
    adoptRecovery, disposeInvalidRecovery,
  };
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