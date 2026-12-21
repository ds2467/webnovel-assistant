import { useEffect, useRef, useState, type FormEvent } from "react";
import type { ProjectMetadataInput, ProjectOverview, ProjectSummary } from "../types";
import type { OpenWorkResult } from "./NewWorkDialog";
import { ModalWindow } from "./ModalWindow";

export interface OverviewResult {
  ok: boolean;
  message?: string;
  overview?: ProjectOverview;
}

export interface WorkShelfPatch {
  pinned?: boolean;
  archived?: boolean;
}

export interface WorkDeleteOptions {
  deleteFiles: boolean;
  confirmName: string;
}

function formatDate(value?: string | null): string {
  if (!value) return "未知";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "未知";
  return new Intl.DateTimeFormat("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit" }).format(date);
}

/** 「作品信息」：只读展示作品与书库概况（章节数 / 字数按需读取）。 */
export function WorkInfoDialog({
  item, isCurrent, onClose, onFetchOverview,
}: {
  item: ProjectSummary;
  isCurrent: boolean;
  onClose: () => void;
  onFetchOverview: (summary: ProjectSummary) => Promise<OverviewResult>;
}) {
  const [overview, setOverview] = useState<ProjectOverview | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const fetchRef = useRef(onFetchOverview);
  fetchRef.current = onFetchOverview;

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    setOverview(null);
    void (async () => {
      const result = await fetchRef.current(item);
      if (!alive) return;
      if (result.ok && result.overview) setOverview(result.overview);
      else setError(result.message || "作品信息读取失败，请稍后重试。");
      setLoading(false);
    })();
    return () => { alive = false; };
  }, [item]);

  const shelfState = [
    isCurrent ? "当前打开" : "未打开",
    item.pinned ? "已置顶" : "",
    item.archived ? "已归档" : "",
  ].filter(Boolean).join(" · ");

  return (
    <ModalWindow label="作品信息" title="作品信息" onClose={onClose}>
      <div className="space-y-4 pt-4">
        <dl className="work-info-grid">
          <dt>作品名称</dt>
          <dd>{item.name}</dd>
          <dt>所属平台</dt>
          <dd>{item.platform === "无" ? "本地书库" : `${item.platform}书库`}</dd>
          <dt>创建时间</dt>
          <dd>{formatDate(overview?.createdAt ?? item.createdAt)}</dd>
          <dt>章节 / 字数</dt>
          <dd>
            {loading ? "读取中…"
              : overview ? `${overview.chapterCount} 章 · ${overview.totalWords.toLocaleString("zh-CN")} 字`
                : "—"}
          </dd>
          <dt>目标字数</dt>
          <dd>
            {loading ? "读取中…"
              : overview?.targetWords ? `${overview.targetWords.toLocaleString("zh-CN")} 字` : "未设置"}
          </dd>
          <dt>标签</dt>
          <dd>
            {loading ? "读取中…"
              : overview?.tags && overview.tags.length > 0 ? overview.tags.join("、") : "未设置"}
          </dd>
          <dt>简介</dt>
          <dd className="work-info-desc">
            {loading ? "读取中…" : overview?.description ? overview.description : "未填写"}
          </dd>
          <dt>书架状态</dt>
          <dd>{shelfState}</dd>
          <dt>书库目录</dt>
          <dd className="work-info-path">{item.root}</dd>
        </dl>
        {error && <p role="alert" className="form-error">{error}</p>}
        <p className="modal-hint">作品名称、简介、标签与目标字数可在「作品管理 → 编辑作品信息」里修改；书库目录位置不会改变。</p>
        <div className="modal-actions">
          <button type="button" className="secondary-button" onClick={onClose}>关闭</button>
        </div>
      </div>
    </ModalWindow>
  );
}

/** 「重命名」：只改 project.json 里的显示名称，不移动目录。 */
export function WorkRenameDialog({
  item, busy, onClose, onRename,
}: {
  item: ProjectSummary;
  busy: boolean;
  onClose: () => void;
  onRename: (summary: ProjectSummary, name: string) => Promise<OpenWorkResult>;
}) {
  const [name, setName] = useState(item.name);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError("作品名称不能为空。");
      return;
    }
    if (trimmed === item.name) {
      onClose();
      return;
    }
    setSaving(true);
    setError("");
    try {
      const result = await onRename(item, trimmed);
      if (result.ok) onClose();
      else setError(result.message || "重命名失败，请稍后重试。");
    } finally {
      setSaving(false);
    }
  };

  const pending = busy || saving;
  return (
    <ModalWindow label="重命名作品" title="重命名作品" onClose={onClose}>
      <form className="space-y-4 pt-4" onSubmit={(event) => void submit(event)}>
        <p className="modal-hint">只修改作品在书架里的显示名称，不会移动或重命名本地书库目录。</p>
        <label className="field-label">作品名称
          <input value={name} maxLength={200} className="text-field" autoFocus
            onChange={(event) => { setName(event.target.value); setError(""); }} />
        </label>
        {error && <p role="alert" className="form-error">{error}</p>}
        <div className="modal-actions">
          <button type="button" className="secondary-button" onClick={onClose}>取消</button>
          <button type="submit" className="primary-button" disabled={!name.trim() || pending}>
            {pending ? "保存中…" : "保存名称"}
          </button>
        </div>
      </form>
    </ModalWindow>
  );
}

/** 「编辑作品信息」：作品名称 / 简介 / 标签 / 目标字数，只写 project.json。 */
export function WorkMetaDialog({
  item, busy, onClose, onFetchOverview, onUpdateMeta,
}: {
  item: ProjectSummary;
  busy: boolean;
  onClose: () => void;
  onFetchOverview: (summary: ProjectSummary) => Promise<OverviewResult>;
  onUpdateMeta: (summary: ProjectSummary, payload: ProjectMetadataInput) => Promise<OpenWorkResult>;
}) {
  const [loading, setLoading] = useState(true);
  const [name, setName] = useState(item.name);
  const [description, setDescription] = useState("");
  const [tagsText, setTagsText] = useState("");
  const [targetText, setTargetText] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const fetchRef = useRef(onFetchOverview);
  fetchRef.current = onFetchOverview;

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    void (async () => {
      const result = await fetchRef.current(item);
      if (!alive) return;
      if (result.ok && result.overview) {
        const info = result.overview;
        setName(info.name || item.name);
        setDescription(info.description ?? "");
        setTagsText((info.tags ?? []).join("、"));
        setTargetText(info.targetWords ? String(info.targetWords) : "");
      } else if (!result.ok) {
        setError(result.message || "作品信息读取失败，请稍后重试。");
      }
      setLoading(false);
    })();
    return () => { alive = false; };
  }, [item]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (saving || busy || loading) return;
    const trimmedName = name.trim();
    if (!trimmedName) { setError("作品名称不能为空。"); return; }
    const tags = Array.from(new Set(
      tagsText.split(/[,，、;；\s]+/).map((tag) => tag.trim()).filter(Boolean),
    ));
    if (tags.length > 12) { setError("标签最多 12 个，请精简后再保存。"); return; }
    const tooLongTag = tags.find((tag) => tag.length > 20);
    if (tooLongTag) { setError(`标签「${tooLongTag.slice(0, 12)}…」超过 20 个字符。`); return; }
    const rawTarget = targetText.trim().replace(/[,，\s]/g, "");
    let targetWords: number | null = null;
    if (rawTarget) {
      if (!/^\d+$/.test(rawTarget)) { setError("目标字数请填写正整数（单位：字），留空表示不设置。"); return; }
      const parsed = Number(rawTarget);
      if (!Number.isSafeInteger(parsed) || parsed <= 0 || parsed > 10_000_000) {
        setError("目标字数需在 1–10,000,000 之间。");
        return;
      }
      targetWords = parsed;
    }
    setSaving(true);
    setError("");
    try {
      const result = await onUpdateMeta(item, {
        name: trimmedName,
        description: description.trim(),
        tags,
        targetWords,
      });
      if (result.ok) onClose();
      else setError(result.message || "作品信息保存失败，请稍后重试。");
    } finally {
      setSaving(false);
    }
  };

  const pending = busy || saving;
  return (
    <ModalWindow label="编辑作品信息" title="编辑作品信息" onClose={onClose}>
      <form className="space-y-4 pt-4" onSubmit={(event) => void submit(event)}>
        <p className="modal-hint">只修改作品在书架里的元信息（project.json），不会移动或重命名本地书库目录。</p>
        {loading ? <p className="modal-hint">正在读取作品信息…</p> : (
          <>
            <label className="field-label">作品名称
              <input value={name} maxLength={200} className="text-field" autoFocus
                onChange={(event) => { setName(event.target.value); setError(""); }} />
            </label>
            <label className="field-label">简介
              <textarea value={description} maxLength={2000} rows={5} className="text-field work-meta-textarea"
                placeholder="一句话或一段话概括作品看点（最多 2000 字）"
                onChange={(event) => { setDescription(event.target.value); setError(""); }} />
            </label>
            <label className="field-label">标签（用逗号或顿号分隔，最多 12 个）
              <input value={tagsText} className="text-field" placeholder="例如：系统流、重生、爽文"
                onChange={(event) => { setTagsText(event.target.value); setError(""); }} />
            </label>
            <label className="field-label">目标字数（单位：字，留空表示不设置）
              <input value={targetText} inputMode="numeric" className="text-field" placeholder="例如 800000"
                onChange={(event) => { setTargetText(event.target.value); setError(""); }} />
            </label>
          </>
        )}
        {error && <p role="alert" className="form-error">{error}</p>}
        <div className="modal-actions">
          <button type="button" className="secondary-button" onClick={onClose}>取消</button>
          <button type="submit" className="primary-button" disabled={loading || !name.trim() || pending}>
            {pending ? "保存中…" : "保存作品信息"}
          </button>
        </div>
      </form>
    </ModalWindow>
  );
}

/** 「删除作品」：默认只移出书架；删除本地目录需二次输入完整作品名。 */
export function WorkDeleteDialog({
  item, isCurrent, busy, onClose, onDelete,
}: {
  item: ProjectSummary;
  isCurrent: boolean;
  busy: boolean;
  onClose: () => void;
  onDelete: (summary: ProjectSummary, options: WorkDeleteOptions) => Promise<OpenWorkResult>;
}) {
  const [mode, setMode] = useState<"shelf" | "files">("shelf");
  const [confirmName, setConfirmName] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const pending = busy || submitting;
  const nameMatches = confirmName.trim() === item.name;
  const canSubmit = mode === "shelf" || nameMatches;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!canSubmit || pending) return;
    setSubmitting(true);
    setError("");
    try {
      const result = await onDelete(item, {
        deleteFiles: mode === "files",
        confirmName: confirmName.trim(),
      });
      if (result.ok) onClose();
      else setError(result.message || "删除失败，请稍后重试。");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ModalWindow label="删除作品" title="删除作品" onClose={onClose}>
      <form className="space-y-4 pt-4" onSubmit={(event) => void submit(event)}>
        <p className="modal-hint">
          要处理的作品：<strong>{item.name}</strong>
          <span className="work-info-path mt-1 block">{item.root}</span>
        </p>
        {isCurrent && (
          <p className="candidate-hint is-warn">这是当前打开的作品，删除后会关闭写作台并回到作品库。</p>
        )}
        <fieldset className="work-delete-options">
          <legend className="field-label">选择处理方式</legend>
          <label className="work-delete-option">
            <input type="radio" name="work-delete-mode" checked={mode === "shelf"}
              onChange={() => { setMode("shelf"); setError(""); }} />
            <span>
              <strong>移出书架</strong>
              <small>只从书架移除登记，本地书库目录和全部文件都保留；之后在「新建作品」里重新选择同一目录即可找回。</small>
            </span>
          </label>
          <label className="work-delete-option is-danger">
            <input type="radio" name="work-delete-mode" checked={mode === "files"}
              onChange={() => { setMode("files"); setError(""); }} />
            <span>
              <strong>删除本地书库目录并移入回收站</strong>
              <small>正文、设定、快照、备份会从原目录移出并放入本机回收站；可在「回收站」恢复，彻底删除后无法找回。</small>
            </span>
          </label>
        </fieldset>
        {mode === "files" && (
          <label className="field-label">输入作品名称「{item.name}」以确认
            <input value={confirmName} className="text-field" placeholder={item.name}
              onChange={(event) => { setConfirmName(event.target.value); setError(""); }} />
          </label>
        )}
        {error && <p role="alert" className="form-error">{error}</p>}
        <div className="modal-actions">
          <button type="button" className="secondary-button" onClick={onClose}>取消</button>
          <button type="submit" className={mode === "files" ? "danger-button" : "primary-button"}
            disabled={!canSubmit || pending}>
            {pending ? "处理中…" : mode === "files" ? "移入回收站" : "移出书架"}
          </button>
        </div>
      </form>
    </ModalWindow>
  );
}