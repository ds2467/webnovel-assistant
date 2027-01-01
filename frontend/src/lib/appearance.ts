/**
 * P2-3 外观个性化：主题 / 密度 / 界面字号。
 *
 * 与纸张默认值保持一致的前提下，提供两套低刺激主题（护眼 / 夜读）、
 * 紧凑与舒适两档密度，以及小 / 中 / 大三档界面字号。
 * 偏好写入 localStorage（经 preferences 工具），值落在 <html data-theme/data-density/data-ui-scale>，
 * 具体样式在 styles.css 的「P2-3 主题 / 密度 / 界面字号」块里定义。
 */
import { useSyncExternalStore } from "react";
import { readPreference, writePreference } from "./preferences";

export type AppTheme = "paper" | "eye" | "night";
export type Density = "comfortable" | "compact";
export type UiScale = "sm" | "md" | "lg";

export interface AppearanceSettings {
  theme: AppTheme;
  density: Density;
  uiScale: UiScale;
}

export const APP_THEMES: readonly { key: AppTheme; label: string; detail: string }[] = [
  { key: "paper", label: "纸张", detail: "默认 · 暖纸墨色" },
  { key: "eye", label: "护眼", detail: "柔绿纸面" },
  { key: "night", label: "夜读", detail: "低刺激深色" },
];

export const DENSITIES: readonly { key: Density; label: string; detail: string }[] = [
  { key: "comfortable", label: "舒适", detail: "默认间距" },
  { key: "compact", label: "紧凑", detail: "压缩面板与工具栏间距" },
];

export const UI_SCALES: readonly { key: UiScale; label: string; detail: string }[] = [
  { key: "sm", label: "小", detail: "0.92×" },
  { key: "md", label: "中", detail: "1×" },
  { key: "lg", label: "大", detail: "1.08×" },
];

export const DEFAULT_APPEARANCE: AppearanceSettings = {
  theme: "paper", density: "comfortable", uiScale: "md",
};

const KEYS: Record<keyof AppearanceSettings, string> = {
  theme: "shimo.theme",
  density: "shimo.density",
  uiScale: "shimo.ui.scale",
};

function pick<T extends string>(value: string | null, allowed: readonly T[], fallback: T): T {
  return value !== null && (allowed as readonly string[]).includes(value) ? (value as T) : fallback;
}

export function loadAppearance(): AppearanceSettings {
  return {
    theme: pick(readPreference(KEYS.theme), APP_THEMES.map((item) => item.key), DEFAULT_APPEARANCE.theme),
    density: pick(readPreference(KEYS.density), DENSITIES.map((item) => item.key), DEFAULT_APPEARANCE.density),
    uiScale: pick(readPreference(KEYS.uiScale), UI_SCALES.map((item) => item.key), DEFAULT_APPEARANCE.uiScale),
  };
}

/** 把当前外观写到 <html> 上，由 CSS 块接管具体样式。 */
export function applyAppearance(settings: AppearanceSettings): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.dataset.theme = settings.theme;
  root.dataset.density = settings.density;
  root.dataset.uiScale = settings.uiScale;
}

let current: AppearanceSettings | null = null;
const listeners = new Set<() => void>();

export function getAppearance(): AppearanceSettings {
  if (!current) current = loadAppearance();
  return current;
}

export function setAppearance(patch: Partial<AppearanceSettings>): AppearanceSettings {
  current = { ...getAppearance(), ...patch };
  writePreference(KEYS.theme, current.theme);
  writePreference(KEYS.density, current.density);
  writePreference(KEYS.uiScale, current.uiScale);
  applyAppearance(current);
  for (const listener of listeners) listener();
  return current;
}

export function resetAppearance(): AppearanceSettings {
  return setAppearance({ ...DEFAULT_APPEARANCE });
}

/** 启动时调用：读偏好并写 <html data-*>，避免首帧闪回默认外观。 */
export function initAppearance(): AppearanceSettings {
  current = loadAppearance();
  applyAppearance(current);
  return current;
}

/** 账号切换 / 测试隔离：丢弃内存缓存，下次读取重新走 localStorage。 */
export function resetAppearanceCache(): void {
  current = null;
}

/**
 * 偏好缓存被整体清空（登出 / 换账号）之后调用：丢弃内存里的外观，
 * 按清理后的偏好（即默认外观）重刷 <html data-*> 并通知订阅者。
 * 只清 localStorage 是不够的——内存缓存和根元素属性还原样留着上一账号的值。
 */
export function reapplyAppearance(): AppearanceSettings {
  current = loadAppearance();
  applyAppearance(current);
  for (const listener of listeners) listener();
  return current;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export function useAppearance(): [AppearanceSettings, (patch: Partial<AppearanceSettings>) => void] {
  const settings = useSyncExternalStore(subscribe, getAppearance, getAppearance);
  const update = (patch: Partial<AppearanceSettings>) => { setAppearance(patch); };
  return [settings, update];
}
