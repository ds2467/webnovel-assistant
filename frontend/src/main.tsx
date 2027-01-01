import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { DetachedWindow } from "./components/DetachedWindow";
import { initAppearance } from "./lib/appearance";
import { parseDetachedSpec } from "./lib/detached";
import "./styles.css";

// P2-3：首帧渲染前把主题 / 密度 / 界面字号写到 <html>，避免默认纸张闪一下。
initAppearance();

// P2-2：带 ?detached= 的窗口渲染拆离视图（只读快照），不重复启动整套 App 与登录/会话流程。
const detachedSpec = typeof window === "undefined" ? null : parseDetachedSpec(window.location.search);

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {detachedSpec ? <DetachedWindow spec={detachedSpec} /> : <App />}
  </React.StrictMode>,
);
