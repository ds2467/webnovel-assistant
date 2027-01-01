import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { WorkbenchApi } from "../api/client";
import { messageOf } from "../lib/errors";
import {
  EMPTY_LIBRARY_TREE_DATA, applyGroupOrder, buildLibraryTree, mergeSearchHits, moveGroupInOrder,
  normalizeServerHits, parseGroupOrder, searchLocalHits, searchSummaryLine,
  type LibraryBibleView, type LibraryGroupKey, type LibrarySearchHit, type LibraryTarget,
  type LibraryTreeData,
} from "../lib/libraryTree";
import { readPreference, writePreference } from "../lib/preferences";
import type { ToolKey } from "../scope";
import type { SearchResult } from "../types";
import { Icon } from "./Icon";

export type LibraryModule = "analysis" | "prompts" | "cards";

/** 分组顺序偏好：仅走浏览器缓存（后端 UiPreferences 无此字段，不改后端契约）。 */
export const LIBRARY_ORDER_KEY = "shimo.library.groupOrder";
/** 顺序提示是操作回执而不是状态：显示几秒后自动消失，避免读屏器重复播报。 */
const ORDER_NOTICE_MS = 4000;
const GROUP_ORDER_LABELS: Record<LibraryGroupKey, string> = {
  settings: "设定", characters: "角色", glossary: "词条", outline: "大纲",
  memos: "备忘录", records: "记录", materials: "资料", assets: "资产",
};

interface LibraryTreePanelProps {
  projectId: string;
  api: WorkbenchApi;
  /** 仅在左栏「资料」模式且当前显示资料树时加载与检索（隐藏时保留上次数据）。 */
  active: boolean;
  onOpenBible: (view: LibraryBibleView) => void;
  onOpenOutline: () => void;
  onOpenMemo: () => void;
  onOpenTool: (tool: ToolKey) => void;
  onOpenRail: (tab: "materials") => void;
  onOpenSearchResult: (result: SearchResult, keyword: string) => void;
  onOpenModule?: (module: LibraryModule) => void;
  onClose: () => void;
}

async function load<T>(has: boolean, run: () => Promise<T>): Promise<{ value: T | null; failed: boolean }> {
  if (!has) return { value: null, failed: false };
  try {
    return { value: await run(), failed: false };
  } catch {
    return { value: null, failed: true };
  }
}

/**
 * P2-1：左栏「资料」模式的对象树。
 * 把设定/角色/词条/大纲/备忘录/记录/资料/资产 8 类创作对象收在一棵树里，
 * 每组带计数与快捷新建入口；顶部统一检索同时走全文检索与本地对象匹配，并标明来源类型。
 * 只读现有接口；缺失的接口（如预览假数据）按空数据处理，不阻塞其余对象。
 */
export function LibraryTreePanel({
  projectId, api, active, onOpenBible, onOpenOutline, onOpenMemo, onOpenTool, onOpenRail,
  onOpenSearchResult, onOpenModule, onClose,
}: LibraryTreePanelProps) {
  const [data, setData] = useState<LibraryTreeData>(EMPTY_LIBRARY_TREE_DATA);
  const [loading, setLoading] = useState(false);
  const [partialError, setPartialError] = useState(false);
  const [refreshNonce, setRefreshNonce] = useState(0);
  const [collapsed, setCollapsed] = useState<Set<LibraryGroupKey>>(() => new Set());
  const [queryText, setQueryText] = useState("");
  const [keyword, setKeyword] = useState("");
  const [serverHits, setServerHits] = useState<LibrarySearchHit[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchNote, setSearchNote] = useState("");
  const [groupOrder, setGroupOrder] = useState<LibraryGroupKey[]>(() =>
    parseGroupOrder(readPreference(LIBRARY_ORDER_KEY)));
  const [draggingKey, setDraggingKey] = useState<LibraryGroupKey | null>(null);
  const [orderNotice, setOrderNotice] = useState("");
  const labelOf = (key: LibraryGroupKey) => GROUP_ORDER_LABELS[key] ?? key;

  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    setLoading(true);
    const maybe = <T,>(has: boolean, run: () => Promise<T>) => load(has, run);
    void Promise.all([
      maybe(typeof api.getBible === "function", () => api.getBible(projectId)),
      maybe(typeof api.getOutline === "function", () => api.getOutline(projectId)),
      maybe(typeof api.getMemos === "function", () => api.getMemos(projectId)),
      maybe(typeof api.listMaterials === "function", () => api.listMaterials(projectId)),
      maybe(typeof api.listSummaries === "function", () => api.listSummaries(projectId)),
      maybe(typeof api.listForeshadows === "function", () => api.listForeshadows(projectId)),
      maybe(typeof api.getMemory === "function", () => api.getMemory(projectId)),
      maybe(typeof api.listBookAnalyses === "function", () => api.listBookAnalyses()),
      maybe(typeof api.getStyleProfile === "function", () => api.getStyleProfile(projectId)),
      maybe(typeof api.listPrompts === "function", () => api.listPrompts()),
      maybe(typeof api.listKnowledgeCards === "function", () => api.listKnowledgeCards()),
    ]).then(([
      bible, outline, memos, materials, summaries, foreshadows, memory, analyses, style, prompts, cards,
    ]) => {
      if (cancelled) return;
      // Reset the busy flag before the early return above would ever leave it on.
      setLoading(false);
      const styleDoc = style.value?.document;
      setData({
        bible: bible.value?.entries ?? [],
        outline: outline.value ?? { volumes: [] },
        memos: memos.value?.items ?? [],
        materials: Array.isArray(materials.value) ? materials.value : [],
        summaries: Array.isArray(summaries.value) ? summaries.value : [],
        foreshadows: Array.isArray(foreshadows.value) ? foreshadows.value : [],
        memory: memory.value
          ? { pending: memory.value.pending?.length ?? 0, confirmed: memory.value.confirmed?.length ?? 0 }
          : null,
        analyses: Array.isArray(analyses.value) ? analyses.value : [],
        style: styleDoc
          ? {
            samples: Object.keys(styleDoc.samples ?? {}).length,
            banned: Object.keys(styleDoc.banned ?? {}).length,
            imitations: Object.keys(styleDoc.imitations ?? {}).length,
          }
          : null,
        prompts: Array.isArray(prompts.value) ? prompts.value : [],
        knowledgeCards: Array.isArray(cards.value) ? cards.value : [],
      });
      setPartialError([
        bible, outline, memos, materials, summaries, foreshadows, memory, analyses, style, prompts, cards,
      ].some((result) => result.failed));
    });
    return () => {
      cancelled = true;
      // The panel is hidden, not unmounted: a stuck spinner would flash on return.
      setLoading(false);
    };
  }, [active, api, projectId, refreshNonce]);

  const groups = useMemo(() => applyGroupOrder(buildLibraryTree(data), groupOrder), [data, groupOrder]);

  const localHits = useMemo(
    () => (keyword.trim() ? searchLocalHits(data, keyword) : []),
    [data, keyword],
  );

  useEffect(() => {
    if (!active) return;
    const query = keyword.trim();
    if (!query) {
      setServerHits([]);
      setSearchNote("");
      setSearching(false);
      return;
    }
    let cancelled = false;
    const searchFn = (api as unknown as { search?: WorkbenchApi["search"] }).search;
    if (typeof searchFn !== "function") {
      setServerHits([]);
      setSearchNote("全文检索不可用。");
      setSearching(false);
      return;
    }
    setSearching(true);
    setSearchNote("");
    searchFn.call(api, projectId, query)
      .then((results) => {
        if (cancelled) return;
        setServerHits(normalizeServerHits(Array.isArray(results) ? results : []));
      })
      .catch((err) => {
        if (cancelled) return;
        setServerHits([]);
        setSearchNote(`全文检索失败（${messageOf(err, "可能是索引尚未建立")}）。`);
      })
      .finally(() => { if (!cancelled) setSearching(false); });
    return () => {
      cancelled = true;
      // Hidden rather than unmounted: leaving `searching` on would show a stale
      // spinner the next time this tab becomes visible.
      setSearching(false);
    };
  }, [active, keyword, api, projectId, refreshNonce]);

  const merged = useMemo(() => mergeSearchHits(serverHits, localHits), [serverHits, localHits]);

  const targetEnabled = useCallback((target: LibraryTarget): boolean => {
    if (target.kind === "module") return Boolean(onOpenModule);
    if (target.kind === "rail") return true;
    return true;
  }, [onOpenModule]);

  const openTarget = useCallback((target: LibraryTarget) => {
    switch (target.kind) {
      case "bible": onOpenBible(target.view); break;
      case "outline": onOpenOutline(); break;
      case "memo": onOpenMemo(); break;
      case "tool": onOpenTool(target.tool); break;
      case "rail": onOpenRail(target.tab); break;
      case "module": onOpenModule?.(target.module); break;
    }
  }, [onOpenBible, onOpenOutline, onOpenMemo, onOpenTool, onOpenRail, onOpenModule]);

  const openHit = (hit: LibrarySearchHit) => {
    if (hit.result) {
      onOpenSearchResult(hit.result, keyword);
      return;
    }
    if (hit.target) openTarget(hit.target);
  };

  const hitEnabled = (hit: LibrarySearchHit): boolean => {
    if (hit.result) return true;
    return hit.target ? targetEnabled(hit.target) : false;
  };

  const orderNoticeTimer = useRef<number | null>(null);

  const showOrderNotice = (notice: string) => {
    if (orderNoticeTimer.current !== null) window.clearTimeout(orderNoticeTimer.current);
    setOrderNotice(notice);
    orderNoticeTimer.current = window.setTimeout(() => {
      orderNoticeTimer.current = null;
      setOrderNotice("");
    }, ORDER_NOTICE_MS);
  };

  useEffect(() => () => {
    if (orderNoticeTimer.current !== null) window.clearTimeout(orderNoticeTimer.current);
  }, []);

  const commitOrder = (next: LibraryGroupKey[], notice: string) => {
    setGroupOrder(next);
    writePreference(LIBRARY_ORDER_KEY, JSON.stringify(next));
    showOrderNotice(notice);
  };

  const moveGroup = (
    from: LibraryGroupKey, to: LibraryGroupKey, all: LibraryGroupKey[], notice?: string,
  ) => {
    if (from === to) return;
    const next = moveGroupInOrder(groupOrder, all, from, to);
    commitOrder(next, notice ?? `已固定分组顺序：「${labelOf(from)}」移到「${labelOf(to)}」的位置。`);
  };

  /** 键盘替代：上/下方向键把分组上移或下移一位。 */
  const moveGroupByStep = (key: LibraryGroupKey, step: -1 | 1) => {
    const all = groups.map((group) => group.key);
    const index = all.indexOf(key);
    if (index === -1) return;
    const neighbor = all[index + step];
    if (!neighbor) return;
    moveGroup(key, neighbor, all, `已固定分组顺序：「${labelOf(key)}」移到第 ${index + step + 1} 位。`);
  };

  const resetOrder = () => {
    setGroupOrder([]);
    writePreference(LIBRARY_ORDER_KEY, "");
    showOrderNotice("已恢复默认分组顺序。");
  };

  const toggleGroup = (key: LibraryGroupKey) => {
    setCollapsed((previous) => {
      const next = new Set(previous);
      if (next.has(key)) next.delete(key); else next.add(key);
      return next;
    });
  };

  const submitSearch = (event: React.FormEvent) => {
    event.preventDefault();
    const next = queryText.trim();
    if (!next) {
      clearSearch();
      return;
    }
    setKeyword(next);
  };

  const clearSearch = () => {
    setQueryText("");
    setKeyword("");
    setServerHits([]);
    setSearchNote("");
  };

  return (
    <section className="library-tree" role="region" aria-label="资料对象树" hidden={!active}>
      <header className="library-tree-head">
        <h3 className="library-tree-title"><Icon name="book" className="h-4 w-4" />资料</h3>
        <div className="library-tree-actions">
          <button type="button" className="library-icon-button" aria-label="刷新资料树" title="刷新资料树"
            onClick={() => setRefreshNonce((value) => value + 1)}>
            <Icon name="retry" className="h-4 w-4" />
          </button>
          <button type="button" className="library-icon-button" aria-label="关闭资料树，回到章节列表"
            title="回到章节列表" onClick={onClose}>
            <Icon name="close" className="h-4 w-4" />
          </button>
        </div>
      </header>
      <form className="library-search" role="search" aria-label="统一检索" onSubmit={submitSearch}>
        <input className="library-search-input" aria-label="统一检索关键词" type="search"
          placeholder="检索全部资料：章节/设定/素材/大纲/备忘录…" value={queryText}
          onChange={(event) => setQueryText(event.target.value)} />
        <button type="submit" className="library-search-submit">检索</button>
      </form>
      {partialError && (
        <p className="library-tree-error" role="alert">部分资料读取失败，已显示其余对象；可点刷新重试。</p>
      )}
      {keyword ? (
        <div className="library-search-results" role="region" aria-label="统一检索结果">
          <p className="library-search-summary" role="status">
            {searching
              ? "正在检索…"
              : searchSummaryLine(merged.serverCount, merged.localCount, searchNote)}
          </p>
          {merged.hits.length > 0 && (
            <ul className="library-hits">
              {merged.hits.map((hit) => (
                <li key={hit.key}>
                  <button type="button" className="library-hit" disabled={!hitEnabled(hit)}
                    title={hitEnabled(hit) ? `打开${hit.kindLabel}：${hit.title}` : "当前环境未接入该模块"}
                    onClick={() => openHit(hit)}>
                    <span className={`library-kind is-${hit.kind}`}>{hit.kindLabel}</span>
                    <span className="library-hit-body">
                      <strong className="library-hit-title">{hit.title}</strong>
                      {(hit.detail || hit.snippet) && (
                        <small className="library-hit-detail">
                          {[hit.detail, hit.snippet].filter(Boolean).join(" · ")}
                        </small>
                      )}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <button type="button" className="library-search-clear" onClick={clearSearch}>清除检索，返回资料树</button>
        </div>
      ) : (
        <div className="library-groups" aria-busy={loading}>
          {(groupOrder.length > 0 || orderNotice) && (
            <div className="library-order-note">
              <span role="status">{orderNotice || "分组顺序已固定：拖动分组或聚焦手柄按 ↑ ↓ 键调整。"}</span>
              {groupOrder.length > 0 && (
                <button type="button" className="library-order-reset" onClick={resetOrder}>恢复默认顺序</button>
              )}
            </div>
          )}
          {groups.map((group) => {
            const isCollapsed = collapsed.has(group.key);
            const allKeys = groups.map((item) => item.key);
            return (
              <section key={group.key} className={`library-group${draggingKey === group.key ? " is-dragging" : ""}`}
                aria-label={group.label}
                onDragOver={(event) => {
                  if (!draggingKey || draggingKey === group.key) return;
                  event.preventDefault();
                  if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
                }}
                onDrop={(event) => {
                  event.preventDefault();
                  const from = draggingKey
                    ?? ((event.dataTransfer?.getData?.("text/plain") || "") as LibraryGroupKey);
                  setDraggingKey(null);
                  if (from && from !== group.key) moveGroup(from, group.key, allKeys);
                }}>
                <header className="library-group-head">
                  <button type="button" className="library-group-handle" draggable
                    aria-label={`拖拽固定${group.label}，或用上下方向键调整顺序`}
                    title="拖拽调整分组顺序并记住；也可聚焦后按 ↑ ↓ 键"
                    onDragStart={(event) => {
                      setDraggingKey(group.key);
                      if (event.dataTransfer) {
                        event.dataTransfer.effectAllowed = "move";
                        event.dataTransfer.setData("text/plain", group.key);
                      }
                    }}
                    onDragEnd={() => setDraggingKey(null)}
                    onKeyDown={(event) => {
                      if (event.key === "ArrowUp") { event.preventDefault(); moveGroupByStep(group.key, -1); }
                      else if (event.key === "ArrowDown") { event.preventDefault(); moveGroupByStep(group.key, 1); }
                    }}>
                    <span aria-hidden="true">⋮⋮</span>
                  </button>
                  <button type="button" className="library-group-toggle"
                    aria-expanded={!isCollapsed} aria-label={`${isCollapsed ? "展开" : "折叠"}${group.label}`}
                    onClick={() => toggleGroup(group.key)}>
                    <span className={`library-group-caret${isCollapsed ? "" : " is-open"}`} aria-hidden="true">▸</span>
                    <span className="library-group-name">{group.label}</span>
                    <span className="library-group-count">{group.count}</span>
                  </button>
                  <button type="button" className="library-group-add" aria-label={`新建${group.label}`}
                    title={group.add.hint} disabled={!targetEnabled(group.add.target)}
                    onClick={() => openTarget(group.add.target)}>
                    <Icon name="plus" className="h-3.5 w-3.5" />
                  </button>
                </header>
                <p className="library-group-desc">{group.desc}</p>
                {!isCollapsed && (
                  group.items.length === 0 ? (
                    <p className="library-group-empty">暂无内容，点右上角「+」开始。</p>
                  ) : (
                    <ul className="library-items">
                      {group.items.map((item) => (
                        <li key={item.id}>
                          <button type="button" className="library-item" disabled={!targetEnabled(item.target)}
                            title={targetEnabled(item.target) ? item.label : "当前环境未接入该模块"}
                            onClick={() => openTarget(item.target)}>
                            <span className="library-item-label">{item.label}</span>
                            {item.detail && <span className="library-item-detail">{item.detail}</span>}
                          </button>
                        </li>
                      ))}
                    </ul>
                  )
                )}
              </section>
            );
          })}
        </div>
      )}
    </section>
  );
}
