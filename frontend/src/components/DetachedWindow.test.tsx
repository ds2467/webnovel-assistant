import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DetachedWindow } from "./DetachedWindow";
import { DETACHED_BOUNDS_PREFIX, buildReviewSnapshot, hostSnapshotMessage, viewSignalMessage, type DetachedSpec } from "../lib/detached";

const spec: DetachedSpec = {
  kind: "review", projectId: "p-1", projectName: "霜落长河",
  chapterId: "c-1", chapterTitle: "玉佩里的温度", title: "复盘与质检",
};

const snapshot = buildReviewSnapshot({
  projectName: "霜落长河", chapterOrder: 3, chapterTitle: "玉佩里的温度",
  notes: [{
    id: "n-1", chapterId: "c-1", author: "编辑", quote: "「你走。」他说。", body: "对白节奏很好。",
    status: "open", createdAt: "", updatedAt: "",
  }],
  pending: { candidates: 1, recovery: 0, conflicts: 0, memoryPending: 0 },
  consistency: null,
  now: "2026-12-14T03:30:00Z",
});

function installOpener(focus = vi.fn()): { postMessage: ReturnType<typeof vi.fn>; focus: ReturnType<typeof vi.fn> } {
  const opener = { postMessage: vi.fn(), focus };
  Object.defineProperty(window, "opener", { value: opener, configurable: true, writable: true });
  return opener;
}

beforeEach(() => localStorage.clear());
afterEach(() => {
  Object.defineProperty(window, "opener", { value: null, configurable: true, writable: true });
  document.body.classList.remove("is-detached");
});

it("test_拆离窗口_向主窗口请求快照并渲染只读内容", async () => {
  const opener = installOpener();
  render(<DetachedWindow spec={spec} />);
  expect(screen.getByRole("status")).toHaveTextContent("正在向主窗口请求最新快照…");
  expect(document.body.classList.contains("is-detached")).toBe(true);
  expect(opener.postMessage).toHaveBeenCalledWith(viewSignalMessage("review", "hello"), window.location.origin);
  expect(opener.postMessage.mock.calls[0][0]).toMatchObject({ channel: "shimo-detached", from: "view", type: "hello", kind: "review" });

  act(() => {
    window.dispatchEvent(new MessageEvent("message", {
      origin: window.location.origin,
      // A real host pushes from the opener; the window now verifies the source.
      source: opener as unknown as Window,
      data: hostSnapshotMessage("review", snapshot),
    }));
  });
  expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("复盘与质检 · 第 3 章 玉佩里的温度");
  expect(screen.getByText("霜落长河 · 1 条批注待处理")).toBeInTheDocument();
  expect(screen.getByText("已与主窗口同步 · 只读")).toBeInTheDocument();
  expect(screen.getByText("对白节奏很好。")).toBeInTheDocument();
  expect(screen.getByText("待处理")).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "本章批注（1）" })).toBeInTheDocument();
  expect(screen.getByText(/这里是主窗口的只读快照/)).toBeInTheDocument();

  // 异源消息与非本类拆离的快照一律忽略
  act(() => {
    window.dispatchEvent(new MessageEvent("message", {
      origin: "https://evil.example", data: hostSnapshotMessage("review", { ...snapshot, title: "伪造" }),
    }));
    window.dispatchEvent(new MessageEvent("message", {
      origin: window.location.origin, data: hostSnapshotMessage("assistant", { ...snapshot, kind: "assistant" }),
    }));
  });
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("复盘与质检 · 第 3 章 玉佩里的温度");

  // 回到主窗口：聚焦 opener
  await userEvent.click(screen.getByRole("button", { name: "回到主窗口" }));
  expect(opener.focus).toHaveBeenCalledTimes(1);
});

it("test_拆离窗口_主窗口无响应时给出失联说明且不展示假内容", () => {
  vi.useFakeTimers();
  try {
    installOpener();
    render(<DetachedWindow spec={spec} />);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    act(() => { vi.advanceTimersByTime(8000); });
    expect(screen.getByRole("alert")).toHaveTextContent("没有收到主窗口的快照");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("复盘与质检");
    expect(screen.queryByRole("region", { name: "本章批注（1）" })).not.toBeInTheDocument();
  } finally {
    vi.useRealTimers();
  }
});

it("test_拆离窗口_无opener时回到主窗口禁用且记住窗口bounds", () => {
  Object.defineProperty(window, "opener", { value: null, configurable: true, writable: true });
  Object.defineProperty(window, "screenX", { value: 120, configurable: true });
  Object.defineProperty(window, "screenY", { value: 90, configurable: true });
  Object.defineProperty(window, "outerWidth", { value: 820, configurable: true });
  Object.defineProperty(window, "outerHeight", { value: 900, configurable: true });
  render(<DetachedWindow spec={spec} />);
  expect(screen.getByRole("button", { name: "回到主窗口" })).toBeDisabled();
  act(() => { window.dispatchEvent(new Event("pagehide")); });
  expect(JSON.parse(localStorage.getItem(`${DETACHED_BOUNDS_PREFIX}review`) ?? "null"))
    .toEqual({ left: 120, top: 90, width: 820, height: 900 });
  // 拆离页祖先没有可聚焦的 opener 不报错
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});
