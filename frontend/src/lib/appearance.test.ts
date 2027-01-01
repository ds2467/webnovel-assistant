import { beforeEach, expect, it } from "vitest";
import {
  DEFAULT_APPEARANCE, applyAppearance, loadAppearance, resetAppearance, resetAppearanceCache, setAppearance,
} from "./appearance";
import { resetLocalPreferencesCache } from "./preferences";

beforeEach(() => {
  localStorage.clear();
  resetAppearanceCache();
  delete document.documentElement.dataset.theme;
  delete document.documentElement.dataset.density;
  delete document.documentElement.dataset.uiScale;
});

it("test_外观默认值_纸张舒适中号", () => {
  expect(loadAppearance()).toEqual(DEFAULT_APPEARANCE);
  expect(DEFAULT_APPEARANCE).toEqual({ theme: "paper", density: "comfortable", uiScale: "md" });
});

it("test_外观切换_写入偏好并落到根元素", () => {
  const next = setAppearance({ theme: "night", density: "compact", uiScale: "lg" });
  expect(next).toEqual({ theme: "night", density: "compact", uiScale: "lg" });
  expect(document.documentElement.dataset.theme).toBe("night");
  expect(document.documentElement.dataset.density).toBe("compact");
  expect(document.documentElement.dataset.uiScale).toBe("lg");
  expect(localStorage.getItem("shimo.theme")).toBe("night");
  expect(localStorage.getItem("shimo.density")).toBe("compact");
  expect(localStorage.getItem("shimo.ui.scale")).toBe("lg");
});

it("test_外观读取_非法偏好回退默认", () => {
  localStorage.setItem("shimo.theme", "neon");
  localStorage.setItem("shimo.density", "airy");
  localStorage.setItem("shimo.ui.scale", "huge");
  expect(loadAppearance()).toEqual(DEFAULT_APPEARANCE);
});

it("test_外观恢复默认_清掉非默认主题与密度", () => {
  applyAppearance({ theme: "night", density: "compact", uiScale: "sm" });
  const back = resetAppearance();
  expect(back).toEqual(DEFAULT_APPEARANCE);
  expect(document.documentElement.dataset.theme).toBe("paper");
  expect(document.documentElement.dataset.density).toBe("comfortable");
  expect(document.documentElement.dataset.uiScale).toBe("md");
});

it("test_外观_账号切换清理偏好后同一会话即恢复默认外观", () => {
  setAppearance({ theme: "night", density: "compact", uiScale: "lg" });
  expect(document.documentElement.dataset.theme).toBe("night");

  // 登出 / 换账号只调用 resetLocalPreferencesCache：被清掉的外观键必须立刻生效，
  // 不能因为外观模块的内存缓存把上一个账号的主题留在界面上。
  resetLocalPreferencesCache();

  expect(localStorage.getItem("shimo.theme")).toBeNull();
  expect(document.documentElement.dataset.theme).toBe("paper");
  expect(document.documentElement.dataset.density).toBe("comfortable");
  expect(document.documentElement.dataset.uiScale).toBe("md");
  expect(loadAppearance()).toEqual(DEFAULT_APPEARANCE);
});
