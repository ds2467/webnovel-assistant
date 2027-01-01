import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ApiError } from "../api/core";
import {
  STREAM_CANCELLED_MESSAGE, streamFailureMessage, useAiStream, type AiStreamHandlers,
} from "./useAiStream";

describe("useAiStream", () => {
  it("test_流式Hook_增量累积实时文本并在完成后落到结果", async () => {
    const { result } = renderHook(() => useAiStream<string>());
    let captured: AiStreamHandlers | null = null;
    let finish: ((value: string) => void) | null = null;
    const task = (handlers: AiStreamHandlers) => {
      captured = handlers;
      return new Promise<string>((resolve) => { finish = resolve; });
    };

    let pending: Promise<string | null> = Promise.resolve(null);
    act(() => { pending = result.current.run(task, { fallback: "生成失败" }); });
    expect(result.current.busy).toBe(true);

    act(() => {
      captured?.onDelta("雨");
      captured?.onDelta("夜");
    });
    // Deltas are coalesced into one render window instead of one per token.
    await waitFor(() => expect(result.current.liveText).toBe("雨夜"));

    await act(async () => {
      finish?.("雨夜成稿");
      await pending;
    });
    expect(result.current.busy).toBe(false);
    expect(result.current.result).toBe("雨夜成稿");
    expect(result.current.liveText).toBe("");
    expect(result.current.error).toBe("");
  });

  it("test_流式Hook_旧调用被新调用取代后不再改动忙碌态与结果", async () => {
    const { result } = renderHook(() => useAiStream<string>());
    type Task = { handlers: AiStreamHandlers; resolve: (value: string) => void };
    const tasks: Task[] = [];
    const task = (handlers: AiStreamHandlers) => new Promise<string>((resolve, reject) => {
      handlers.signal.addEventListener("abort", () => {
        reject(new DOMException("The operation was aborted.", "AbortError"));
      });
      tasks.push({ handlers, resolve });
    });

    let first: Promise<string | null> = Promise.resolve(null);
    let second: Promise<string | null> = Promise.resolve(null);
    act(() => { first = result.current.run(task, { fallback: "生成失败" }); });
    await act(async () => { second = result.current.run(task, { fallback: "生成失败" }); });

    await act(async () => { await first; });
    // The superseded run must not report "cancelled" or flip busy off.
    expect(result.current.busy).toBe(true);
    expect(result.current.error).toBe("");
    expect(result.current.cancelled).toBe(false);

    await act(async () => {
      tasks[1].handlers.onDelta("新文本");
      tasks[1].resolve("新结果");
      await second;
    });
    expect(result.current.busy).toBe(false);
    expect(result.current.result).toBe("新结果");
  });

  it("test_流式Hook_取消后不落结果并给出取消说明", async () => {
    const { result } = renderHook(() => useAiStream<string>());
    const task = (handlers: AiStreamHandlers) => new Promise<string>((_resolve, reject) => {
      handlers.signal.addEventListener("abort", () => {
        reject(new DOMException("The operation was aborted.", "AbortError"));
      });
    });

    let pending: Promise<string | null> = Promise.resolve(null);
    act(() => { pending = result.current.run(task, { fallback: "生成失败" }); });
    expect(result.current.busy).toBe(true);

    await act(async () => {
      result.current.cancel();
      await pending;
    });

    expect(result.current.busy).toBe(false);
    expect(result.current.cancelled).toBe(true);
    expect(result.current.result).toBeNull();
    expect(result.current.error).toBe(STREAM_CANCELLED_MESSAGE);
  });

  it("test_流式Hook_服务端错误帧透出错误码对应消息", async () => {
    const { result } = renderHook(() => useAiStream<string>());
    const task = () => Promise.reject(new ApiError("本月额度已用完", "MODEL_QUOTA_EXCEEDED", 429));

    await act(async () => {
      await result.current.run(task, { fallback: "生成失败" });
    });

    expect(result.current.result).toBeNull();
    expect(result.current.error).toBe("本月额度已用完");
    expect(result.current.cancelled).toBe(false);
  });

  it("test_流式Hook_非错误对象回退到默认文案且支持setError", async () => {
    const { result } = renderHook(() => useAiStream<string>());
    await act(async () => {
      await result.current.run(() => Promise.reject("boom"), { fallback: "生成失败，请重试" });
    });
    expect(result.current.error).toBe("生成失败，请重试");

    act(() => { result.current.setError("请先勾选确认"); });
    expect(result.current.error).toBe("请先勾选确认");
  });

  it("test_流式Hook_自定义取消文案与streamFailureMessage", async () => {
    const { result } = renderHook(() => useAiStream<string>());
    const task = (handlers: AiStreamHandlers) => new Promise<string>((_resolve, reject) => {
      handlers.signal.addEventListener("abort", () => reject(new Error("AbortError")));
    });
    let pending: Promise<string | null> = Promise.resolve(null);
    act(() => { pending = result.current.run(task, { fallback: "失败", cancel: "已停止生成" }); });
    await act(async () => {
      result.current.cancel();
      await pending;
    });
    await waitFor(() => expect(result.current.error).toBe("已停止生成"));

    expect(streamFailureMessage(new Error("x"), "失败", true)).toBe(STREAM_CANCELLED_MESSAGE);
    expect(streamFailureMessage(new Error("网络异常"), "失败")).toBe("网络异常");
    expect(streamFailureMessage(null, "失败")).toBe("失败");
  });
});
