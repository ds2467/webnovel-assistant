import { useCallback, useRef, useState } from "react";
import { messageOf } from "./errors";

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

  const run = useCallback(
    async (
      task: (handlers: AiStreamHandlers) => Promise<T>,
      messages: AiStreamMessages,
    ): Promise<T | null> => {
      controllerRef.current?.abort();
      const controller = new AbortController();
      controllerRef.current = controller;
      setBusy(true);
      setError("");
      setResult(null);
      setLiveText("");
      setCancelled(false);
      try {
        const next = await task({
          onDelta: (text) => {
            if (controller.signal.aborted) return;
            setLiveText((previous) => previous + text);
          },
          signal: controller.signal,
        });
        if (!controller.signal.aborted) setResult(next);
        return next;
      } catch (err) {
        if (isAbortError(err) || controller.signal.aborted) {
          setCancelled(true);
          setError(messages.cancel ?? STREAM_CANCELLED_MESSAGE);
        } else {
          setError(messageOf(err, messages.fallback));
        }
        return null;
      } finally {
        if (controllerRef.current === controller) controllerRef.current = null;
        setBusy(false);
        setLiveText("");
      }
    },
    [],
  );

  const cancel = useCallback(() => {
    controllerRef.current?.abort();
  }, []);

  /** Abort any in-flight call (unmount) and clear the slot. */
  const reset = useCallback(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    setResult(null);
    setError("");
    setLiveText("");
    setCancelled(false);
    setBusy(false);
  }, []);

  return { result, error, busy, liveText, cancelled, run, cancel, reset, setError, setResult };
}

export type AiStreamState<T> = ReturnType<typeof useAiStream<T>>;
