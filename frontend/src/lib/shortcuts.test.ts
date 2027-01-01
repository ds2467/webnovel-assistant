import { beforeEach, expect, it } from "vitest";
import {
  bindingFromEvent, findShortcutConflict, formatBinding, isCustomShortcut, matchShortcut,
  resetAllShortcuts, resetShortcut, resolveShortcut, setShortcut, shortcutHint,
} from "./shortcuts";

beforeEach(() => localStorage.clear());

it("test_快捷键默认绑定与旧版一致", () => {
  expect(formatBinding(resolveShortcut("palette"))).toBe("Ctrl K");
  expect(formatBinding(resolveShortcut("today"))).toBe("Ctrl J");
  expect(formatBinding(resolveShortcut("focus"))).toBe("Ctrl Shift F");
  expect(formatBinding(resolveShortcut("snapshot"))).toBe("Ctrl Alt S");
  expect(formatBinding(resolveShortcut("highlight"))).toBe("Ctrl Shift H");
  expect(formatBinding(resolveShortcut("prevChapter"))).toBe("Alt ↑");
  expect(formatBinding(resolveShortcut("nextChapter"))).toBe("Alt ↓");
  expect(shortcutHint("today")).toBe("Ctrl J");
});

it("test_按组合键可改绑并持久化_恢复默认后清掉覆盖", () => {
  expect(setShortcut("today", { ctrl: true, shift: false, alt: true, key: "t" })).toBe(true);
  expect(formatBinding(resolveShortcut("today"))).toBe("Ctrl Alt T");
  expect(isCustomShortcut("today")).toBe(true);
  expect(localStorage.getItem("shimo.shortcuts")).toContain("today");
  resetShortcut("today");
  expect(formatBinding(resolveShortcut("today"))).toBe("Ctrl J");
  expect(isCustomShortcut("today")).toBe(false);
});

it("test_快捷键冲突检测_与默认或其他自定义冲突", () => {
  const next = { ctrl: true, shift: true, alt: false, key: "f" };
  expect(findShortcutConflict("today", next)?.id).toBe("focus");
  expect(findShortcutConflict("focus", next)).toBeNull();
  // 把 focus 改到 Ctrl Alt P 后，highlight 想用 Ctrl Alt P 也会被提示冲突。
  setShortcut("focus", { ctrl: true, shift: false, alt: true, key: "p" });
  expect(findShortcutConflict("highlight", { ctrl: true, shift: false, alt: true, key: "p" })?.id).toBe("focus");
});

it("test_非法绑定被拒_至少需要Ctrl或Alt", () => {
  expect(setShortcut("today", { ctrl: false, shift: false, alt: false, key: "j" })).toBe(false);
  expect(setShortcut("today", { ctrl: true, shift: false, alt: false, key: "Escape" })).toBe(false);
  expect(formatBinding(resolveShortcut("today"))).toBe("Ctrl J");
});

it("test_事件匹配_组合键与方向键", () => {
  const base = { ctrlKey: false, metaKey: false, shiftKey: false, altKey: false };
  expect(matchShortcut({ ...base, ctrlKey: true, key: "k" })).toBe("palette");
  expect(matchShortcut({ ...base, ctrlKey: true, shiftKey: true, key: "F" })).toBe("focus");
  expect(matchShortcut({ ...base, altKey: true, key: "ArrowUp" })).toBe("prevChapter");
  expect(matchShortcut({ ...base, ctrlKey: true, shiftKey: true, altKey: true, key: "f" })).toBeNull();
  // 改绑后旧组合键不再命中，新组合键命中。
  setShortcut("today", { ctrl: true, shift: false, alt: true, key: "g" });
  expect(matchShortcut({ ...base, ctrlKey: true, key: "j" })).toBeNull();
  expect(matchShortcut({ ...base, ctrlKey: true, altKey: true, key: "g" })).toBe("today");
});

it("test_按键录制_忽略纯修饰键并统一小写", () => {
  expect(bindingFromEvent({ ctrlKey: true, shiftKey: false, altKey: false, key: "Control" })).toBeNull();
  expect(bindingFromEvent({ ctrlKey: false, shiftKey: true, altKey: false, key: "H" })).toBeNull();
  expect(bindingFromEvent({ ctrlKey: true, shiftKey: true, altKey: false, key: "H" }))
    .toEqual({ ctrl: true, shift: true, alt: false, key: "h" });
  expect(bindingFromEvent({ ctrlKey: false, shiftKey: false, altKey: true, key: "ArrowDown" }))
    .toEqual({ ctrl: false, shift: false, alt: true, key: "arrowdown" });
});

it("test_全部恢复默认", () => {
  setShortcut("today", { ctrl: true, shift: false, alt: true, key: "t" });
  setShortcut("palette", { ctrl: true, shift: false, alt: false, key: "p" });
  resetAllShortcuts();
  expect(formatBinding(resolveShortcut("today"))).toBe("Ctrl J");
  expect(formatBinding(resolveShortcut("palette"))).toBe("Ctrl K");
});
