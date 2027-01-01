import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import {
  clearPreferenceSink,
  hydratePreferences,
  NAV_COLLAPSED_KEY,
  RAIL_WIDTH_PREFIX,
  readPreference,
  resetLocalPreferencesCache,
  setPreferenceSink,
  writePreference,
} from "./preferences";

beforeEach(() => window.localStorage.clear());
afterEach(() => clearPreferenceSink());

it("test_界面偏好_从后端偏好灌入本地缓存", () => {
  hydratePreferences({ navCollapsed: true, railWidths: { draft: 420, review: 360 } });
  expect(readPreference(NAV_COLLAPSED_KEY)).toBe("1");
  expect(readPreference(`${RAIL_WIDTH_PREFIX}draft`)).toBe("420");
  expect(readPreference(`${RAIL_WIDTH_PREFIX}review`)).toBe("360");

  hydratePreferences({ navCollapsed: null, railWidths: {} });
  expect(readPreference(NAV_COLLAPSED_KEY)).toBe("1");
});

it("test_界面偏好_账号切换清理本账号缓存但保留无关键", () => {
  hydratePreferences({ navCollapsed: true, guideDismissed: true, railWidths: { draft: 420 } });
  window.localStorage.setItem("shimo.unrelated", "keep");
  resetLocalPreferencesCache();
  expect(readPreference(NAV_COLLAPSED_KEY)).toBeNull();
  expect(readPreference("shimo.guide.dismissed")).toBeNull();
  expect(readPreference(`${RAIL_WIDTH_PREFIX}draft`)).toBeNull();
  expect(readPreference("shimo.unrelated")).toBe("keep");
});

it("test_界面偏好_账号切换清理新增的外观与标签缓存", () => {
  window.localStorage.setItem("shimo.left.mode", "library");
  window.localStorage.setItem("shimo.theme", "ink");
  window.localStorage.setItem("shimo.tabs.p-1", JSON.stringify(["c-1"]));
  window.localStorage.setItem("shimo.window.bounds.review", JSON.stringify({ left: 1, top: 2, width: 700, height: 800 }));
  window.localStorage.setItem("shimo.unrelated", "keep");
  resetLocalPreferencesCache();
  expect(readPreference("shimo.left.mode")).toBeNull();
  expect(readPreference("shimo.theme")).toBeNull();
  expect(readPreference("shimo.tabs.p-1")).toBeNull();
  expect(readPreference("shimo.window.bounds.review")).toBeNull();
  expect(readPreference("shimo.unrelated")).toBe("keep");
});

it("test_界面偏好_改动同时写缓存并回写后端", () => {
  const savePreferences = vi.fn().mockResolvedValue({ navCollapsed: false, railWidths: {} });
  setPreferenceSink({ savePreferences } as unknown as WorkbenchApi);

  writePreference(NAV_COLLAPSED_KEY, "0");
  expect(readPreference(NAV_COLLAPSED_KEY)).toBe("0");
  expect(savePreferences).toHaveBeenCalledWith({ navCollapsed: false });

  writePreference(`${RAIL_WIDTH_PREFIX}continue`, "388.4");
  expect(readPreference(`${RAIL_WIDTH_PREFIX}continue`)).toBe("388.4");
  expect(savePreferences).toHaveBeenCalledWith({ railWidths: { continue: 388 } });

  writePreference("shimo.unrelated", "x");
  expect(readPreference("shimo.unrelated")).toBe("x");
  expect(savePreferences).toHaveBeenCalledTimes(2);
});

it("test_界面偏好_未注入后端时只写本地缓存且回写失败不抛出", () => {
  writePreference(NAV_COLLAPSED_KEY, "1");
  expect(readPreference(NAV_COLLAPSED_KEY)).toBe("1");

  const savePreferences = vi.fn().mockRejectedValue(new Error("offline"));
  setPreferenceSink({ savePreferences } as unknown as WorkbenchApi);
  expect(() => writePreference(`${RAIL_WIDTH_PREFIX}outline`, "300")).not.toThrow();
  expect(savePreferences).toHaveBeenCalledWith({ railWidths: { outline: 300 } });
  expect(readPreference(`${RAIL_WIDTH_PREFIX}outline`)).toBe("300");
});