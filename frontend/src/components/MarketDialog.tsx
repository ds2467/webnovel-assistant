import { useCallback, useEffect, useState, type ChangeEvent } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  MarketPackView,
  MarketplaceView,
  OnlineMarketplaceView,
  OnlinePackSort,
  OnlinePackView,
  PluginPackage,
} from "../types";
import { Icon } from "./Icon";
import { ModalWindow } from "./ModalWindow";
import { SkillPackGenerator } from "./SkillPackGenerator";
import { messageOf } from "../lib/errors";

interface MarketDialogProps {
  open: boolean;
  onClose: () => void;
  api: WorkbenchApi;
  onLibraryChanged?: () => void;
}

interface MarketPanelProps {
  api: WorkbenchApi;
  onLibraryChanged?: () => void;
  /** 内嵌到技能页「广场」时显示的栏目标题；弹窗模式由 ModalWindow 提供标题。 */
  heading?: string;
}

const KIND_LABELS: Record<string, string> = {
  template: "模板包", plugin: "插件", pack: "组合包",
};

const KIND_ICONS = {
  template: "format", plugin: "spark", pack: "cards",
} as const;

/** 用包名哈希固定一张渐变色封面，让同一技能包每次都有稳定的“图片卡”外观。 */
function coverTheme(packId: string): number {
  let hash = 0;
  for (let index = 0; index < packId.length; index += 1) {
    hash = (hash * 31 + packId.charCodeAt(index)) % 997;
  }
  return hash % 6;
}

function summaryOf(description: string): string {
  const compact = description.replace(/\s+/g, " ").trim();
  if (!compact) return "暂无简介";
  return compact.length > 52 ? `${compact.slice(0, 52)}…` : compact;
}

function PackCover({ pack }: { pack: MarketPackView }) {
  const glyph = pack.name.trim().slice(0, 1) || "技";
  const kindIcon = KIND_ICONS[pack.kind] ?? "cards";
  return (
    <div className={`market-cover theme-${coverTheme(pack.id)}`} aria-hidden="true">
      <span className="market-cover-kind">
        <Icon name={kindIcon} />{KIND_LABELS[pack.kind] ?? "组合包"}
      </span>
      <span className={`market-cover-status ${pack.installed ? "is-installed" : ""}`}>
        {pack.installed ? "已安装" : "未安装"}
      </span>
      <span className="market-cover-glyph">{glyph}</span>
      <span className="market-cover-mark"><Icon name="spark" /></span>
    </div>
  );
}

function downloadJson(filename: string, payload: unknown): void {
  const blob = new Blob([`${JSON.stringify(payload, null, 2)}\n`], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

async function readPluginPackage(file: File): Promise<PluginPackage> {
  const text = await file.text();
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    throw new Error("插件包不是有效的 JSON 文件");
  }
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    throw new Error("插件包内容需为 JSON 对象");
  }
  const record = raw as Record<string, unknown>;
  return {
    ...record,
    prompts: Array.isArray(record.prompts) ? record.prompts : [],
    knowledgeCards: Array.isArray(record.knowledgeCards)
      ? record.knowledgeCards
      : Array.isArray(record.knowledge_cards) ? record.knowledge_cards : [],
  } as unknown as PluginPackage;
}

/** P3-28: local template / plugin market panel. Packs only contain prompts + knowledge cards. */
export function MarketPanel({ api, onLibraryChanged, heading }: MarketPanelProps) {
  const [view, setView] = useState<MarketplaceView | null>(null);
  const [loading, setLoading] = useState(false);
  const [busyId, setBusyId] = useState("");
  const [confirmUninstallId, setConfirmUninstallId] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState("");
  const [generatorOpen, setGeneratorOpen] = useState(false);
  const [expandedId, setExpandedId] = useState("");
  const [source, setSource] = useState<"local" | "online">("local");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const togglePack = (packId: string) => {
    setExpandedId((current) => (current === packId ? "" : packId));
  };

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setView(await api.getMarketplace());
      setError("");
    } catch (err) {
      setError(messageOf(err, "模板与插件市场读取失败，请稍后重试。"));
    } finally { setLoading(false); }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  const install = async (pack: MarketPackView) => {
    if (busyId) return;
    setBusyId(pack.id); setError(""); setNotice(""); setConfirmUninstallId("");
    try {
      const result = await api.installMarketplacePack(pack.id);
      setNotice(`已安装「${pack.name}」：新增 ${result.promptsAdded} 条提示词、${result.cardsAdded} 张知识卡。`);
      await load();
      onLibraryChanged?.();
    } catch (err) {
      setError(messageOf(err, "模板包安装失败，请稍后重试。"));
    } finally { setBusyId(""); }
  };

  const uninstall = async (pack: MarketPackView) => {
    if (busyId) return;
    if (confirmUninstallId !== pack.id) {
      setConfirmUninstallId(pack.id); setConfirmDeleteId(""); return;
    }
    setBusyId(pack.id); setError(""); setNotice("");
    try {
      const result = await api.uninstallMarketplacePack(pack.id);
      setConfirmUninstallId("");
      setNotice(`已卸载「${pack.name}」：移除 ${result.promptsRemoved} 条提示词、${result.cardsRemoved} 张知识卡。`);
      await load();
      onLibraryChanged?.();
    } catch (err) {
      setError(messageOf(err, "模板包卸载失败，请稍后重试。"));
    } finally { setBusyId(""); }
  };

  const removeImported = async (pack: MarketPackView) => {
    if (busyId) return;
    if (confirmDeleteId !== pack.id) {
      setConfirmDeleteId(pack.id); setConfirmUninstallId(""); return;
    }
    setBusyId(pack.id); setError(""); setNotice("");
    try {
      setView(await api.deleteMarketplacePlugin(pack.id));
      setConfirmDeleteId("");
      setNotice(`已移除插件包「${pack.name}」。`);
    } catch (err) {
      setError(messageOf(err, "插件包移除失败，请稍后重试。"));
    } finally { setBusyId(""); }
  };

  const exportPack = async (pack: MarketPackView) => {
    if (busyId) return;
    setBusyId(`export:${pack.id}`); setError(""); setNotice("");
    try {
      const payload = await api.exportMarketplacePack(pack.id);
      downloadJson(`${pack.id}.json`, payload);
      setNotice(`已导出「${pack.name}」为 JSON 文件，发给别人后在插件市场导入即可。`);
    } catch (err) {
      setError(messageOf(err, "插件包导出失败，请稍后重试。"));
    } finally { setBusyId(""); }
  };

  const importFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) return;
    setError(""); setNotice("");
    setBusyId("__import__");
    try {
      const payload = await readPluginPackage(file);
      const next = await api.importMarketplacePlugin(payload);
      setView(next);
      setNotice(`已导入插件包「${payload.name || payload.id}」，点击安装即可写入模板库。`);
    } catch (err) {
      setError(messageOf(err, "插件包导入失败，请检查格式、ID 与内容。"));
    } finally {
      setBusyId("");
      input.value = "";
    }
  };

  const importFiles = async (event: ChangeEvent<HTMLInputElement>) => {
    const input = event.currentTarget;
    const files = Array.from(input.files ?? []);
    if (files.length === 0) return;
    setError(""); setNotice("");
    setBusyId("__import__");
    const importedNames: string[] = [];
    const failures: string[] = [];
    let latest: MarketplaceView | null = null;
    try {
      for (const file of files) {
        try {
          const payload = await readPluginPackage(file);
          latest = await api.importMarketplacePlugin(payload);
          importedNames.push(payload.name?.trim() || payload.id || file.name);
        } catch (err) {
          failures.push(`${file.name}：${messageOf(err, "导入失败")}`);
        }
      }
      if (latest) setView(latest);
      if (importedNames.length > 0) {
        setNotice(`已批量导入 ${importedNames.length} 个插件包：${importedNames.join("、")}，点击安装即可写入模板库。`);
      }
      if (failures.length > 0) {
        setError(`${failures.length} 个文件导入失败：${failures.join("；")}`);
      }
    } finally {
      setBusyId("");
      input.value = "";
    }
  };

  const publishOnline = async (pack: MarketPackView) => {
    if (busyId) return;
    if (typeof api.publishOnlinePack !== "function") {
      setError("当前客户端版本不支持在线技能广场，请升级后再试。"); return;
    }
    setBusyId(`publish:${pack.id}`); setError(""); setNotice("");
    try {
      const result = await api.publishOnlinePack(pack.id);
      setNotice(`已将「${result.pack.name}」v${result.pack.version} 上架到在线广场。`);
    } catch (err) {
      setError(messageOf(err, "上架到在线广场失败，请确认已登录并连接中央服务。"));
    } finally { setBusyId(""); }
  };

  const importing = busyId === "__import__";

  return (
    <section className="market-panel-inline" aria-label="模板与插件">
      {heading && <h2 className="skills-plaza-title">{heading}</h2>}
      <div className="market-source-tabs" role="tablist" aria-label="技能来源">
        <button type="button" role="tab" aria-selected={source === "local"}
          className={source === "local" ? "is-active" : ""} onClick={() => setSource("local")}>本机市场</button>
        <button type="button" role="tab" aria-selected={source === "online"}
          className={source === "online" ? "is-active" : ""} onClick={() => setSource("online")}>在线广场</button>
      </div>
      {source === "online" ? (
        <OnlinePlazaPanel api={api} onLibraryChanged={onLibraryChanged} onLocalChanged={() => { void load(); }} />
      ) : (<>
      <p className="skills-plaza-desc">点击技能图片卡展开详情，安装后模板与知识卡写入本机。</p>
      <div className="market-toolbar">
        <span className="s1-hint" role="status">
          已安装 {view?.installedCount ?? 0} 个包 · 已写入 {view?.promptCount ?? 0} 条提示词、{view?.cardCount ?? 0} 张知识卡
        </span>
        <div className="market-toolbar-actions">
          <label className="secondary-button market-import">
            <Icon name="plus" />{importing ? "导入中…" : "导入插件包（JSON）"}
            <input type="file" accept=".json,application/json" aria-label="导入插件包文件"
              className="sr-only" disabled={busyId !== ""} onChange={(event) => void importFile(event)} />
          </label>
          <label className="secondary-button market-import">
            <Icon name="upload" />{importing ? "导入中…" : "批量导入插件包（JSON）"}
            <input type="file" accept=".json,application/json" multiple aria-label="批量导入插件包文件"
              className="sr-only" disabled={busyId !== ""} onChange={(event) => void importFiles(event)} />
          </label>
          <button type="button" className="secondary-button" disabled={busyId !== "" || generatorOpen}
            onClick={() => { setGeneratorOpen(true); setNotice(""); setError(""); }}>
            <Icon name="spark" />AI 生成技能包
          </button>
        </div>
      </div>
      {generatorOpen && (
        <SkillPackGenerator
          api={api}
          onCancel={() => setGeneratorOpen(false)}
          onSaved={(packName, promptsAdded, cardsAdded) => {
            setGeneratorOpen(false);
            setNotice(`已保存并安装「${packName}」：新增 ${promptsAdded} 条提示词、${cardsAdded} 张知识卡。可点「导出 JSON」分享给别人。`);
            void load();
            onLibraryChanged?.();
          }}
        />
      )}
      {notice && <p className="s1-hint" role="status">{notice}</p>}
      {error && <p className="s1-error" role="alert">{error}</p>}

      {loading && !view ? (
        <p className="s1-hint">正在读取模板与插件市场…</p>
      ) : (
        <div className="market-grid">
          {(view?.packs ?? []).map((pack) => {
            const expanded = expandedId === pack.id;
            const detailsId = `market-pack-details-${pack.id}`;
            return (
              <article
                key={pack.id}
                className={`market-card ${pack.installed ? "is-installed" : ""} ${expanded ? "is-expanded" : ""}`}
                data-pack-id={pack.id}
              >
                <button
                  type="button"
                  className="market-cover-button"
                  aria-expanded={expanded}
                  aria-controls={expanded ? detailsId : undefined}
                  aria-label={`${pack.name}（${expanded ? "点击收起详情" : "点击展开详情"}）`}
                  onClick={() => togglePack(pack.id)}
                >
                  <PackCover pack={pack} />
                </button>
                <div className="market-card-body">
                  <div className="market-card-head">
                    <div className="market-card-title">
                      <strong>{pack.name}</strong>
                      <span className="market-version">v{pack.version}</span>
                    </div>
                    <div className="market-badges">
                      <span className="market-badge">{pack.builtin ? "内置" : "已导入"}</span>
                    </div>
                  </div>
                  <p className="market-author">{pack.author || "本地作者"}</p>
                  <p className="market-summary">{summaryOf(pack.description)}</p>
                  <div className="market-card-foot">
                    <span className="market-count">模板 {pack.promptCount} · 知识卡 {pack.cardCount}</span>
                    <button
                      type="button"
                      className={`market-toggle ${expanded ? "is-open" : ""}`}
                      aria-expanded={expanded}
                      aria-controls={expanded ? detailsId : undefined}
                      onClick={() => togglePack(pack.id)}
                    >
                      {expanded ? "收起" : "展开详情"}<Icon name="chevron" />
                    </button>
                  </div>
                </div>
                {expanded && (
                  <div className="market-details" id={detailsId}>
                    <div className="market-detail-block">
                      <h4>详细介绍</h4>
                      <p className="market-desc">{pack.description || "无描述"}</p>
                    </div>
                    {pack.tags.length > 0 && (
                      <p className="market-tags">{pack.tags.map((tag) => <span key={tag}>#{tag}</span>)}</p>
                    )}
                    {(pack.promptTitles.length > 0 || pack.cardTitles.length > 0) && (
                      <div className="market-detail-block market-includes">
                        <h4>包含内容</h4>
                        {pack.promptTitles.length > 0 && (
                          <div className="market-include-group">
                            <span className="market-include-label">提示词模板 {pack.promptCount} 条</span>
                            <div className="market-include-chips">
                              {pack.promptTitles.map((title) => <span key={title}>{title}</span>)}
                            </div>
                          </div>
                        )}
                        {pack.cardTitles.length > 0 && (
                          <div className="market-include-group">
                            <span className="market-include-label">知识卡 {pack.cardCount} 张</span>
                            <div className="market-include-chips">
                              {pack.cardTitles.map((title) => <span key={title}>{title}</span>)}
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                    <div className="market-actions">
                      {!pack.installed && (
                        <button type="button" className="primary-button" disabled={busyId !== ""}
                          onClick={() => void install(pack)}>
                          <Icon name="spark" />{busyId === pack.id ? "处理中…" : "安装"}
                        </button>
                      )}
                      {pack.installed && (confirmUninstallId === pack.id ? (
                        <>
                          <button type="button" className="secondary-button library-danger" disabled={busyId !== ""}
                            onClick={() => void uninstall(pack)}>确认卸载</button>
                          <button type="button" className="secondary-button"
                            onClick={() => setConfirmUninstallId("")}>取消</button>
                        </>
                      ) : (
                        <button type="button" className="secondary-button" disabled={busyId !== ""}
                          onClick={() => void uninstall(pack)}>
                          <Icon name="trash" />卸载
                        </button>
                      ))}
                      {!pack.builtin && !pack.installed && (confirmDeleteId === pack.id ? (
                        <>
                          <button type="button" className="secondary-button library-danger" disabled={busyId !== ""}
                            onClick={() => void removeImported(pack)}>确认移除</button>
                          <button type="button" className="secondary-button"
                            onClick={() => setConfirmDeleteId("")}>取消</button>
                        </>
                      ) : (
                        <button type="button" className="secondary-button library-danger" disabled={busyId !== ""}
                          onClick={() => void removeImported(pack)}>移除插件包</button>
                      ))}
                      <button type="button" className="secondary-button" disabled={busyId !== ""}
                        onClick={() => void exportPack(pack)}>
                        <Icon name="export" />{busyId === `export:${pack.id}` ? "导出中…" : "导出 JSON"}
                      </button>
                      {typeof api.publishOnlinePack === "function" && (
                        <button type="button" className="secondary-button"
                          disabled={busyId !== ""} onClick={() => void publishOnline(pack)}>
                          <Icon name="upload" />{busyId === `publish:${pack.id}` ? "上架中…" : "上架到广场"}
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
      </>)}
    </section>
  );
}

/** B4: online skill plaza backed by the central service (shared packs only, no pricing). */
function OnlinePlazaPanel({ api, onLibraryChanged, onLocalChanged }: {
  api: WorkbenchApi;
  onLibraryChanged?: () => void;
  onLocalChanged?: () => void;
}) {
  const supported = typeof api.getOnlineMarketplace === "function";
  const [view, setView] = useState<OnlineMarketplaceView | null>(null);
  const [loading, setLoading] = useState(false);
  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [tag, setTag] = useState("");
  const [sort, setSort] = useState<OnlinePackSort>("hot");
  const [knownTags, setKnownTags] = useState<string[]>([]);
  const [busyId, setBusyId] = useState("");
  const [confirmUnpublishId, setConfirmUnpublishId] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    if (!supported) return;
    setLoading(true);
    try {
      const next = await api.getOnlineMarketplace(submittedQuery, tag, sort);
      setView(next);
      setError("");
      setKnownTags((current) => {
        const merged = new Set(current);
        for (const pack of next.packs) for (const item of pack.tags) merged.add(item);
        return [...merged].sort((a, b) => a.localeCompare(b, "zh-CN")).slice(0, 16);
      });
    } catch (err) {
      setError(messageOf(err, "在线技能广场读取失败，请稍后重试。"));
    } finally { setLoading(false); }
  }, [api, supported, submittedQuery, tag, sort]);

  useEffect(() => {
    void load();
  }, [load]);

  const install = async (pack: OnlinePackView) => {
    if (busyId || typeof api.installOnlinePack !== "function") return;
    setBusyId(pack.id); setError(""); setNotice(""); setConfirmUnpublishId("");
    try {
      const result = await api.installOnlinePack(pack.id);
      const extra = result.note ? ` ${result.note}` : "";
      setNotice(`已安装「${result.name}」v${result.version}：新增 ${result.promptsAdded} 条提示词、${result.cardsAdded} 张知识卡。${extra}`);
      await load();
      onLocalChanged?.();
      onLibraryChanged?.();
    } catch (err) {
      setError(messageOf(err, "在线技能包安装失败，请确认已登录后重试。"));
    } finally { setBusyId(""); }
  };

  const rate = async (pack: OnlinePackView, stars: number) => {
    if (busyId || typeof api.rateOnlinePack !== "function") return;
    setBusyId(`rate:${pack.id}:${stars}`); setError(""); setNotice("");
    try {
      const result = await api.rateOnlinePack(pack.id, stars);
      setNotice(`已为「${pack.name}」评分 ${stars} 星，当前均分 ${result.ratingAverage.toFixed(1)}（${result.ratingCount} 人评分）。`);
      await load();
    } catch (err) {
      setError(messageOf(err, "评分失败，请确认已登录后重试。"));
    } finally { setBusyId(""); }
  };

  const unpublish = async (pack: OnlinePackView) => {
    if (busyId || typeof api.unpublishOnlinePack !== "function") return;
    if (confirmUnpublishId !== pack.id) { setConfirmUnpublishId(pack.id); return; }
    setBusyId(pack.id); setError(""); setNotice("");
    try {
      await api.unpublishOnlinePack(pack.id);
      setConfirmUnpublishId("");
      setNotice(`已从在线广场下架「${pack.name}」。`);
      await load();
    } catch (err) {
      setError(messageOf(err, "下架失败，请稍后重试。"));
    } finally { setBusyId(""); }
  };

  if (!supported) {
    return <p className="s1-hint" role="status">当前客户端版本不支持在线技能广场，请升级后再使用。</p>;
  }

  return (
    <div className="online-plaza" aria-label="在线技能广场">
      <p className="skills-plaza-desc">
        在线广场由中央服务提供，作者可共享技能包（模板 + 知识卡）；登录后可安装、评分，并上架或下架自己的包。
      </p>
      <form className="market-toolbar" onSubmit={(event) => { event.preventDefault(); setSubmittedQuery(query); }}>
        <div className="online-search">
          <Icon name="search" />
          <input aria-label="搜索在线技能" placeholder="搜索技能名、作者或标签"
            value={query} onChange={(event) => setQuery(event.target.value)} />
        </div>
        <div className="market-toolbar-actions">
          <label className="online-sort">排序
            <select aria-label="在线排序" value={sort}
              onChange={(event) => setSort(event.target.value as OnlinePackSort)}>
              <option value="hot">热门</option>
              <option value="new">最新</option>
              <option value="rating">评分</option>
            </select>
          </label>
          <button type="submit" className="secondary-button">搜索</button>
        </div>
      </form>
      {knownTags.length > 0 && (
        <div className="skills-chips" aria-label="在线技能标签">
          <button type="button" aria-pressed={tag === ""}
            className={`skills-chip ${tag === "" ? "is-active" : ""}`} onClick={() => setTag("")}>
            全部<span>{view?.total ?? 0}</span>
          </button>
          {knownTags.map((value) => (
            <button key={value} type="button" aria-pressed={tag === value}
              className={`skills-chip ${tag === value ? "is-active" : ""}`} onClick={() => setTag(value)}>
              {value}
            </button>
          ))}
        </div>
      )}
      {notice && <p className="s1-hint" role="status">{notice}</p>}
      {error && <p className="s1-error" role="alert">{error}</p>}
      {loading && !view ? (
        <p className="s1-hint">正在读取在线技能广场…</p>
      ) : view && !view.available ? (
        <p className="s1-hint online-unavailable" role="status">{view.note || "当前无法访问在线技能广场。"}</p>
      ) : view && view.packs.length === 0 ? (
        <p className="s1-empty">没有符合条件的在线技能包。</p>
      ) : (
        <div className="market-grid">
          {(view?.packs ?? []).map((pack) => {
            const installing = busyId === pack.id;
            return (
              <article key={pack.id}
                className={`market-card online-pack-card ${pack.mine ? "is-mine" : ""}`}
                data-pack-id={pack.id}>
                <div className={`market-cover theme-${coverTheme(pack.id)}`} aria-hidden="true">
                  <span className="market-cover-kind">
                    <Icon name={KIND_ICONS[pack.kind] ?? "cards"} />{KIND_LABELS[pack.kind] ?? "组合包"}
                  </span>
                  <span className="market-cover-status is-installed">
                    {pack.official ? "官方" : pack.mine ? "我的" : "共享"}
                  </span>
                  <span className="market-cover-glyph">{pack.name.trim().slice(0, 1) || "技"}</span>
                  <span className="market-cover-mark"><Icon name="spark" /></span>
                </div>
                <div className="market-card-body">
                  <div className="market-card-head">
                    <div className="market-card-title">
                      <strong>{pack.name}</strong>
                      <span className="market-version">v{pack.version}</span>
                    </div>
                    <div className="market-badges">
                      {pack.official && <span className="market-badge">官方内置</span>}
                      {pack.mine && !pack.official && <span className="market-badge">我的上架</span>}
                    </div>
                  </div>
                  <p className="market-author">
                    {pack.author || pack.ownerName || "匿名作者"}
                    {pack.ownerName && pack.author && pack.ownerName !== pack.author ? ` · ${pack.ownerName}` : ""}
                  </p>
                  <p className="market-summary">{summaryOf(pack.description)}</p>
                  <div className="market-card-foot">
                    <span className="market-count">模板 {pack.promptCount} · 知识卡 {pack.cardCount}</span>
                    <span className="market-count">下载 {pack.downloads}</span>
                  </div>
                  <p className="online-rating-line">
                    {pack.ratingCount > 0 ? `★ ${pack.ratingAverage.toFixed(1)}（${pack.ratingCount} 人评分）` : "暂无评分"}
                    {pack.myRating != null ? ` · 我的评分 ${pack.myRating} 星` : ""}
                  </p>
                  {pack.tags.length > 0 && (
                    <p className="market-tags">{pack.tags.map((item) => <span key={item}>#{item}</span>)}</p>
                  )}
                  <div className="online-stars" role="group" aria-label={`为${pack.name}评分`}>
                    {[1, 2, 3, 4, 5].map((star) => (
                      <button key={star} type="button"
                        className={`online-star ${pack.myRating != null && star <= pack.myRating ? "is-active" : ""}`}
                        aria-label={`评分 ${star} 星`} disabled={busyId !== ""}
                        onClick={() => void rate(pack, star)}>★</button>
                    ))}
                  </div>
                  <div className="market-actions">
                    <button type="button" className="primary-button"
                      disabled={busyId !== "" || typeof api.installOnlinePack !== "function"}
                      onClick={() => void install(pack)}>
                      <Icon name="spark" />{installing ? "处理中…" : "安装"}
                    </button>
                    {pack.mine && !pack.official && typeof api.unpublishOnlinePack === "function" && (
                      confirmUnpublishId === pack.id ? (
                        <>
                          <button type="button" className="secondary-button library-danger" disabled={busyId !== ""}
                            onClick={() => void unpublish(pack)}>确认下架</button>
                          <button type="button" className="secondary-button"
                            onClick={() => setConfirmUnpublishId("")}>取消</button>
                        </>
                      ) : (
                        <button type="button" className="secondary-button library-danger" disabled={busyId !== ""}
                          onClick={() => void unpublish(pack)}>
                          <Icon name="trash" />下架
                        </button>
                      )
                    )}
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
      {view && view.available && view.packs.length > 0 && (
        <p className="s1-hint" role="status">
          共 {view.total} 个在线技能包{tag ? ` · 标签 #${tag}` : ""}{submittedQuery ? ` · 搜索“${submittedQuery}”` : ""}
        </p>
      )}
    </div>
  );
}

/** 弹窗入口：保留给需要模态展示的入口使用；技能页「广场」直接内嵌 MarketPanel。 */
export function MarketDialog({ open, onClose, api, onLibraryChanged }: MarketDialogProps) {
  if (!open) return null;
  return (
    <ModalWindow label="模板与插件市场" title="模板与插件市场" panelClassName="market-panel" onClose={onClose}>
      <MarketPanel api={api} onLibraryChanged={onLibraryChanged} />
    </ModalWindow>
  );
}