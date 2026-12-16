import { useCallback, useEffect, useState } from "react";

/**
 * 右栏助手槽的六个并存工作面：查（检索）、续写、审查、细纲、去味、AI 助手（候选草稿）。
 * 与 scope 的 ToolKey 对应；入口药丸排在编辑区顶部，各自记忆右栏宽度。
 */
export type RailTab = "materials" | "continue" | "review" | "outline" | "deflavor" | "draft";

const TAB_ORDER: readonly RailTab[] = ["materials", "continue", "review", "outline", "deflavor", "draft"];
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

function initialWidths(): Record<RailTab, number> {
  return {
    materials: readStored("materials"),
    continue: readStored("continue"),
    review: readStored("review"),
    outline: readStored("outline"),
    deflavor: readStored("deflavor"),
    draft: readStored("draft"),
  };
}

/** 动作顺序、当前工作面、以及按工作面各自记忆的拖拽宽度。 */
export function useAssistantRail(available: readonly RailTab[]) {
  const tabs = TAB_ORDER.filter((tab) => available.includes(tab));
  const [active, setActive] = useState<RailTab>(tabs[0] ?? "materials");
  const [widths, setWidths] = useState<Record<RailTab, number>>(initialWidths);

  // 开关变化导致当前工作面不可用时，回落到首个可用项。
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
