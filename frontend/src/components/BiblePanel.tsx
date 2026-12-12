import { useCallback, useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type {
  BibleDocumentResponse,
  DerivativeInfo,
  HealthReport,
  Project,
  SettingEntry,
  SettingEntryType,
} from "../types";
import { Icon } from "./Icon";

const TYPE_LABELS: Record<SettingEntryType, string> = {
  worldview: "世界观",
  storyline: "故事线",
  ending: "结局",
  character: "人物",
  relationship: "关系",
  timeline: "时间线",
  rule: "铁律",
};

const TYPE_ORDER: SettingEntryType[] = [
  "worldview", "storyline", "ending", "character", "relationship", "timeline", "rule",
];

interface BiblePanelProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  readOnly?: boolean;
}

/** Modal exposing the bible single-source setting domain (minimal editor for S1). */
export function BiblePanel({ open, onClose, project, api, readOnly = false }: BiblePanelProps) {
  const [bible, setBible] = useState<BibleDocumentResponse | null>(null);
  const [derivatives, setDerivatives] = useState<DerivativeInfo[]>([]);
  const [health, setHealth] = useState<HealthReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [formType, setFormType] = useState<SettingEntryType>("worldview");
  const [formName, setFormName] = useState("");
  const [formBody, setFormBody] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [nextBible, nextDerivatives, nextHealth] = await Promise.all([
        api.getBible(project.projectId),
        api.getDerivatives(project.projectId),
        api.getHealth(project.projectId),
      ]);
      setBible(nextBible);
      setDerivatives(nextDerivatives);
      setHealth(nextHealth);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "设定读取失败。");
    } finally {
      setLoading(false);
    }
  }, [api, project.projectId]);

  useEffect(() => {
    if (open) void reload();
  }, [open, reload]);

  const createEntry = async () => {
    if (readOnly) return;
    const name = formName.trim();
    if (!name) { setError("请填写条目名称。"); return; }
    setBusy(true);
    setError("");
    try {
      await api.createBibleEntry(project.projectId, {
        type: formType, name, body: formBody,
      });
      setFormName("");
      setFormBody("");
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "条目创建失败。");
    } finally {
      setBusy(false);
    }
  };

  const deleteEntry = async (entryId: string) => {
    if (readOnly) return;
    setBusy(true);
    setError("");
    try {
      await api.deleteBibleEntry(project.projectId, entryId, "确认删除");
      setConfirmDeleteId(null);
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "条目删除失败。");
    } finally {
      setBusy(false);
    }
  };

  const regenerate = async () => {
    if (readOnly) return;
    setBusy(true);
    setError("");
    try {
      await api.regenerateDerivatives(project.projectId);
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "派生物重建失败。");
    } finally {
      setBusy(false);
    }
  };

  if (!open) return null;
  const entries = bible?.entries ?? [];
  const staleCount = derivatives.filter((item) => item.stale).length;

  return (
    <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="作品设定">
      <div className="modal-panel bible-panel">
        <button type="button" className="modal-close" aria-label="关闭" onClick={onClose}>
          <Icon name="close" />
        </button>
        <h3 className="modal-title">作品设定</h3>
        <p className="modal-subtitle">圣经.md 是设定唯一事实源；派生物由系统同事务生成，只读。</p>

        {health && health.issues.length > 0 && (
          <ul className="bible-health" aria-label="体检问题">
            {health.issues.map((issue, index) => (
              <li key={index} className={issue.severity === "error" ? "health-error" : "health-warning"}>
                <strong>{issue.severity === "error" ? "错误" : "警告"}</strong> {issue.message}
              </li>
            ))}
          </ul>
        )}

        <div className="bible-create">
          <select aria-label="条目类型" value={formType} onChange={(event) => setFormType(event.target.value as SettingEntryType)}>
            {TYPE_ORDER.map((value) => <option key={value} value={value}>{TYPE_LABELS[value]}</option>)}
          </select>
          <input aria-label="条目名称" placeholder="条目名称" value={formName}
            onChange={(event) => setFormName(event.target.value)} />
          <button type="button" className="primary-button" disabled={busy || loading || readOnly} onClick={() => void createEntry()}>
            新增条目
          </button>
        </div>
        <textarea aria-label="条目描述" placeholder="条目描述（可选）" value={formBody}
          onChange={(event) => setFormBody(event.target.value)} className="bible-body-input" />

        {error && <p className="bible-error" role="alert">{error}</p>}

        <div className="bible-groups">
          {TYPE_ORDER.map((type) => {
            const group = entries.filter((entry) => entry.type === type);
            if (group.length === 0) return null;
            return (
              <section key={type} className="bible-group">
                <h4>{TYPE_LABELS[type]}</h4>
                <ul>
                  {group.map((entry) => (
                    <li key={entry.id} className="bible-entry">
                      <div className="bible-entry-head">
                        <strong>{entry.name}</strong>
                        {confirmDeleteId === entry.id ? (
                          <span className="bible-delete-confirm">
                            <button type="button" className="danger-button" disabled={busy || readOnly}
                              onClick={() => void deleteEntry(entry.id)}>确认删除</button>
                            <button type="button" onClick={() => setConfirmDeleteId(null)}>取消</button>
                          </span>
                        ) : (
                          <button type="button" className="link-button" disabled={readOnly} onClick={() => setConfirmDeleteId(entry.id)}>删除</button>
                        )}
                      </div>
                      {entry.aliases.length > 0 && <p className="bible-aliases">别名：{entry.aliases.join("、")}</p>}
                      {entry.body && <p className="bible-entry-body">{entry.body}</p>}
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
          {!loading && entries.length === 0 && <p className="bible-empty">还没有设定条目，从上方新增第一条开始。</p>}
        </div>

        <div className="bible-derivatives">
          <h4>派生物（只读）{staleCount > 0 && <span className="bible-stale-badge">{staleCount} 个过期</span>}</h4>
          <ul>
            {derivatives.map((item) => (
              <li key={item.path} className={item.stale ? "derivative-stale" : "derivative-fresh"}>
                <span>{item.path}</span>
                <span>{item.stale ? "已过期（被外部修改）" : "已同步"}</span>
              </li>
            ))}
          </ul>
          {staleCount > 0 && (
            <button type="button" className="primary-button" disabled={busy || readOnly} onClick={() => void regenerate()}>
              重新生成派生物
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export { TYPE_LABELS };
export type { SettingEntry };
