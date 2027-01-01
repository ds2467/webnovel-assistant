import { useEffect, useRef, useState } from "react";
import {
  DETACHED_KIND_LABELS, boundsStorageKey, captureWindowBounds, parseDetachedMessage, viewSignalMessage,
  type DetachedKind, type DetachedSnapshot, type DetachedSpec,
} from "../lib/detached";
import { writePreference } from "../lib/preferences";

const HELLO_INTERVAL_MS = 700;
const CONNECT_TIMEOUT_MS = 8000;
// Once live, a silent host must degrade the "已同步" badge instead of lying.
const LIVE_PING_MS = 15000;
const LIVE_TIMEOUT_MS = 5000;

function updatedLabel(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

/**
 * P2-2：拆离窗口（只读快照）。
 * 不直接调用本地 API（避免吊销主窗口的页面令牌）：向主窗口发 hello / refresh，
 * 主窗口用 postMessage 推送快照；本窗口把自己的位置与尺寸记进浏览器缓存。
 */
export function DetachedWindow({ spec }: { spec: DetachedSpec }) {
  const kind: DetachedKind = spec.kind;
  const [snapshot, setSnapshot] = useState<DetachedSnapshot | null>(null);
  const [status, setStatus] = useState<"connecting" | "live" | "lost">("connecting");
  const liveRef = useRef(false);
  const hasOpener = typeof window !== "undefined" && Boolean(window.opener);
  const fallbackTitle = spec.title || DETACHED_KIND_LABELS[kind];

  useEffect(() => {
    document.title = `${fallbackTitle} · 拆离视图`;
    // 拆离页是独立窄窗：解除主工作台的 body 最小宽度限制。
    document.body.classList.add("is-detached");
    return () => {
      document.title = "拾墨 · 创作工作台";
      document.body.classList.remove("is-detached");
    };
  }, [fallbackTitle]);

  useEffect(() => {
    liveRef.current = false;
    const send = (type: "hello" | "refresh") => {
      try {
        window.opener?.postMessage(viewSignalMessage(kind, type), window.location.origin);
      } catch {
        // 主窗口已关闭时忽略；超时后界面会给出失联说明。
      }
    };
    const onMessage = (event: MessageEvent) => {
      // Only the window that opened this detached view may inject a snapshot;
      // origin alone would accept any same-origin tab.
      if (window.opener && event.source !== window.opener) return;
      if (typeof event.origin === "string" && event.origin && event.origin !== window.location.origin) return;
      const message = parseDetachedMessage(event.data);
      if (!message || message.from !== "host" || message.kind !== kind) return;
      liveRef.current = true;
      clearLostTimer();
      setSnapshot(message.snapshot);
      setStatus("live");
      document.title = `${message.snapshot.title} · 拆离视图`;
    };
    window.addEventListener("message", onMessage);

    let lostTimer: number | null = null;
    const clearLostTimer = () => {
      if (lostTimer !== null) {
        window.clearTimeout(lostTimer);
        lostTimer = null;
      }
    };
    const armLostTimer = () => {
      clearLostTimer();
      lostTimer = window.setTimeout(() => {
        lostTimer = null;
        if (liveRef.current) setStatus("lost");
      }, LIVE_TIMEOUT_MS);
    };

    const hello = window.setInterval(() => {
      if (liveRef.current) {
        window.clearInterval(hello);
        return;
      }
      send("hello");
    }, HELLO_INTERVAL_MS);
    const ping = window.setInterval(() => {
      if (!liveRef.current) return;
      send("refresh");
      armLostTimer();
    }, LIVE_PING_MS);
    const timeout = window.setTimeout(() => {
      if (!liveRef.current) setStatus("lost");
    }, CONNECT_TIMEOUT_MS);
    const onWake = () => {
      if (document.visibilityState === "hidden") return;
      send(liveRef.current ? "refresh" : "hello");
      if (liveRef.current) armLostTimer();
    };
    window.addEventListener("focus", onWake);
    document.addEventListener("visibilitychange", onWake);
    send("hello");

    return () => {
      window.removeEventListener("message", onMessage);
      window.clearInterval(hello);
      window.clearInterval(ping);
      window.clearTimeout(timeout);
      clearLostTimer();
      window.removeEventListener("focus", onWake);
      document.removeEventListener("visibilitychange", onWake);
    };
  }, [kind]);

  // 记住本窗口的位置与尺寸，下次主窗口「在新窗口打开」时按记忆的 bounds 打开。
  useEffect(() => {
    const save = () => {
      const bounds = captureWindowBounds(window);
      if (bounds) writePreference(boundsStorageKey(kind), JSON.stringify(bounds));
    };
    let timer = 0;
    const onResize = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(save, 250);
    };
    window.addEventListener("resize", onResize);
    window.addEventListener("pagehide", save);
    return () => {
      window.removeEventListener("resize", onResize);
      window.removeEventListener("pagehide", save);
      window.clearTimeout(timer);
    };
  }, [kind]);

  const focusMain = () => {
    try {
      window.opener?.focus?.();
    } catch {
      // 部分环境不允许聚焦 opener；忽略即可。
    }
  };

  return (
    <main className="detached-window" aria-label={`${DETACHED_KIND_LABELS[kind]}拆离视图`}>
      <header className="detached-head">
        <div className="detached-head-text">
          <p className="eyebrow">拆离视图 · 只读快照</p>
          <h1>{snapshot?.title ?? fallbackTitle}</h1>
          {snapshot?.subtitle && <p className="detached-subtitle">{snapshot.subtitle}</p>}
        </div>
        <div className="detached-head-actions">
          {snapshot && (
            <span className="detached-updated" role="status">
              主窗口更新于 {updatedLabel(snapshot.updatedAt)}
            </span>
          )}
          <button type="button" className="detached-focus" disabled={!hasOpener} onClick={focusMain}
            title={hasOpener ? "把主窗口切回前台" : "这个窗口不是从主窗口打开的"}>
            回到主窗口
          </button>
        </div>
      </header>

      {status === "connecting" && !snapshot && (
        <p className="detached-status" role="status">正在向主窗口请求最新快照…</p>
      )}
      {status === "lost" && (
        <p className="detached-status is-lost" role="alert">
          没有收到主窗口的快照。请确认主窗口仍然打开，并从主窗口的「在新窗口打开」重新拆离这个视图。
        </p>
      )}

      {snapshot && (
        <>
          <p className="detached-sync" role="status">
            {status === "live" ? "已与主窗口同步 · 只读" : "正在重新连接主窗口…"}
          </p>
          <div className="detached-sections">
            {snapshot.sections.map((section) => (
              <section key={section.id} className="detached-section" aria-label={section.title}>
                <h2>{section.title}</h2>
                {section.items.length === 0 ? (
                  <p className="detached-empty">{section.empty ?? "暂无内容。"}</p>
                ) : (
                  <ul className="detached-items">
                    {section.items.map((item) => (
                      <li key={item.id} className={`detached-item${item.tone ? ` is-${item.tone}` : ""}`}>
                        {item.badge && <span className="detached-badge">{item.badge}</span>}
                        <div className="detached-item-body">
                          <strong>{item.title}</strong>
                          {item.detail && <p>{item.detail}</p>}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            ))}
          </div>
          {snapshot.note && <footer className="detached-note">{snapshot.note}</footer>}
        </>
      )}
    </main>
  );
}
