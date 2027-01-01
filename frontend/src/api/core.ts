import type { SessionInfo, ShellBootstrap } from "../types";

export interface ApiEnvelope<T> {
  code: number | string;
  message: string;
  data: T;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** Optional streaming hooks for AI generation calls. */
export interface StreamHandlers {
  /** Called with each text delta as the model produces it. */
  onDelta?: (text: string) => void;
  /** Aborting closes the SSE connection, which cancels the server-side call. */
  signal?: AbortSignal;
}

export interface SseFrame {
  event: string;
  data: unknown;
}

/**
 * Split a buffered SSE text chunk into complete frames.
 * Returns the parsed frames plus the unconsumed remainder of the buffer.
 * Comment lines (`:` heartbeats) are skipped; multiple `data:` lines join with `\n`.
 */
export function parseSseChunk(
  buffer: string,
): { frames: SseFrame[]; rest: string; malformed: number } {
  const frames: SseFrame[] = [];
  let malformed = 0;
  let rest = buffer.replace(/\r\n/g, "\n");
  let separator = rest.indexOf("\n\n");
  while (separator !== -1) {
    const block = rest.slice(0, separator);
    rest = rest.slice(separator + 2);
    separator = rest.indexOf("\n\n");
    let event = "";
    const dataLines: string[] = [];
    for (const line of block.split("\n")) {
      if (!line || line.startsWith(":")) continue;
      if (line.startsWith("event:")) {
        event = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (!event || dataLines.length === 0) continue;
    try {
      frames.push({ event, data: JSON.parse(dataLines.join("\n")) });
    } catch {
      // Counted so a truncated stream can explain itself instead of reporting a
      // generic "ended early" error with no diagnostic.
      malformed += 1;
    }
  }
  return { frames, rest, malformed };
}

/** Structural surface shared by every domain method group. */
export interface ApiRuntime {
  bootstrap: ShellBootstrap;
  session: SessionInfo | null;
  request<T>(path: string, init?: RequestInit, write?: boolean): Promise<T>;
  streamRequest<T>(
    path: string,
    init: RequestInit,
    write: boolean,
    handlers: StreamHandlers,
  ): Promise<T>;
}

/** Drops the explicit `this` parameter so `typeof methods` can be merged into a class. */
export type StripThis<T> = {
  [K in keyof T]: T[K] extends (this: any, ...args: infer A) => infer R
    ? (...args: A) => R
    : T[K];
};

/** Keep credentials in memory and expose only the transport primitives. */
export class ApiClientCore implements ApiRuntime {
  bootstrap: ShellBootstrap;
  fetcher: typeof fetch;
  session: SessionInfo | null = null;

  constructor(
    bootstrap: ShellBootstrap,
    fetcher: typeof fetch = globalThis.fetch.bind(globalThis),
  ) {
    this.bootstrap = bootstrap;
    this.fetcher = fetcher;
  }

  private authHeaders(init: RequestInit, write: boolean): Headers {
    const headers = new Headers(init.headers);
    headers.set("Authorization", `Bearer ${this.bootstrap.startupToken}`);
    if (init.body) headers.set("Content-Type", "application/json");
    if (write) headers.set("X-CSRF-Token", this.session?.csrfToken ?? this.bootstrap.csrfToken);
    if (this.session) headers.set("X-Page-Token", this.session.pageToken);
    return headers;
  }

  private throwUnauthorized(): void {
    if (typeof window !== "undefined") {
      window.dispatchEvent(new Event("shimo-unauthorized"));
    }
  }

  async request<T>(path: string, init: RequestInit = {}, write = false): Promise<T> {
    const headers = this.authHeaders(init, write);
    const response = await this.fetcher(path, { ...init, headers });
    if (response.status === 204) return undefined as T;
    const envelope = await this.readEnvelope<T>(response);
    if (!response.ok) {
      if (response.status === 401) this.throwUnauthorized();
      throw new ApiError(envelope.message, String(envelope.code), response.status);
    }
    return envelope.data;
  }

  /**
   * POST an SSE endpoint and consume `delta` frames until one terminal frame.
   * Resolves with the `done` payload's result; rejects with an ApiError built
   * from an `error` frame, a plain JSON error envelope, or an AbortError when
   * `handlers.signal` aborts. A non-SSE JSON response is accepted as a
   * fallback so an older backend keeps working.
   */
  async streamRequest<T>(
    path: string,
    init: RequestInit,
    write: boolean,
    handlers: StreamHandlers,
  ): Promise<T> {
    const headers = this.authHeaders(init, write);
    headers.set("Accept", "text/event-stream");
    const response = await this.fetcher(path, { ...init, headers });
    if (!response.ok) {
      const envelope = await this.readEnvelope<T>(response).catch(() => null);
      if (response.status === 401) this.throwUnauthorized();
      throw new ApiError(
        envelope?.message ?? "本地服务返回了无法识别的响应",
        String(envelope?.code ?? "INVALID_RESPONSE"),
        response.status,
      );
    }
    const contentType = (response.headers.get("Content-Type") ?? "").toLowerCase();
    if (!contentType.includes("text/event-stream") || !response.body) {
      const envelope = await this.readEnvelope<T>(response);
      const text = (envelope.data as { text?: unknown } | null | undefined)?.text;
      if (typeof text === "string" && text) handlers.onDelta?.(text);
      return envelope.data;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let result: T | undefined;
    let failure: ApiError | null = null;
    let malformedFrames = 0;
    try {
      while (failure === null && result === undefined) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parsed = parseSseChunk(buffer);
        buffer = parsed.rest;
        malformedFrames += parsed.malformed;
        for (const frame of parsed.frames) {
          if (frame.event === "delta") {
            const text = (frame.data as { text?: unknown }).text;
            if (typeof text === "string" && text) handlers.onDelta?.(text);
          } else if (frame.event === "done") {
            result = (frame.data as { result: T }).result;
            // A terminal frame wins: later frames in the same chunk are noise.
            break;
          } else if (frame.event === "error") {
            if (result !== undefined) break;
            const detail = frame.data as { code?: string; message?: string; status?: number };
            failure = new ApiError(
              detail.message ?? "生成失败，请稍后重试",
              String(detail.code ?? "STREAM_ERROR"),
              Number(detail.status ?? 500),
            );
            break;
          }
        }
      }
    } finally {
      // Closing the connection lets the server cancel the model call.
      reader.cancel().catch(() => undefined);
    }
    if (failure) throw failure;
    if (result === undefined) {
      throw new ApiError(
        malformedFrames > 0
          ? `流式响应中断（${malformedFrames} 个损坏帧），请重试`
          : "流式响应提前结束，请重试",
        "STREAM_INCOMPLETE",
        502,
      );
    }
    return result;
  }

  private async readEnvelope<T>(response: Response): Promise<ApiEnvelope<T>> {
    try {
      return await response.json() as ApiEnvelope<T>;
    } catch {
      throw new ApiError("本地服务返回了无法识别的响应", "INVALID_RESPONSE", response.status);
    }
  }
}
