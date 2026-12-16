import { useCallback, useEffect, useState } from "react";

/**
 * 右栏助手槽的两个并存页签：查（检索）与 AI 助手（候选草稿）。
 * 与 scope 的 ToolKey 对应，但用固定的二元结构表达「并存、可各自记忆」。
 */
export type RailTab = "materials" | "draft";

const TAB_ORDER: readonly RailTab[] = ["materials", "draft"];
const MIN_WIDTH = 220;
const MAX_WIDTH = 560;
const DEFAULT_WIDTH = 292;
const STORAGE_PREFIX = "shimo.railWidth.";

function clamp(width: number): number {
  return Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, Math.round(width)));
}

function readStored(tab: RailTab): number {
  try {
    const raw = window.localStorage.getItem(STORAGE_PREFIX + tab);
    if (raw === null) return DEFAULT_WIDTH;
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? clamp(parsed) : DEFAULT_WIDTH;
  } catch {
    return DEFAULT_WIDTH;
  }
}

/** 页签顺序、当前页签、以及按页签各自记忆的拖拽宽度。 */
export function useAssistantRail(available: readonly RailTab[]) {
  const tabs = TAB_ORDER.filter((tab) => available.includes(tab));
  const [active, setActive] = useState<RailTab>(tabs[0] ?? "materials");
  const [widths, setWidths] = useState<Record<RailTab, number>>(() => ({
    materials: readStored("materials"),
    draft: readStored("draft"),
  }));

  // 开关变化导致当前页签不可用时，回落到首个可用页签。
  useEffect(() => {
    if (!tabs.includes(active)) setActive(tabs[0] ?? "materials");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [available.join(",")]);

  const select = useCallback((tab: RailTab) => {
    if (tabs.includes(tab)) setActive(tab);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tabs.join(",")]);

  const resize = useCallback((tab: RailTab, width: number) => {
    const next = clamp(width);
    setWidths((prev) => ({ ...prev, [tab]: next }));
  }, []);

  const persist = useCallback((tab: RailTab) => {
    try {
      window.localStorage.setItem(STORAGE_PREFIX + tab, String(widths[tab]));
    } catch {
      // 隐私模式下写入可能失败；记忆丢失不影响拖拽本身。
    }
  }, [widths]);

  return {
    tabs,
    active,
    select,
    width: widths[active],
    resize: (width: number) => resize(active, width),
    persist: () => persist(active),
    minWidth: MIN_WIDTH,
    maxWidth: MAX_WIDTH,
  };
}
