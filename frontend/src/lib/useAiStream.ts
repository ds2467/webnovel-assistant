import { useCallback, useEffect, useRef, useState } from "react";
import { messageOf } from "./errors";

/** Deltas are coalesced into one render per window instead of per token. */
const DELTA_FLUSH_MS = 50;

/** Handlers handed to an API generation call so it streams over SSE. */
export interface AiStreamHandlers {
  /** Incremental model text, called as each delta arrives. */
  onDelta: (text: string) => void;
  /** Aborting closes the SSE connection, cancelling the server-side call. */
  signal: AbortSignal;
}

export interface AiStreamMessages {
  /** Shown when the call fails for any non-cancel reason. */
  fallback: string;
  /** Shown after the author cancels; defaults to a message about billing. */
  cancel?: string;
}

export const STREAM_CANCELLED_MESSAGE =
  "已取消生成：候选与正文均未改动；已产生的少量模型用量仍会计入成本台账。";

export function isAbortError(error: unknown): boolean {
  return (
    (typeof DOMException !== "undefined" && error instanceof DOMException && error.name === "AbortError")
    || (error instanceof Error && error.name === "AbortError")
  );
}

/** Message for a failed or cancelled streaming call. */
export function streamFailureMessage(error: unknown, fallback: string, aborted = false): string {
  if (aborted || isAbortError(error)) return STREAM_CANCELLED_MESSAGE;
  return messageOf(error, fallback);
}

/**
 * Cancellation slot for structured (progress-mode) generations that keep
 * their own local result/error state instead of `useAiStream`.
 */
export function useStreamCancel() {
  const controllerRef = useRef<AbortController | null>(null);
  const begin = useCallback(() => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    return controller;
  }, []);
  const cancel = useCallback(() => {
    controllerRef.current?.abort();
  }, []);
  return { begin, cancel };
}

/**
 * Shared state machine for one streaming AI generation:
 * idle → busy (live deltas) → result | error, with explicit cancel and retry.
 * A cancelled call never yields a result; the consumer's `onComplete` style
 * side effects (ledger refresh etc.) stay in the caller's flow.
 */
export function useAiStream<T>() {
  const [result, setResult] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [liveText, setLiveText] = useState("");
  const [cancelled, setCancelled] = useState(false);
  const controllerRef = useRef<AbortController | null>(null);
  // Monotonic generation id: only the newest run may touch the shared state, so
  // a superseded run's catch/finally can never clear the live run's UI.
  const runIdRef = useRef(0);
  const bufferRef = useRef("");
  const flushRef = useRef<number | null>(null);

  const stopFlush = useCallback(() => {
    if (flushRef.current !== null) {
      window.clearTimeout(flushRef.current);
      flushRef.current = null;
    }
    bufferRef.current = "";
  }, []);

  const flushLiveText = useCallback(() => {
    flushRef.current = null;
    const pending = bufferRef.current;
    if (!pending) return;
    bufferRef.current = "";
    setLiveText((previous) => previous + pending);
  }, []);

  const scheduleFlush = useCallback(() => {
    if (flushRef.current !== null) return;
    flushRef.current = window.setTimeout(flushLiveText, DELTA_FLUSH_MS);
  }, [flushLiveText]);

  // Leaving the page must abort the SSE request: the server keeps billing until
  // the connection closes, and a later setState would hit an unmounted hook.
  useEffect(
    () => () => {
      runIdRef.current += 1;
      controllerRef.current?.abort();
      controllerRef.current = null;
      stopFlush();
    },
    [stopFlush],
  );

  const run = useCallback(
    async (
      task: (handlers: AiStreamHandlers) => Promise<T>,
      messages: AiStreamMessages,
    ): Promise<T | null> => {
      controllerRef.current?.abort();
      const runId = ++runIdRef.current;
      const controller = new AbortController();
      controllerRef.current = controller;
      const isCurrent = () => runIdRef.current === runId;
      stopFlush();
      setBusy(true);
      setError("");
      setResult(null);
      setLiveText("");
      setCancelled(false);
      try {
        const next = await task({
          onDelta: (text) => {
            if (controller.signal.aborted || !isCurrent()) return;
            bufferRef.current += text;
            scheduleFlush();
          },
          signal: controller.signal,
        });
        if (controller.signal.aborted || !isCurrent()) return null;
        setResult(next);
        return next;
      } catch (err) {
        if (!isCurrent()) return null;
        if (isAbortError(err) || controller.signal.aborted) {
          setCancelled(true);
          setError(messages.cancel ?? STREAM_CANCELLED_MESSAGE);
        } else {
          setError(messageOf(err, messages.fallback));
        }
        return null;
      } finally {
        if (controllerRef.current === controller) controllerRef.current = null;
        if (isCurrent()) {
          stopFlush();
          setBusy(false);
          setLiveText("");
        }
      }
    },
    [scheduleFlush, stopFlush],
  );

  const cancel = useCallback(() => {
    controllerRef.current?.abort();
  }, []);

  /** Abort any in-flight call (unmount, chapter switch) and clear the slot. */
  const reset = useCallback(() => {
    runIdRef.current += 1;
    controllerRef.current?.abort();
    controllerRef.current = null;
    stopFlush();
    setResult(null);
    setError("");
    setLiveText("");
    setCancelled(false);
    setBusy(false);
  }, [stopFlush]);

  return { result, error, busy, liveText, cancelled, run, cancel, reset, setError, setResult };
}

export type AiStreamState<T> = ReturnType<typeof useAiStream<T>>;
