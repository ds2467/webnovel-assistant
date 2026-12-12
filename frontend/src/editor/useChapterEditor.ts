import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ChapterMetadata, EditBatch } from "../types";
import { createTextOperation, normalizeText, toProvenanceOperation } from "./diff";
import { EditQueue } from "./EditQueue";

export type EditorApi = Pick<
  WorkbenchApi,
  "getChapter" | "recoveryCandidates" | "appendEdit" | "saveChapter" | "adoptRecovery"
>;

export type SaveStatus =
  | "loading" | "clean" | "pending" | "dirty" | "saving" | "saved"
  | "offline" | "conflict" | "recovery" | "error";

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
  editVersion: number;
}

interface Runtime {
  body: string;
  queuedBody: string;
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
  recoveryCount: 0, recoveryBody: "", fileHash: "", message: "", editVersion: 0,
};

/** Mirror the backend word count so recovery previews show the same total. */
function countWords(value: string): number {
  return (value.match(CHINESE_CHAR)?.length ?? 0) + (value.match(ENGLISH_WORD)?.length ?? 0);
}

function failureStatus(error: unknown): SaveStatus {
  if (error instanceof ApiError && error.status === 409) return "conflict";
  if (error instanceof TypeError) return "offline";
  return "error";
}

function failureMessage(status: SaveStatus): string {
  if (status === "conflict") return "检测到其他版本，草稿已保留，自动写入已停止。";
  if (status === "offline") return "本地服务连接中断，草稿仍保留在编辑器中。";
  return "本地服务未能完成写入，请保留当前页面并重试。";
}

/** Coordinate chapter loading, durable edit batching, and explicit saves. */
export function useChapterEditor({
  api, projectId, chapter, reloadNonce = 0, projectReadOnly = false,
}: EditorOptions) {
  const [state, setState] = useState<EditorState>(initialState);
  const runtime = useRef<Runtime>({
    body: "", queuedBody: "", fileHash: "", nextRevision: 0,
    composing: false, saving: false, savePromise: null, failure: null, queue: null,
  });

  const showFailure = useCallback((error: unknown) => {
    const status = failureStatus(error);
    runtime.current.failure = status;
    setState((current) => ({ ...current, status, message: failureMessage(status) }));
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
        const [record, candidates] = await Promise.all([
          api.getChapter(projectId, chapterId),
          api.recoveryCandidates(projectId, chapterId),
        ]);
        if (!active) return;
        const current = runtime.current;
        current.body = current.queuedBody = record.body;
        current.fileHash = record.fileHash;
        current.nextRevision = record.metadata.lastAppliedSeq;
        current.failure = candidates.length ? "recovery" : null;
        current.queue = new EditQueue({
          send: (job) => api.appendEdit(projectId, chapterId, job.batch, job.idempotencyKey),
          onAck: () => setState((value) => value.status === "pending" ? { ...value, status: "dirty" } : value),
          onError: showFailure,
        });
        const candidate = candidates[0];
        setState({
          body: candidate?.body ?? record.body,
          status: candidate ? "recovery" : "clean",
          wordCount: candidate ? countWords(candidate.body) : record.metadata.wordCount,
          lastSavedAt: new Date(record.metadata.updatedAt),
          recoveryCount: candidates.length,
          recoveryBody: candidate?.body ?? "",
          fileHash: record.fileHash,
          message: candidate ? "下方展示待恢复正文预览，点击「恢复接管」后才会写入书库。" : "",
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
    if (projectReadOnly || current.saving || current.failure === "conflict" || current.failure === "recovery") return;
    const next = normalizeText(value);
    current.body = next;
    setState((previous) => ({ ...previous, body: next }));
    if (current.composing) return;
    const operation = createTextOperation(current.queuedBody, next);
    if (!operation) return;
    current.queuedBody = next;
    const batch: EditBatch = {
      baseFileHash: current.fileHash, editorRevision: current.nextRevision++,
      textOps: [operation], provenanceOps: [toProvenanceOperation(operation)],
    };
    current.queue?.enqueue({ idempotencyKey: crypto.randomUUID(), batch });
    setState((previous) => ({
      ...previous, status: current.failure ?? "pending", editVersion: previous.editVersion + 1,
    }));
  }, [projectReadOnly]);

  const save = useCallback((): Promise<boolean> => {
    const current = runtime.current;
    const chapterId = chapter?.id;
    if (current.savePromise) return current.savePromise;
    if (!chapterId || current.composing) return Promise.resolve(false);
    if (["clean", "saved"].includes(state.status)) return Promise.resolve(true);
    if (projectReadOnly) return Promise.resolve(false);
    if (["loading", "recovery", "conflict", "error"].includes(state.status)) return Promise.resolve(false);
    current.saving = true;
    setState((previous) => ({ ...previous, status: "saving", message: "" }));
    const operation = (async () => {
      try {
        await current.queue?.whenIdle();
        const result = await api.saveChapter(projectId, chapterId, current.fileHash);
        const saved = await api.getChapter(projectId, chapterId);
        current.fileHash = result.fileHash;
        setState((previous) => ({
          ...previous, status: "saved", wordCount: saved.metadata.wordCount,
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
    setState((previous) => ({ ...previous, status: "pending", message: "" }));
    runtime.current.queue?.retry();
  }, []);

  const adoptRecovery = useCallback(async (): Promise<boolean> => {
    const current = runtime.current;
    const chapterId = chapter?.id;
    if (!chapterId || current.failure !== "recovery") return false;
    setState((previous) => ({ ...previous, status: "saving", message: "正在接管待恢复版本…" }));
    try {
      await api.adoptRecovery(projectId, chapterId, current.fileHash);
      const [record, candidates] = await Promise.all([
        api.getChapter(projectId, chapterId),
        api.recoveryCandidates(projectId, chapterId),
      ]);
      current.body = current.queuedBody = record.body;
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
        message: candidates.length ? "仍有未处理的待恢复版本。" : "待恢复版本已接管并写入书库。",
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
    readOnly: projectReadOnly || ["loading", "saving", "conflict", "recovery", "error"].includes(state.status),
  };
}
