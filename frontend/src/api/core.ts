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

/** Structural surface shared by every domain method group. */
export interface ApiRuntime {
  bootstrap: ShellBootstrap;
  session: SessionInfo | null;
  request<T>(path: string, init?: RequestInit, write?: boolean): Promise<T>;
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

  async request<T>(path: string, init: RequestInit = {}, write = false): Promise<T> {
    const headers = new Headers(init.headers);
    headers.set("Authorization", `Bearer ${this.bootstrap.startupToken}`);
    if (init.body) headers.set("Content-Type", "application/json");
    if (write) headers.set("X-CSRF-Token", this.session?.csrfToken ?? this.bootstrap.csrfToken);
    if (this.session) headers.set("X-Page-Token", this.session.pageToken);
    const response = await this.fetcher(path, { ...init, headers });
    if (response.status === 204) return undefined as T;
    const envelope = await this.readEnvelope<T>(response);
    if (!response.ok) {
      if (response.status === 401 && typeof window !== "undefined") {
        window.dispatchEvent(new Event("shimo-unauthorized"));
      }
      throw new ApiError(envelope.message, String(envelope.code), response.status);
    }
    return envelope.data;
  }

  private async readEnvelope<T>(response: Response): Promise<ApiEnvelope<T>> {
    try {
      return await response.json() as ApiEnvelope<T>;
    } catch {
      throw new ApiError("本地服务返回了无法识别的响应", "INVALID_RESPONSE", response.status);
    }
  }
}
