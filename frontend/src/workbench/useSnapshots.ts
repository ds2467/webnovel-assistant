import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { Snapshot } from "../types";
import { RELEASE_SCOPE } from "../scope";

interface SnapshotEditor {
  readOnly: boolean;
  status: string;
  fileHash: string;
  save: () => Promise<boolean>;
}

interface UseSnapshotsOptions {
  api: WorkbenchApi;
  projectId: string;
  selectedId: string | null;
  selected: { id: string } | null;
  editor: SnapshotEditor;
  rollbackDisabled: boolean;
  navigationBusy: boolean;
  setNavigationBusy: (busy: boolean) => void;
  setReloadNonce: Dispatch<SetStateAction<number>>;
  onCompareSnapshot: (snapshotId: string) => void;
}

/** Chapter snapshot list, creation, rollback and renaming. */
export function useSnapshots({
  api, projectId, selectedId, selected, editor, rollbackDisabled,
  navigationBusy, setNavigationBusy, setReloadNonce, onCompareSnapshot,
}: UseSnapshotsOptions) {
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [snapshotLoading, setSnapshotLoading] = useState(false);
  const [snapshotError, setSnapshotError] = useState("");
  const selectedIdRef = useRef(selectedId);
  const snapshotRequestId = useRef(0);
  selectedIdRef.current = selectedId;

  const refreshSnapshots = useCallback(async (chapterId: string) => {
    const requestId = ++snapshotRequestId.current;
    const isCurrent = () => (
      selectedIdRef.current === chapterId && snapshotRequestId.current === requestId
    );
    setSnapshotLoading(true);
    try {
      const items = await api.listSnapshots(projectId, chapterId);
      if (!isCurrent()) return;
      setSnapshots(items);
      setSnapshotError("");
    } catch {
      if (isCurrent()) setSnapshotError("快照列表读取失败。");
    } finally {
      if (isCurrent()) setSnapshotLoading(false);
    }
  }, [api, projectId]);

  useEffect(() => {
    if (!RELEASE_SCOPE.snapshots) return;
    if (!selectedId) {
      snapshotRequestId.current += 1;
      setSnapshots([]);
      setSnapshotLoading(false);
      return;
    }
    void refreshSnapshots(selectedId);
  }, [refreshSnapshots, selectedId]);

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
      await api.createSnapshot(projectId, selected.id, reason);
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
      await api.rollbackSnapshot(projectId, snapshotId, editor.fileHash);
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

  const renameSnapshot = async (snapshotId: string, name: string) => {
    if (!selected || editor.readOnly || navigationBusy || snapshotLoading) return;
    if (typeof api.renameSnapshot !== "function") return;
    setSnapshotLoading(true);
    setSnapshotError("");
    try {
      await api.renameSnapshot(projectId, selected.id, snapshotId, name);
      await refreshSnapshots(selected.id);
    } catch (error) {
      setSnapshotError(error instanceof ApiError && error.status === 409
        ? "命名失败，请刷新快照列表后重试。"
        : "快照命名失败，请检查本地书库后重试。");
    } finally {
      setSnapshotLoading(false);
    }
  };

  return {
    snapshots, snapshotLoading, snapshotError, refreshSnapshots,
    createSnapshot, rollbackSnapshot, renameSnapshot,
    compareSnapshotFromPanel: onCompareSnapshot,
  };
}