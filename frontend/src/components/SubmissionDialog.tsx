import { useEffect, useMemo, useState, type FormEvent } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { Project, SubmissionDocument, SubmissionRecord, SubmissionStatus } from "../types";
import { Icon } from "./Icon";
import { ModalWindow } from "./ModalWindow";

export const SUBMISSION_STATUS_LABELS: Record<SubmissionStatus, string> = {
  preparing: "准备中",
  submitted: "已投稿",
  reviewing: "审稿中",
  signed: "已签约",
  rejected: "未通过",
  withdrawn: "已撤稿",
};

const STATUS_ORDER: SubmissionStatus[] = [
  "preparing", "submitted", "reviewing", "signed", "rejected", "withdrawn",
];

interface SubmissionDialogProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  readOnly?: boolean;
}

interface Draft {
  platform: string;
  channel: string;
  target: string;
  status: SubmissionStatus;
  submittedAt: string;
  responseAt: string;
  wordCount: string;
  materials: string;
  notes: string;
}

const EMPTY_DRAFT: Draft = {
  platform: "", channel: "", target: "", status: "preparing",
  submittedAt: "", responseAt: "", wordCount: "", materials: "", notes: "",
};

function dateInput(iso: string | null): string {
  return iso ? iso.slice(0, 10) : "";
}

function isoDate(value: string): string | null {
  return value ? `${value}T00:00:00Z` : null;
}

function splitMaterials(value: string): string[] {
  const seen: string[] = [];
  for (const raw of value.split(/[，,、\n]/)) {
    const item = raw.trim();
    if (item && !seen.includes(item)) seen.push(item);
  }
  return seen;
}

function draftOf(record: SubmissionRecord): Draft {
  return {
    platform: record.platform,
    channel: record.channel,
    target: record.target,
    status: record.status,
    submittedAt: dateInput(record.submittedAt),
    responseAt: dateInput(record.responseAt),
    wordCount: record.wordCount == null ? "" : String(record.wordCount),
    materials: record.materials.join("、"),
    notes: record.notes,
  };
}

function formatDate(value: string | null): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric", month: "2-digit", day: "2-digit",
  }).format(new Date(value));
}

/** P3-27: per-project submission ledger (13-投稿/submissions.json). */
export function SubmissionDialog({
  open, onClose, project, api, readOnly = false,
}: SubmissionDialogProps) {
  const [items, setItems] = useState<SubmissionRecord[]>([]);
  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | SubmissionStatus>("all");
  const [confirmingId, setConfirmingId] = useState("");
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setError(""); setNotice(""); setEditingId(null); setDraft(EMPTY_DRAFT); setConfirmingId("");
    setLoading(true);
    api.listSubmissions(project.projectId)
      .then((document: SubmissionDocument) => { if (alive) setItems(document.items); })
      .catch((err) => { if (alive) setError(messageOf(err, "投稿记录读取失败，请稍后重试。")); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [api, open, project.projectId]);

  const filtered = useMemo(
    () => (filter === "all" ? items : items.filter((item) => item.status === filter)),
    [items, filter],
  );

  const counts = useMemo(() => {
    const result: Record<string, number> = { all: items.length };
    for (const status of STATUS_ORDER) {
      result[status] = items.filter((item) => item.status === status).length;
    }
    return result;
  }, [items]);

  if (!open) return null;

  const resetDraft = () => {
    setDraft(EMPTY_DRAFT);
    setEditingId(null);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (readOnly || busy) return;
    const platform = draft.platform.trim();
    if (!platform) {
      setError("请填写投稿平台。"); setNotice(""); return;
    }
    const rawWords = draft.wordCount.trim();
    let wordCount: number | null = null;
    if (rawWords) {
      const parsed = Number(rawWords);
      if (!Number.isFinite(parsed) || parsed < 0 || !Number.isInteger(parsed)) {
        setError("字数需为非负整数。"); setNotice(""); return;
      }
      wordCount = parsed;
    }
    const payload = {
      platform,
      channel: draft.channel.trim(),
      target: draft.target.trim(),
      status: draft.status,
      submittedAt: isoDate(draft.submittedAt),
      responseAt: isoDate(draft.responseAt),
      wordCount,
      materials: splitMaterials(draft.materials),
      notes: draft.notes.trim(),
    };
    setBusy(true); setError(""); setNotice("");
    try {
      const document = editingId
        ? await api.updateSubmission(project.projectId, editingId, payload)
        : await api.createSubmission(project.projectId, payload);
      setItems(document.items);
      setNotice(editingId ? "投稿记录已更新。" : "投稿记录已添加。");
      resetDraft();
    } catch (err) {
      setError(messageOf(err, "投稿记录保存失败，请稍后重试。"));
    } finally { setBusy(false); }
  };

  const startEdit = (record: SubmissionRecord) => {
    setEditingId(record.id);
    setDraft(draftOf(record));
    setError(""); setNotice(""); setConfirmingId("");
  };

  const remove = async (record: SubmissionRecord) => {
    if (readOnly || busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const document = await api.deleteSubmission(project.projectId, record.id);
      setItems(document.items);
      setConfirmingId("");
      if (editingId === record.id) resetDraft();
      setNotice("投稿记录已删除。");
    } catch (err) {
      setError(messageOf(err, "投稿记录删除失败，请稍后重试。"));
    } finally { setBusy(false); }
  };

  return (
    <ModalWindow label="投稿管理" title="投稿管理" panelClassName="submission-panel" onClose={onClose}>
      <p className="modal-subtitle">为这部作品登记每次投稿的平台、对接编辑、材料与回复进度，记录保存在作品目录内，随备份一起带走。</p>
      <div className="submission-stats" aria-label="投稿统计">
        <span>共 <strong>{counts.all}</strong> 条</span>
        {STATUS_ORDER.map((status) => (
          <button key={status} type="button"
            className={`submission-stat ${filter === status ? "is-active" : ""}`}
            onClick={() => setFilter(filter === status ? "all" : status)}>
            {SUBMISSION_STATUS_LABELS[status]} {counts[status] ?? 0}
          </button>
        ))}
      </div>

      {!readOnly && (
        <form className="submission-form" onSubmit={submit}>
          <div className="submission-form-head">
            <strong>{editingId ? "编辑投稿记录" : "新增投稿记录"}</strong>
            {editingId && (
              <button type="button" className="secondary-button" onClick={resetDraft}>取消编辑</button>
            )}
          </div>
          <div className="submission-form-grid">
            <label className="field-label">投稿平台
              <input className="text-field" value={draft.platform} maxLength={80}
                placeholder="如：番茄小说 / 起点中文网"
                onChange={(event) => setDraft({ ...draft, platform: event.target.value })} />
            </label>
            <label className="field-label">投稿渠道
              <input className="text-field" value={draft.channel} maxLength={120}
                placeholder="如：作者后台 / 编辑邮箱"
                onChange={(event) => setDraft({ ...draft, channel: event.target.value })} />
            </label>
            <label className="field-label">对接编辑
              <input className="text-field" value={draft.target} maxLength={120}
                placeholder="编辑名或投稿群"
                onChange={(event) => setDraft({ ...draft, target: event.target.value })} />
            </label>
            <label className="field-label">投稿状态
              <select className="text-field" value={draft.status}
                onChange={(event) => setDraft({ ...draft, status: event.target.value as SubmissionStatus })}>
                {STATUS_ORDER.map((status) => (
                  <option key={status} value={status}>{SUBMISSION_STATUS_LABELS[status]}</option>
                ))}
              </select>
            </label>
            <label className="field-label">投稿日期
              <input type="date" className="text-field" value={draft.submittedAt}
                onChange={(event) => setDraft({ ...draft, submittedAt: event.target.value })} />
            </label>
            <label className="field-label">回复日期
              <input type="date" className="text-field" value={draft.responseAt}
                onChange={(event) => setDraft({ ...draft, responseAt: event.target.value })} />
            </label>
            <label className="field-label">字数
              <input type="number" min={0} step={1} className="text-field" value={draft.wordCount}
                placeholder="留空自动读取作品总字数"
                onChange={(event) => setDraft({ ...draft, wordCount: event.target.value })} />
            </label>
            <label className="field-label">投稿材料
              <input className="text-field" value={draft.materials}
                placeholder="用顿号或逗号分隔，如：前三章、大纲、简介"
                onChange={(event) => setDraft({ ...draft, materials: event.target.value })} />
            </label>
          </div>
          <label className="field-label">备注
            <textarea className="text-field" rows={2} value={draft.notes} maxLength={4000}
              placeholder="回复期限、编辑反馈、后续计划…"
              onChange={(event) => setDraft({ ...draft, notes: event.target.value })} />
          </label>
          <div className="s1-actions">
            <button type="submit" className="primary-button" disabled={busy}>
              <Icon name="save" />{busy ? "保存中…" : editingId ? "保存修改" : "添加投稿"}
            </button>
            {notice && <span className="s1-hint" role="status">{notice}</span>}
          </div>
          {error && <p className="s1-error" role="alert">{error}</p>}
        </form>
      )}

      {readOnly && notice && <p className="s1-hint" role="status">{notice}</p>}
      {readOnly && error && <p className="s1-error" role="alert">{error}</p>}

      <div className="submission-list" aria-label="投稿记录列表">
        {loading ? (
          <p className="s1-hint">正在读取投稿记录…</p>
        ) : filtered.length === 0 ? (
          <p className="s1-hint">{items.length === 0 ? "还没有投稿记录，先登记一次投稿吧。" : "当前筛选下没有投稿记录。"}</p>
        ) : filtered.map((record) => (
          <article key={record.id} className="submission-card">
            <div className="submission-card-head">
              <strong>{record.platform}</strong>
              <span className={`submission-status is-${record.status}`}>
                {SUBMISSION_STATUS_LABELS[record.status]}
              </span>
            </div>
            <p className="submission-meta">
              {record.channel || "未填渠道"}
              {record.target ? ` · ${record.target}` : ""}
              {` · 投稿 ${formatDate(record.submittedAt)}`}
              {record.responseAt ? ` · 回复 ${formatDate(record.responseAt)}` : ""}
              {record.wordCount != null ? ` · ${record.wordCount.toLocaleString("zh-CN")} 字` : ""}
            </p>
            {record.materials.length > 0 && (
              <p className="submission-materials">材料：{record.materials.join("、")}</p>
            )}
            {record.notes && <p className="submission-notes">{record.notes}</p>}
            {!readOnly && (
              <div className="submission-card-actions">
                <button type="button" className="secondary-button" disabled={busy}
                  onClick={() => startEdit(record)}>编辑</button>
                {confirmingId === record.id ? (
                  <>
                    <button type="button" className="secondary-button library-danger" disabled={busy}
                      onClick={() => void remove(record)}>确认删除</button>
                    <button type="button" className="secondary-button"
                      onClick={() => setConfirmingId("")}>取消</button>
                  </>
                ) : (
                  <button type="button" className="secondary-button library-danger" disabled={busy}
                    onClick={() => setConfirmingId(record.id)}>删除</button>
                )}
              </div>
            )}
          </article>
        ))}
      </div>
    </ModalWindow>
  );
}

function messageOf(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message || fallback;
  return error instanceof Error ? error.message || fallback : fallback;
}