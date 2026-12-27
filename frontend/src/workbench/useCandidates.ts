import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { CandidateMode, CandidateView } from "../types";

interface CandidateEditor {
  readOnly: boolean;
  status: string;
  fileHash: string;
  body: string;
  save: () => Promise<boolean>;
}

interface UseCandidatesOptions {
  api: WorkbenchApi;
  projectId: string;
  selectedId: string | null;
  selected: { id: string } | null;
  editor: CandidateEditor;
  rollbackDisabled: boolean;
  setReloadNonce: Dispatch<SetStateAction<number>>;
  refreshSnapshots: (chapterId: string) => Promise<void>;
}

/** Candidate inbox: manual drafts, explicit adoption, dismissal and rollback. */
export function useCandidates({
  api, projectId, selectedId, selected, editor, rollbackDisabled,
  setReloadNonce, refreshSnapshots,
}: UseCandidatesOptions) {
  const [candidates, setCandidates] = useState<CandidateView[]>([]);
  const [candidateLoading, setCandidateLoading] = useState(false);
  const [candidateError, setCandidateError] = useState("");
  const [candidateBusy, setCandidateBusy] = useState(false);
  const adoptionBases = useRef<Record<string, string>>({});
  const selectedIdRef = useRef(selectedId);
  const candidateRequestId = useRef(0);
  selectedIdRef.current = selectedId;

  const refreshCandidates = useCallback(async (chapterId: string) => {
    const requestId = ++candidateRequestId.current;
    const isCurrent = () => (
      selectedIdRef.current === chapterId && candidateRequestId.current === requestId
    );
    setCandidateLoading(true);
    try {
      const items = await api.listCandidates(projectId, chapterId);
      if (!isCurrent()) return;
      setCandidates(items);
      setCandidateError("");
    } catch {
      if (isCurrent()) setCandidateError("候选列表读取失败。");
    } finally {
      if (isCurrent()) setCandidateLoading(false);
    }
  }, [api, projectId]);

  useEffect(() => {
    if (!selectedId) {
      candidateRequestId.current += 1;
      setCandidates([]);
      setCandidateLoading(false);
      return;
    }
    void refreshCandidates(selectedId);
  }, [refreshCandidates, selectedId]);

  // Saving changes the chapter file hash, so pending candidates may become stale.
  useEffect(() => {
    if (!selectedId || !["clean", "saved"].includes(editor.status)) return;
    void refreshCandidates(selectedId);
  }, [editor.status, selectedId, refreshCandidates]);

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
      await api.createCandidate(projectId, selected.id, { title, text, source: "manual" });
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
        projectId, selected.id, candidateId, mode, "确认采纳", editor.fileHash,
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
      await api.dismissCandidate(projectId, selected.id, candidateId);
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
      await api.rollbackCandidate(projectId, selected.id, candidateId, editor.fileHash);
      setReloadNonce((value) => value + 1);
      await Promise.all([refreshCandidates(selected.id), refreshSnapshots(selected.id)]);
    } catch (error) {
      setCandidateError(candidateErrorMessage(error, "回滚候选失败"));
    } finally {
      setCandidateBusy(false);
    }
  };

  return {
    candidates, candidateLoading, candidateError, candidateBusy, adoptionBases,
    refreshCandidates, createCandidate, adoptCandidate, dismissCandidate, rollbackCandidate,
  };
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