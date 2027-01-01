/**
 * 界面偏好（侧边栏折叠、右栏各工作面宽度）的持久化。
 *
 * 桌面壳的 WebView 以 private_mode + 随机端口运行，浏览器 localStorage 重启即清空，
 * 所以真正的持久层是后端 %LOCALAPPDATA%/ShimoWritingWorkbench/preferences.json：
 *  - 启动时 App 调 hydratePreferences() 把落盘的偏好灌进 localStorage 作为本次会话的同步缓存；
 *  - 用户改动时 writePreference() 先写缓存，再异步镜像到后端。
 * 未配置 sink（单测、纯浏览器预览）时只写 localStorage，行为与旧版一致。
 */
import type { WorkbenchApi } from "../api/client";
import type { UiPreferences } from "../types";
import { reapplyAppearance } from "./appearance";

export const NAV_COLLAPSED_KEY = "shimo.nav.collapsed";
export const GUIDE_DISMISSED_KEY = "shimo.guide.dismissed";
export const RAIL_WIDTH_PREFIX = "shimo.railWidth.";

type PreferenceUpdate = {
  navCollapsed?: boolean;
  guideDismissed?: boolean;
  railWidths?: Record<string, number>;
};
type Sink = (update: PreferenceUpdate) => void;

let sink: Sink | null = null;

/** 由 App 在启动阶段注入写后端的方法；只在 hydrate 成功后调用。 */
export function setPreferenceSink(api: WorkbenchApi): void {
  sink = (update) => {
    void api.savePreferences(update).catch(() => {
      // 同步失败只影响下次启动的默认值，不打断当前操作。
    });
  };
}

export function clearPreferenceSink(): void {
  sink = null;
}

/** 账号切换时清掉上一个账号留在这台电脑浏览器里的界面偏好缓存。 */
export function resetLocalPreferencesCache(): void {
  try {
    const keys: string[] = [];
    for (let index = 0; index < window.localStorage.length; index += 1) {
      const key = window.localStorage.key(index);
      if (key !== null && isPreferenceKey(key)) keys.push(key);
    }
    for (const key of keys) window.localStorage.removeItem(key);
  } catch {
    // 缓存不可用时无需清理。
  }
  // 清掉缓存还不够：外观模块有内存缓存并负责写 <html data-*>，不重刷的话
  // 同一会话里界面仍是上一个账号的主题 / 密度 / 字号。
  reapplyAppearance();
}

// Single registry shared by every preference writer: keeping it in one place is
// why account switching no longer forgets newly added keys (tabs, appearance…).
const PREFERENCE_KEYS = new Set([
  NAV_COLLAPSED_KEY,
  GUIDE_DISMISSED_KEY,
  "shimo:focus-settings",
  "shimo:editor-enhance",
  "shimo.shortcuts",
  "shimo.left.mode",
  "shimo.theme",
  "shimo.density",
  "shimo.ui.scale",
  "shimo.works.sort",
  "shimo.works.layout",
  "shimo.library.groupOrder",
]);
const PREFERENCE_PREFIXES = [
  RAIL_WIDTH_PREFIX,
  "shimo.tabs.",
  "shimo.window.bounds.", // 拆离窗口记忆位置，见 lib/detached.ts
];

function isPreferenceKey(key: string): boolean {
  if (PREFERENCE_KEYS.has(key)) return true;
  return PREFERENCE_PREFIXES.some((prefix) => key.startsWith(prefix));
}

export function readPreference(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

/** Read a cached string list, tolerating corrupted or foreign values. */
export function readStringArrayPreference(key: string): string[] {
  const raw = readPreference(key);
  if (!raw) return [];
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((item): item is string => typeof item === "string");
  } catch {
    return [];
  }
}

export function writePreference(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // 缓存写不进也不影响本次会话的内存态。
  }
  if (!sink) return;
  if (key === NAV_COLLAPSED_KEY) {
    sink({ navCollapsed: value === "1" });
    return;
  }
  if (key === GUIDE_DISMISSED_KEY) {
    sink({ guideDismissed: value === "1" });
    return;
  }
  if (key.startsWith(RAIL_WIDTH_PREFIX)) {
    const tab = key.slice(RAIL_WIDTH_PREFIX.length);
    const width = Number(value);
    if (tab && Number.isFinite(width)) sink({ railWidths: { [tab]: Math.round(width) } });
  }
}

/** 把后端落盘的偏好灌进本次会话的同步缓存（在界面首次渲染之前调用）。 */
export function hydratePreferences(prefs: UiPreferences): void {
  try {
    if (typeof prefs.navCollapsed === "boolean") {
      window.localStorage.setItem(NAV_COLLAPSED_KEY, prefs.navCollapsed ? "1" : "0");
    }
    if (typeof prefs.guideDismissed === "boolean") {
      window.localStorage.setItem(GUIDE_DISMISSED_KEY, prefs.guideDismissed ? "1" : "0");
    }
    for (const [tab, width] of Object.entries(prefs.railWidths ?? {})) {
      if (Number.isFinite(width)) {
        window.localStorage.setItem(RAIL_WIDTH_PREFIX + tab, String(width));
      }
    }
  } catch {
    // 缓存不可用时界面按默认值渲染，不影响使用。
  }
}