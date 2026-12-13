import { useCallback, useEffect, useRef, useState } from "react";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata, EditBatch, RecoveryCandidate } from "../types";
import { classifyFailure, type FailureKind } from "./failure";
import { createTextOperation, normalizeText, toProvenanceOperation } from "./diff";
import { EditQueue } from "./EditQueue";

export type EditorApi = Pick<
  WorkbenchApi,
  "getChapter" | "recoveryCandidates" | "appendEdit" | "saveChapter" | "adoptRecovery"
>;

export type SaveStatus =
  | "loading" | "clean" | "pending" | "dirty" | "saving" | "saved"
  | "offline" | "conflict" | "readonly" | "recovery" | "recovery-invalid" | "error";

interface EditorOptions {
  api: EditorApi;
  projectId: string;
  chapter: ChapterMetadata | null;
  reloadNonce?: number;
  projectReadOnly?: boolean;
}

interface EditorState {
  body: string;
  status: SaveStatus;
  wordCount: number;
  lastSavedAt: Date | null;
  recoveryCount: number;
  recoveryBody: string;
  fileHash: string;
  message: string;
  title: string;
  failureKind: FailureKind | null;
  editVersion: number;
}

interface Runtime {
  body: string;
  queuedBody: string;
  /** Text typed while a save is in flight; replayed once the new hash is known. */
  pendingBody: string | null;
  fileHash: string;
  nextRevision: number;
  composing: boolean;
  saving: boolean;
  savePromise: Promise<boolean> | null;
  failure: SaveStatus | null;
  queue: EditQueue | null;
}

const AUTO_SAVE_DELAY_MS = 30_000;
const CHINESE_CHAR = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/g;
const ENGLISH_WORD = /[A-Za-z]+(?:['-][A-Za-z]+)*/g;
const initialState: EditorState = {
  body: "", status: "loading", wordCount: 0, lastSavedAt: null,
  recoveryCount: 0, recoveryBody: "", fileHash: "", message: "", title: "",
  failureKind: null, editVersion: 0,
};

/** Mirror the backend word count so recovery previews show the same total. */
function countWords(value: string): number {
  return (value.match(CHINESE_CHAR)?.length ?? 0) + (value.match(ENGLISH_WORD)?.length ?? 0);
}

const blockingStatuses: SaveStatus[] = [
  "loading", "conflict", "readonly", "recovery", "recovery-invalid", "error",
];

/** Coordinate chapter loading, durable edit batching, and explicit saves. */
export function useChapterEditor({
  api, projectId, chapter, reloadNonce = 0, projectReadOnly = false,
}: EditorOptions) {
  const [state, setState] = useState<EditorState>(initialState);
  const runtime = useRef<Runtime>({
    body: "", queuedBody: "", pendingBody: null, fileHash: "", nextRevision: 0,
    composing: false, saving: false, savePromise: null, failure: null, queue: null,
  });

  const showFailure = useCallback((error: unknown) => {
    const failure = classifyFailure(error);
    const status: SaveStatus = failure.kind;
    runtime.current.failure = status;
    setState((current) => ({
      ...current, status, title: failure.title, message: failure.message,
      failureKind: failure.kind,
    }));
  }, []);

  useEffect(() => {
    let active = true;
    setState(initialState);
    if (!chapter) {
      runtime.current.queue?.dispose();
      runtime.current.queue = null;
      setState({ ...initialState, status: "clean" });
      return () => { active = false; };
    }
    const chapterId = chapter.id;
    const load = async () => {
      try {
        const record = await api.getChapter(projectId, chapterId);
        if (!active) return;

        // Load the authoritative disk body first. Recovery candidate lookup can
        // fail with a fine-grained RECOVERY_* code when the log is damaged; in
        // that case keep the disk text readable and expose a disposal state
        // instead of discarding the whole chapter (formerly a dead end).
        let candidates: RecoveryCandidate[] = [];
        let recoveryFailure: FailureKind | null = null;
        let recoveryMessage = "";
        try {
          candidates = await api.recoveryCandidates(projectId, chapterId);
        } catch (error) {
          const failure = classifyFailure(error);
          recoveryFailure = failure.kind === "recovery-invalid" ? "recovery-invalid" : failure.kind;
          recoveryMessage = failure.message;
        }
        if (!active) return;

        const current = runtime.current;
        current.body = current.queuedBody = record.body;
        current.pendingBody = null;
        current.fileHash = record.fileHash;
        current.nextRevision = record.metadata.lastAppliedSeq;
        current.failure = recoveryFailure
          ?? (candidates.length ? "recovery" : null);
        current.queue = new EditQueue({
          send: (job) => api.appendEdit(projectId, chapterId, job.batch, job.idempotencyKey),
          onAck: () => setState((value) => value.status === "pending" ? { ...value, status: "dirty" } : value),
          onError: showFailure,
        });
        const candidate = candidates[0];
        const status: SaveStatus = recoveryFailure === "recovery-invalid"
          ? "recovery-invalid"
          : candidate ? "recovery" : "clean";
        setState({
          body: candidate?.body ?? record.body,
          status,
          wordCount: candidate ? countWords(candidate.body) : record.metadata.wordCount,
          lastSavedAt: new Date(record.metadata.updatedAt),
          recoveryCount: candidates.length,
          recoveryBody: candidate?.body ?? "",
          fileHash: record.fileHash,
          title: recoveryFailure === "recovery-invalid"
            ? "恢复数据需人工处置"
            : candidate ? "待恢复版本已锁定正文" : "",
          message: recoveryFailure === "recovery-invalid"
            ? recoveryMessage
            : candidate ? "下方展示待恢复正文预览，点击「恢复接管」后才会写入书库。" : "",
          failureKind: recoveryFailure,
          editVersion: 0,
        });
      } catch (error) {
        if (active) showFailure(error);
      }
    };
    void load();
    return () => { active = false; runtime.current.queue?.dispose(); };
  }, [api, chapter?.id, projectId, reloadNonce, showFailure]);

  const changeBody = useCallback((value: string) => {
    const current = runtime.current;
    if (projectReadOnly || current.failure === "conflict"
      || current.failure === "recovery" || current.failure === "recovery-invalid") return;
    const next = normalizeText(value);
    current.body = next;
    setState((previous) => ({ ...previous, body: next }));
    if (current.composing) return;

    // While saving, keep typing responsive by deferring the durable edit. It is
    // replayed after the save returns the new file hash, so no characters are
    // lost and no stale-hash edit is sent mid-save.
    if (current.saving) {
      current.pendingBody = next;
      return;
    }
    const operation = createTextOperation(current.queuedBody, next);
    if (!operation) return;
    current.queuedBody = next;
    const batch: EditBatch = {
      baseFileHash: current.fileHash, editorRevision: current.nextRevision++,
      textOps: [operation], provenanceOps: [toProvenanceOperation(operation)],
    };
    current.queue?.enqueue({ idempotencyKey: crypto.randomUUID(), batch });
    setState((previous) => ({
      ...previous, status: current.failure ?? "pending", failureKind: null,
      editVersion: previous.editVersion + 1,
    }));
  }, [projectReadOnly]);

  const save = useCallback((): Promise<boolean> => {
    const current = runtime.current;
    const chapterId = chapter?.id;
    if (current.savePromise) return current.savePromise;
    if (!chapterId || current.composing) return Promise.resolve(false);
    if (["clean", "saved"].includes(state.status)) return Promise.resolve(true);
    if (projectReadOnly) return Promise.resolve(false);
    if (blockingStatuses.includes(state.status)) return Promise.resolve(false);
    current.saving = true;
    setState((previous) => ({ ...previous, status: "saving", message: "", title: "" }));
    const operation = (async () => {
      try {
        await current.queue?.whenIdle();
        const result = await api.saveChapter(projectId, chapterId, current.fileHash);
        const saved = await api.getChapter(projectId, chapterId);
        current.fileHash = result.fileHash;

        let replayed = false;
        if (current.pendingBody !== null && current.pendingBody !== current.queuedBody) {
          const operation = createTextOperation(current.queuedBody, current.pendingBody);
          if (operation) {
            current.queuedBody = current.pendingBody;
            const batch: EditBatch = {
              baseFileHash: result.fileHash, editorRevision: current.nextRevision++,
              textOps: [operation], provenanceOps: [toProvenanceOperation(operation)],
            };
            current.queue?.enqueue({ idempotencyKey: crypto.randomUUID(), batch });
            replayed = true;
          }
        }
        current.pendingBody = null;
        setState((previous) => ({
          ...previous,
          status: replayed ? "pending" : "saved",
          wordCount: saved.metadata.wordCount,
          fileHash: result.fileHash, lastSavedAt: new Date(), message: "",
        }));
        return true;
      } catch (error) {
        showFailure(error);
        return false;
      } finally {
        current.saving = false;
        current.savePromise = null;
      }
    })();
    current.savePromise = operation;
    return operation;
  }, [api, chapter?.id, projectId, projectReadOnly, showFailure, state.status]);

  const retry = useCallback(() => {
    if (runtime.current.failure !== "offline") return;
    runtime.current.failure = null;
    setState((previous) => ({ ...previous, status: "pending", title: "", message: "", failureKind: null }));
    runtime.current.queue?.retry();
  }, []);

  const adoptRecovery = useCallback(async (): Promise<boolean> => {
    const current = runtime.current;
    const chapterId = chapter?.id;
    if (!chapterId || current.failure !== "recovery") return false;
    setState((previous) => ({ ...previous, status: "saving", message: "正在接管待恢复版本…", title: "" }));
    try {
      await api.adoptRecovery(projectId, chapterId, current.fileHash);
      const [record, candidates] = await Promise.all([
        api.getChapter(projectId, chapterId),
        api.recoveryCandidates(projectId, chapterId),
      ]);
      current.body = current.queuedBody = record.body;
      current.pendingBody = null;
      current.fileHash = record.fileHash;
      current.nextRevision = record.metadata.lastAppliedSeq;
      current.failure = candidates.length ? "recovery" : null;
      const candidate = candidates[0];
      setState({
        body: candidate?.body ?? record.body,
        status: candidates.length ? "recovery" : "saved",
        wordCount: candidate ? countWords(candidate.body) : record.metadata.wordCount,
        lastSavedAt: new Date(),
        recoveryCount: candidates.length,
        recoveryBody: candidate?.body ?? "",
        fileHash: record.fileHash,
        title: candidates.length ? "待恢复版本已锁定正文" : "",
        message: candidates.length ? "仍有未处理的待恢复版本。" : "待恢复版本已接管并写入书库。",
        failureKind: null,
        editVersion: 0,
      });
      return true;
    } catch (error) {
      showFailure(error);
      return false;
    }
  }, [api, chapter?.id, projectId, showFailure]);

  useEffect(() => {
    if (!["pending", "dirty"].includes(state.status) || runtime.current.composing) return;
    const timer = window.setTimeout(() => void save(), AUTO_SAVE_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [save, state.editVersion, state.status]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        void save();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [save]);

  return {
    ...state, save, retry, adoptRecovery, changeBody,
    startComposition: () => { runtime.current.composing = true; },
    endComposition: (value: string) => { runtime.current.composing = false; changeBody(value); },
    readOnly: projectReadOnly || blockingStatuses.includes(state.status),
  };
}
