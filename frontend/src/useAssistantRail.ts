import { useCallback, useEffect, useState } from "react";
import { RAIL_WIDTH_PREFIX, readPreference, writePreference } from "./lib/preferences";

/**
 * 右栏助手槽的五个并存工作面（A 组 · 写作中）：检索、续写、审查、去味、AI 草稿。
 * 与 scope 的 ToolKey 对应；入口药丸排在编辑区顶部，各自记忆右栏宽度。
 * 右栏整高只做助手工作面（保存/恢复状态移到窗口底部状态栏），
 * 默认宽度 348px（原 292px 被状态卡片挤占），上限 640px。
 */
export type RailTab = "materials" | "continue" | "review" | "deflavor" | "draft";

const TAB_ORDER: readonly RailTab[] = ["materials", "continue", "review", "deflavor", "draft"];
const MIN_WIDTH = 220;
const MAX_WIDTH = 640;
const DEFAULT_WIDTH = 348;
const STORAGE_PREFIX = RAIL_WIDTH_PREFIX;

function clamp(width: number): number {
  return Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, Math.round(width)));
}

function readStored(tab: RailTab): number {
  const raw = readPreference(STORAGE_PREFIX + tab);
  if (raw === null) return DEFAULT_WIDTH;
  const parsed = Number(raw);
  return Number.isFinite(parsed) ? clamp(parsed) : DEFAULT_WIDTH;
}

function initialWidths(): Record<RailTab, number> {
  return {
    materials: readStored("materials"),
    continue: readStored("continue"),
    review: readStored("review"),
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
    writePreference(STORAGE_PREFIX + tab, String(widths[tab]));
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
