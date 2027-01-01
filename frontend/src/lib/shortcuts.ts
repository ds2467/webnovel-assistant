/**
 * P2-3 快捷键注册表：默认绑定、用户自定义、冲突检测与事件匹配。
 *
 * 默认值保持与旧版硬编码一致（Ctrl K 命令面板 / Ctrl J 今日页 / Ctrl Shift F 专注 等），
 * 用户改过的绑定以 JSON 存在 localStorage 的 shimo.shortcuts；未改的项始终跟随默认值。
 * 匹配时把 Meta 视作 Ctrl，方便 macOS 键盘；组合键要求 Ctrl / Alt 至少其一。
 */
import { readPreference, writePreference } from "./preferences";

export interface ShortcutBinding {
  ctrl: boolean;
  shift: boolean;
  alt: boolean;
  /** 小写键名：字母 / 数字 / 标点，或 arrowup / arrowdown / arrowleft / arrowright。 */
  key: string;
}

export type ShortcutGroup = "视图" | "编辑器" | "导航" | "项目";

export interface ShortcutDef {
  id: string;
  label: string;
  group: ShortcutGroup;
  defaults: ShortcutBinding;
}

const STORAGE_KEY = "shimo.shortcuts";

const binding = (ctrl: boolean, shift: boolean, alt: boolean, key: string): ShortcutBinding => ({
  ctrl, shift, alt, key,
});

export const SHORTCUT_DEFS: readonly ShortcutDef[] = [
  { id: "palette", label: "命令面板", group: "视图", defaults: binding(true, false, false, "k") },
  { id: "today", label: "今日页 / 回到正文", group: "视图", defaults: binding(true, false, false, "j") },
  { id: "focus", label: "专注写作", group: "视图", defaults: binding(true, true, false, "f") },
  { id: "snapshot", label: "创建版本快照", group: "项目", defaults: binding(true, false, true, "s") },
  { id: "highlight", label: "行内高亮浮卡", group: "编辑器", defaults: binding(true, true, false, "h") },
  { id: "typewriter", label: "打字机滚动", group: "编辑器", defaults: binding(true, true, false, "t") },
  { id: "markdown", label: "Markdown 即时预览", group: "编辑器", defaults: binding(true, true, false, "m") },
  { id: "paragraph", label: "段落聚焦", group: "编辑器", defaults: binding(true, true, false, "p") },
  { id: "hud", label: "字数 HUD", group: "编辑器", defaults: binding(true, true, false, "u") },
  { id: "prevChapter", label: "上一章", group: "导航", defaults: binding(false, false, true, "arrowup") },
  { id: "nextChapter", label: "下一章", group: "导航", defaults: binding(false, false, true, "arrowdown") },
];

const NAMED_KEYS = new Set(["arrowup", "arrowdown", "arrowleft", "arrowright"]);
const MODIFIER_KEYS = new Set(["control", "shift", "alt", "meta", "os"]);
const KEY_LABELS: Record<string, string> = {
  arrowup: "↑", arrowdown: "↓", arrowleft: "←", arrowright: "→", " ": "Space",
};

export function shortcutDef(id: string): ShortcutDef | undefined {
  return SHORTCUT_DEFS.find((item) => item.id === id);
}

function validKey(key: string): boolean {
  return NAMED_KEYS.has(key) || key.length === 1;
}

function sanitize(value: unknown): ShortcutBinding | null {
  if (!value || typeof value !== "object") return null;
  const raw = value as Record<string, unknown>;
  const key = typeof raw.key === "string" ? raw.key.toLowerCase() : "";
  if (!validKey(key)) return null;
  const ctrl = Boolean(raw.ctrl);
  const shift = Boolean(raw.shift);
  const alt = Boolean(raw.alt);
  if (!ctrl && !alt) return null;
  return { ctrl, shift, alt, key };
}

// Parsed overrides cached against the raw stored string: `matchShortcut` runs
// for every keystroke, and re-parsing JSON there was pure overhead.
let cachedRaw: string | null = null;
let cachedOverrides: Record<string, ShortcutBinding> = {};

/** 仅返回与默认值不同、且结构合法的覆盖项。 */
export function loadShortcutOverrides(): Record<string, ShortcutBinding> {
  const raw = readPreference(STORAGE_KEY) ?? "";
  if (raw === cachedRaw) return cachedOverrides;
  cachedRaw = raw;
  cachedOverrides = {};
  if (!raw) return cachedOverrides;
  try {
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    if (!parsed || typeof parsed !== "object") return cachedOverrides;
    const result: Record<string, ShortcutBinding> = {};
    for (const def of SHORTCUT_DEFS) {
      const next = sanitize(parsed[def.id]);
      if (next && !sameBinding(next, def.defaults)) result[def.id] = next;
    }
    cachedOverrides = result;
  } catch {
    cachedOverrides = {};
  }
  return cachedOverrides;
}

function saveShortcutOverrides(overrides: Record<string, ShortcutBinding>): void {
  cachedRaw = null;
  if (Object.keys(overrides).length === 0) {
    writePreference(STORAGE_KEY, "");
    return;
  }
  writePreference(STORAGE_KEY, JSON.stringify(overrides));
}

export function sameBinding(left: ShortcutBinding, right: ShortcutBinding): boolean {
  return left.ctrl === right.ctrl && left.shift === right.shift
    && left.alt === right.alt && left.key === right.key;
}

export function resolveShortcut(id: string): ShortcutBinding {
  const def = shortcutDef(id);
  if (!def) return binding(false, false, false, "");
  return loadShortcutOverrides()[id] ?? def.defaults;
}

export function isCustomShortcut(id: string): boolean {
  return Boolean(loadShortcutOverrides()[id]);
}

/** 与其他动作（含其默认值或已改绑定）冲突时返回对方定义。 */
export function findShortcutConflict(id: string, candidate: ShortcutBinding): ShortcutDef | null {
  for (const def of SHORTCUT_DEFS) {
    if (def.id === id) continue;
    if (sameBinding(resolveShortcut(def.id), candidate)) return def;
  }
  return null;
}

/** 保存自定义绑定；与自身默认相同则清除覆盖。返回是否保存成功。 */
export function setShortcut(id: string, next: ShortcutBinding): boolean {
  const def = shortcutDef(id);
  const clean = sanitize(next);
  if (!def || !clean) return false;
  const overrides = loadShortcutOverrides();
  if (sameBinding(clean, def.defaults)) delete overrides[id];
  else overrides[id] = clean;
  saveShortcutOverrides(overrides);
  return true;
}

export function resetShortcut(id: string): void {
  const overrides = loadShortcutOverrides();
  delete overrides[id];
  saveShortcutOverrides(overrides);
}

export function resetAllShortcuts(): void {
  saveShortcutOverrides({});
}

/** 把键盘事件转成绑定；只按修饰键或缺少 Ctrl/Alt 时返回 null（不构成合法快捷键）。 */
export function bindingFromEvent(event: {
  ctrlKey: boolean; metaKey?: boolean; shiftKey: boolean; altKey: boolean; key: string;
}): ShortcutBinding | null {
  const key = event.key.toLowerCase();
  if (MODIFIER_KEYS.has(key) || key === "escape" || key === "tab") return null;
  if (!validKey(key)) return null;
  const ctrl = event.ctrlKey || Boolean(event.metaKey);
  if (!ctrl && !event.altKey) return null;
  return { ctrl, shift: event.shiftKey, alt: event.altKey, key };
}

export function matchesBinding(event: {
  ctrlKey: boolean; metaKey?: boolean; shiftKey: boolean; altKey: boolean; key: string;
}, target: ShortcutBinding): boolean {
  const ctrl = event.ctrlKey || Boolean(event.metaKey);
  return ctrl === target.ctrl
    && event.shiftKey === target.shift
    && event.altKey === target.alt
    && event.key.toLowerCase() === target.key;
}

/** 返回该事件触发的动作 id；没有匹配项时返回 null。 */
export function matchShortcut(event: {
  ctrlKey: boolean; metaKey?: boolean; shiftKey: boolean; altKey: boolean; key: string;
}): string | null {
  for (const def of SHORTCUT_DEFS) {
    if (matchesBinding(event, resolveShortcut(def.id))) return def.id;
  }
  return null;
}

export function formatBinding(target: ShortcutBinding): string {
  const parts: string[] = [];
  if (target.ctrl) parts.push("Ctrl");
  if (target.alt) parts.push("Alt");
  if (target.shift) parts.push("Shift");
  parts.push(KEY_LABELS[target.key] ?? (target.key.length === 1 ? target.key.toUpperCase() : target.key));
  return parts.join(" ");
}

/** 默认提示文案（如命令面板 shortcut 字段）：随用户自定义而变。 */
export function shortcutHint(id: string, fallback = ""): string {
  const def = shortcutDef(id);
  return def ? formatBinding(resolveShortcut(id)) : fallback;
}
