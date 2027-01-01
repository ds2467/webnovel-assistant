/**
 * P2-2 拆离窗口的「主窗口侧」控制器：负责 window.open、推送只读快照、
 * 响应子窗口的 hello / refresh，并按记住的窗口 bounds 决定开窗位置与尺寸。
 * 与 React 解耦，方便在单测里用假的 window.open / postMessage 验证。
 */
import {
  boundsStorageKey, buildDetachedUrl, detachedWindowName, hostSnapshotMessage, parseDetachedMessage,
  parseWindowBounds, windowFeatures, type DetachedKind, type DetachedSnapshot, type DetachedSpec,
  type WindowBounds,
} from "./detached";
import { readPreference } from "./preferences";

export interface DetachedWindowHandle {
  closed: boolean;
  focus?: () => void;
  close?: () => void;
  /** Readable for same-origin windows: used to confirm a reused handle still shows the detached page. */
  location?: { href: string };
  postMessage: (message: unknown, targetOrigin: string) => void;
}

export interface DetachedHostEnv {
  openWindow?: (url: string, name: string, features: string) => DetachedWindowHandle | null;
  baseHref?: () => string;
  origin?: () => string;
  readBounds?: (kind: DetachedKind) => WindowBounds | null;
  screen?: () => { availWidth: number; availHeight: number; availLeft?: number; availTop?: number } | undefined;
}

export type DetachedOpenResult = { ok: true; reused: boolean } | { ok: false; blocked: true };

export interface DetachedHost {
  /** 打开（或聚焦已打开的）拆离窗口，并以给定快照作为首帧数据。 */
  open(spec: DetachedSpec, snapshot: DetachedSnapshot): DetachedOpenResult;
  /** 数据变化时调用：更新缓存并推给仍开着的同名窗口。 */
  publish(snapshot: DetachedSnapshot): void;
  /** 处理主窗口收到的 message 事件；返回子窗口的请求类型（供调用方按需补数据）。 */
  handleMessage(event: { origin?: string; source?: unknown; data?: unknown }): { kind: DetachedKind; type: "hello" | "refresh" } | null;
  isOpen(kind: DetachedKind): boolean;
  /** 测试与卸载用：丢弃已记录的子窗口句柄（不会关闭真实窗口）。 */
  forgetAll(): void;
  /** 向所有仍开着的子窗口重新推送当前快照。 */
  publishAll(): void;
}

export function createDetachedHost(env: DetachedHostEnv = {}): DetachedHost {
  const handles = new Map<DetachedKind, DetachedWindowHandle>();
  const snapshots = new Map<DetachedKind, DetachedSnapshot>();

  const openWindow = env.openWindow ?? ((url: string, name: string, features: string) => {
    if (typeof window === "undefined" || typeof window.open !== "function") return null;
    return window.open(url, name, features) as DetachedWindowHandle | null;
  });
  const baseHref = env.baseHref ?? (() => (typeof window === "undefined" ? "http://localhost/" : window.location.href));
  const origin = env.origin ?? (() => (typeof window === "undefined" ? "" : window.location.origin));
  const readBounds = env.readBounds ?? ((kind: DetachedKind) => parseWindowBounds(readPreference(boundsStorageKey(kind))));
  const screenOf = env.screen ?? (() => {
    if (typeof window === "undefined" || !window.screen) return undefined;
    const screen = window.screen as Screen & { availLeft?: number; availTop?: number };
    return {
      availWidth: screen.availWidth ?? 0, availHeight: screen.availHeight ?? 0,
      availLeft: screen.availLeft ?? 0, availTop: screen.availTop ?? 0,
    };
  });

  const deliver = (kind: DetachedKind): boolean => {
    const handle = handles.get(kind);
    if (!handle || handle.closed) {
      handles.delete(kind);
      return false;
    }
    const snapshot = snapshots.get(kind);
    if (!snapshot) return false;
    try {
      handle.postMessage(hostSnapshotMessage(kind, snapshot), origin());
      return true;
    } catch {
      return false;
    }
  };

  return {
    open(spec, snapshot) {
      snapshots.set(spec.kind, snapshot);
      const existing = handles.get(spec.kind);
      if (existing && !existing.closed) {
        // A reused handle may have navigated away from the detached page (reload
        // to the main app); messaging it would look successful but show nothing.
        let stillDetached = true;
        try {
          const href = existing.location?.href;
          if (typeof href === "string" && href) stillDetached = href.includes(`detached=${spec.kind}`);
        } catch {
          stillDetached = true;
        }
        if (stillDetached) {
          try {
            existing.focus?.();
          } catch {
            // 聚焦失败不影响快照推送。
          }
          deliver(spec.kind);
          return { ok: true, reused: true };
        }
        try {
          existing.close?.();
        } catch {
          // 关闭失败时下面会重新开窗覆盖句柄。
        }
        handles.delete(spec.kind);
      }
      const url = buildDetachedUrl(baseHref(), spec);
      const features = windowFeatures(spec.kind, readBounds(spec.kind), screenOf());
      let handle: DetachedWindowHandle | null = null;
      try {
        handle = openWindow(url, detachedWindowName(spec.kind), features);
      } catch {
        handle = null;
      }
      if (!handle) return { ok: false, blocked: true };
      handles.set(spec.kind, handle);
      return { ok: true, reused: false };
    },
    publish(snapshot) {
      snapshots.set(snapshot.kind, snapshot);
      deliver(snapshot.kind);
    },
    handleMessage(event) {
      const message = parseDetachedMessage(event.data);
      if (!message || message.from !== "view") return null;
      const currentOrigin = origin();
      // Strict allow-list: a message without a matching origin or source is not
      // from one of our own detached windows.
      if (!currentOrigin || event.origin !== currentOrigin) return null;
      const handle = handles.get(message.kind);
      if (!handle || handle.closed) return null;
      if (event.source !== (handle as unknown)) return null;
      if (message.type === "hello" || message.type === "refresh") deliver(message.kind);
      return { kind: message.kind, type: message.type };
    },
    isOpen(kind) {
      const handle = handles.get(kind);
      if (!handle) return false;
      if (handle.closed) {
        handles.delete(kind);
        return false;
      }
      return true;
    },
    forgetAll() {
      handles.clear();
      snapshots.clear();
    },
    publishAll() {
      for (const kind of Array.from(handles.keys())) deliver(kind);
    },
  };
}
