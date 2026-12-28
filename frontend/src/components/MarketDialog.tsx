import { useCallback, useEffect, useState, type ChangeEvent } from "react";
import { type WorkbenchApi } from "../api/client";
import type { MarketPackView, MarketplaceView, PluginPackage } from "../types";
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
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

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

  const importing = busyId === "__import__";

  return (
    <section className="market-panel-inline" aria-label="模板与插件">
      {heading && <h2 className="skills-plaza-title">{heading}</h2>}
      <p className="skills-plaza-desc">模板与插件包只包含提示词模板和知识卡，不执行任何脚本。内置插件包默认对每个账号生效，已经写入本机提示词/知识卡库；卸载后同步移除，且不会自动装回，可在本页重新安装。</p>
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
          {(view?.packs ?? []).map((pack) => (
            <article key={pack.id} className={`market-card ${pack.installed ? "is-installed" : ""}`}>
              <div className="market-card-head">
                <div>
                  <strong>{pack.name}</strong>
                  <span className="market-version">v{pack.version}</span>
                </div>
                <div className="market-badges">
                  <span className="market-badge">{KIND_LABELS[pack.kind] ?? "组合包"}</span>
                  <span className="market-badge">{pack.builtin ? "内置" : "已导入"}</span>
                </div>
              </div>
              <p className="market-author">{pack.author || "本地作者"}{pack.installed ? " · 已安装" : ""}</p>
              <p className="market-desc">{pack.description || "无描述"}</p>
              {pack.tags.length > 0 && (
                <p className="market-tags">{pack.tags.map((tag) => <span key={tag}>#{tag}</span>)}</p>
              )}
              <div className="market-preview">
                {pack.promptTitles.length > 0 && <p>提示词 {pack.promptCount} 条：{pack.promptTitles.join("、")}</p>}
                {pack.cardTitles.length > 0 && <p>知识卡 {pack.cardCount} 张：{pack.cardTitles.join("、")}</p>}
              </div>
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
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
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