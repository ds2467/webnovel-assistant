import { describe, expect, it, vi } from "vitest";
import { ApiClientCore, parseSseChunk } from "./core";

const bootstrap = { startupToken: "startup", csrfToken: "csrf" };

function sseResponse(body: ReadableStream<Uint8Array>): Response {
  return new Response(body, {
    status: 200,
    headers: { "Content-Type": "text/event-stream; charset=utf-8" },
  });
}

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify({ code: 0, message: "success", data }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function frame(event: string, data: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
}

function streamOf(chunks: string[], signal?: AbortSignal | null): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  let index = 0;
  return new ReadableStream<Uint8Array>({
    pull(controller) {
      if (index < chunks.length) {
        controller.enqueue(encoder.encode(chunks[index]));
        index += 1;
        return;
      }
      controller.close();
    },
    start(controller) {
      signal?.addEventListener("abort", () => {
        controller.error(new DOMException("The operation was aborted.", "AbortError"));
      });
    },
  });
}

describe("parseSseChunk", () => {
  it("test_SSE解析_按空行切帧并跳过心跳与注释", () => {
    const buffer = ": ping\n\n" + frame("delta", { text: "雨" }) + frame("done", { result: { ok: true } });
    const { frames, rest } = parseSseChunk(buffer);
    expect(rest).toBe("");
    expect(frames).toEqual([
      { event: "delta", data: { text: "雨" } },
      { event: "done", data: { result: { ok: true } } },
    ]);
  });

  it("test_SSE解析_保留未完成帧并在下一次拼接", () => {
    const first = parseSseChunk("event: delta\ndata: {\"text\":\"雨");
    expect(first.frames).toEqual([]);
    expect(first.rest).toBe("event: delta\ndata: {\"text\":\"雨");

    const second = parseSseChunk(first.rest + "夜\"}\n\n");
    expect(second.frames).toEqual([{ event: "delta", data: { text: "雨夜" } }]);
    expect(second.rest).toBe("");
  });

  it("test_SSE解析_多行data合并_坏JSON忽略但不影响终帧", () => {
    const buffer = "event: delta\ndata: {\"text\":\ndata: \"好\"}\n\n"
      + "event: delta\ndata: {oops\n\n"
      + frame("done", { result: { text: "好" } });
    const { frames } = parseSseChunk(buffer);
    expect(frames).toEqual([
      { event: "delta", data: { text: "好" } },
      { event: "done", data: { result: { text: "好" } } },
    ]);
  });
});

describe("ApiClientCore.streamRequest", () => {
  it("test_流式请求_增量回调并返回done结果", async () => {
    const fetcher = vi.fn().mockResolvedValue(sseResponse(streamOf([
      ": ping\n\n" + frame("delta", { text: "雨还" }),
      "event: delta\ndata: {\"text\":\"在下\"}\n\n",
      frame("delta", { text: "。" }) + frame("done", { result: { text: "雨还在下。", totalTokens: 12 } }),
    ])));
    const api = new ApiClientCore(bootstrap, fetcher as unknown as typeof fetch);
    const deltas: string[] = [];

    const result = await api.streamRequest<{ text: string; totalTokens: number }>(
      "/api/v1/projects/p1/draft/generate/stream",
      {
        method: "POST",
        headers: { "Idempotency-Key": "key-1" },
        body: JSON.stringify({ chapterId: "c-1" }),
      },
      true,
      { onDelta: (text) => deltas.push(text) },
    );

    expect(deltas).toEqual(["雨还", "在下", "。"]);
    expect(result).toEqual({ text: "雨还在下。", totalTokens: 12 });
    const [url, init] = fetcher.mock.calls[0];
    expect(url).toBe("/api/v1/projects/p1/draft/generate/stream");
    const headers = new Headers(init.headers);
    expect(headers.get("Accept")).toBe("text/event-stream");
    expect(headers.get("X-CSRF-Token")).toBe("csrf");
    expect(headers.get("Idempotency-Key")).toBe("key-1");
  });

  it("test_流式请求_error帧转为ApiError且不透传done", async () => {
    const fetcher = vi.fn().mockResolvedValue(sseResponse(streamOf([
      frame("delta", { text: "半句" }),
      frame("error", { code: "MODEL_QUOTA_EXCEEDED", message: "本月额度已用完", status: 429 }),
    ])));
    const api = new ApiClientCore(bootstrap, fetcher as unknown as typeof fetch);
    const deltas: string[] = [];

    await expect(api.streamRequest("/api/x/stream", { method: "POST" }, true, {
      onDelta: (text) => deltas.push(text),
    })).rejects.toMatchObject({
      name: "ApiError", code: "MODEL_QUOTA_EXCEEDED", message: "本月额度已用完", status: 429,
    });
    expect(deltas).toEqual(["半句"]);
  });

  it("test_流式请求_非SSE的旧后端JSON整段回退", async () => {
    const fetcher = vi.fn().mockResolvedValue(jsonResponse({ text: "整段返回", model: "deepseek-chat" }));
    const api = new ApiClientCore(bootstrap, fetcher as unknown as typeof fetch);
    const deltas: string[] = [];

    const result = await api.streamRequest<{ text: string }>("/api/x/stream", { method: "POST" }, true, {
      onDelta: (text) => deltas.push(text),
    });

    expect(result).toEqual({ text: "整段返回", model: "deepseek-chat" });
    expect(deltas).toEqual(["整段返回"]);
  });

  it("test_流式请求_HTTP错误响应转为ApiError并触发未授权事件", async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(
      JSON.stringify({ code: "UNAUTHORIZED", message: "请先登录", data: null }),
      { status: 401, headers: { "Content-Type": "application/json" } },
    ));
    const api = new ApiClientCore(bootstrap, fetcher as unknown as typeof fetch);

    await expect(api.streamRequest("/api/x/stream", { method: "POST" }, true, {}))
      .rejects.toMatchObject({ code: "UNAUTHORIZED", status: 401 });
  });

  it("test_流式请求_连接提前结束无done时抛STREAM_INCOMPLETE", async () => {
    const fetcher = vi.fn().mockResolvedValue(sseResponse(streamOf([frame("delta", { text: "半句" })])));
    const api = new ApiClientCore(bootstrap, fetcher as unknown as typeof fetch);

    await expect(api.streamRequest("/api/x/stream", { method: "POST" }, true, {}))
      .rejects.toMatchObject({ code: "STREAM_INCOMPLETE", status: 502 });
  });

  it("test_流式请求_取消时中断并拒绝为AbortError", async () => {
    const controller = new AbortController();
    const encoder = new TextEncoder();
    let sent = false;
    const fetcher = vi.fn().mockImplementation((_url: string, init: RequestInit) => Promise.resolve(
      sseResponse(new ReadableStream<Uint8Array>({
        pull(streamController) {
          if (!sent) {
            sent = true;
            streamController.enqueue(encoder.encode(frame("delta", { text: "第一段" })));
            return;
          }
          return new Promise(() => undefined);
        },
        start(streamController) {
          init.signal?.addEventListener("abort", () => {
            streamController.error(new DOMException("The operation was aborted.", "AbortError"));
          });
        },
      })),
    ));
    const api = new ApiClientCore(bootstrap, fetcher as unknown as typeof fetch);
    const deltas: string[] = [];

    const pending = api.streamRequest("/api/x/stream", { method: "POST", signal: controller.signal }, true, {
      signal: controller.signal,
      onDelta: (text) => {
        deltas.push(text);
        if (deltas.length === 1) controller.abort();
      },
    });

    let caught: unknown;
    try {
      await pending;
    } catch (error) {
      caught = error;
    }
    expect((caught as { name?: string } | null)?.name).toBe("AbortError");
    expect(deltas).toEqual(["第一段"]);
  });
});
