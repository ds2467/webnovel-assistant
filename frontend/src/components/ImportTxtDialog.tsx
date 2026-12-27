import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { DocumentImportInput, DocumentImportPreview } from "../types";
import type { ShellBridge } from "../shell";
import { Icon } from "./Icon";
import { ModalWindow } from "./ModalWindow";
import type { OpenWorkResult } from "./NewWorkDialog";
import { readTextFile } from "../lib/files";

interface ImportTxtDialogProps {
  open: boolean;
  shell: ShellBridge;
  api?: WorkbenchApi;
  busy: boolean;
  onClose: () => void;
  onImport: (
    root: string, name: string, payload: DocumentImportInput,
  ) => Promise<OpenWorkResult>;
}

const MAX_IMPORT_CHARS = 2_000_000;
const MAX_DOCX_BYTES = 30_000_000;
const SUPPORTED_FILE = /\.(txt|md|markdown|docx)$/i;

const FORMAT_LABELS: Record<DocumentImportPreview["format"], string> = {
  txt: "TXT 文本",
  markdown: "Markdown",
  docx: "DOCX",
};

async function readBase64File(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result ?? "");
      const comma = result.indexOf(",");
      resolve(comma >= 0 ? result.slice(comma + 1) : "");
    };
    reader.onerror = () => reject(new Error("read failed"));
    reader.readAsDataURL(file);
  });
}

function titleFromFilename(filename: string): string {
  return filename.replace(SUPPORTED_FILE, "").trim() || "未命名作品";
}

/** 导入书籍：支持 TXT / Markdown / DOCX，先分章预览再存为新作品。 */
export function ImportTxtDialog({
  open, shell, api, busy, onClose, onImport,
}: ImportTxtDialogProps) {
  const [filename, setFilename] = useState("");
  const [payload, setPayload] = useState<DocumentImportInput | null>(null);
  const [preview, setPreview] = useState<DocumentImportPreview | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [name, setName] = useState("");
  const [autoName, setAutoName] = useState("");
  const [root, setRoot] = useState("");
  const [error, setError] = useState("");
  const [importing, setImporting] = useState(false);
  const selectionVersion = useRef(0);

  useEffect(() => {
    selectionVersion.current += 1;
    if (!open) return;
    setFilename(""); setPayload(null); setPreview(null); setPreviewing(false);
    setName(""); setAutoName(""); setRoot(""); setError("");
  }, [open]);

  if (!open) return null;

  const clearSelection = () => {
    selectionVersion.current += 1;
    setFilename(""); setPayload(null); setPreview(null); setPreviewing(false);
  };

  const chooseFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    clearSelection();
    const requestVersion = selectionVersion.current;
    const isCurrent = () => selectionVersion.current === requestVersion;
    setError("");
    if (!SUPPORTED_FILE.test(file.name)) {
      clearSelection();
      setError("仅支持导入 TXT / Markdown / DOCX 格式的文件（.txt / .md / .docx）");
      return;
    }
    if (!api) {
      clearSelection();
      setError("本地服务尚未就绪，无法解析导入文件。");
      return;
    }
    const isDocx = /\.docx$/i.test(file.name);
    let nextPayload: DocumentImportInput;
    try {
      if (isDocx) {
        if (file.size > MAX_DOCX_BYTES) {
          clearSelection();
          setError("DOCX 文件超过 30 MB 上限，请拆分后再导入。");
          return;
        }
        const base64 = await readBase64File(file);
        if (!isCurrent()) return;
        if (!base64) {
          clearSelection();
          setError("DOCX 文件内容为空，无法导入。");
          return;
        }
        nextPayload = { filename: file.name, contentBase64: base64 };
      } else {
        const text = await readTextFile(file);
        if (!isCurrent()) return;
        if (!text.trim()) {
          clearSelection();
          setError("文件内容为空，无法导入。");
          return;
        }
        if (text.length > MAX_IMPORT_CHARS) {
          clearSelection();
          setError(`文件超过 ${MAX_IMPORT_CHARS.toLocaleString("zh-CN")} 字上限，请拆分后再导入。`);
          return;
        }
        nextPayload = { filename: file.name, content: text };
      }
    } catch {
      if (!isCurrent()) return;
      clearSelection();
      setError(isDocx ? "DOCX 文件读取失败，请重试。" : "文件读取失败，请重试。");
      return;
    }

    setPreviewing(true);
    try {
      const parsed = await api.previewImport(nextPayload);
      if (!isCurrent()) return;
      setPreview(parsed);
      setFilename(file.name);
      setPayload(nextPayload);
      const nextAutoName = titleFromFilename(file.name);
      const previousAutoName = autoName;
      setName((current) => {
        const trimmed = current.trim();
        return !trimmed || trimmed === previousAutoName ? nextAutoName : current;
      });
      setAutoName(nextAutoName);
    } catch (caught) {
      if (!isCurrent()) return;
      clearSelection();
      setError(caught instanceof ApiError && caught.message
        ? caught.message : "文件解析失败，请检查格式后重试。");
    } finally {
      if (isCurrent()) setPreviewing(false);
    }
  };

  const chooseDirectory = async () => {
    try {
      setError("");
      const selected = await shell.selectDirectory();
      if (selected) setRoot(selected);
    } catch {
      setError("目录选择器未能打开，请重试。");
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!filename || !payload || !preview) { setError("请先选择要导入的书籍文件。"); return; }
    if (!root) { setError("请选择用来存放书库的本地目录。"); return; }
    if (!name.trim()) { setError("请填写作品名称。"); return; }
    if (busy || importing) return;
    setError("");
    setImporting(true);
    try {
      const result = await onImport(root, name.trim(), payload);
      if (!result.ok) setError(result.message || "导入失败，请检查文件与目录权限后重试。");
    } finally {
      setImporting(false);
    }
  };

  const pending = busy || importing || previewing;
  return (
    <ModalWindow label="导入书籍" title="导入书籍" onClose={onClose}>
      <form className="space-y-4 pt-4" onSubmit={(event) => void submit(event)}>
        <p className="modal-hint">
          支持 TXT / Markdown（.md）/ DOCX：TXT 按独占一行的「第 X 章」分章，Markdown 按标题分章，DOCX 读取正文段落。
          选择文件后先分章预览，确认后导入为新作品。
        </p>
        <label className="field-label">书籍文件
          <input type="file" accept=".txt,.md,.markdown,.docx,text/plain,text/markdown"
            aria-label="选择导入文件"
            onChange={(event) => void chooseFile(event)} className="txt-file-input" />
        </label>
        {previewing && <p className="s1-hint" role="status">正在解析并生成分章预览…</p>}
        {preview && (
          <section className="import-preview" aria-label="分章预览">
            <div className="import-preview-head">
              <div>
                <strong>{filename}</strong>
                <span>
                  {FORMAT_LABELS[preview.format]} · {preview.chapterCount} 章 ·{" "}
                  {preview.totalChars.toLocaleString("zh-CN")} 字
                </span>
              </div>
              <button type="button" className="link-button" onClick={clearSelection}>重新选择</button>
            </div>
            {preview.note && <p className="s1-hint">{preview.note}</p>}
            <ol className="import-preview-list">
              {preview.chapters.slice(0, 50).map((item, index) => (
                <li key={`${item.title}-${index}`}>
                  <div><strong>{item.title}</strong><span>{item.charCount} 字</span></div>
                  {item.preview && <p>{item.preview}</p>}
                </li>
              ))}
            </ol>
            {preview.chapterCount > 50 && (
              <p className="s1-hint">仅展示前 50 章，确认后将导入全部 {preview.chapterCount} 章。</p>
            )}
          </section>
        )}
        <label className="field-label">作品名称
          <input value={name} onChange={(event) => setName(event.target.value)}
            maxLength={200} className="text-field" placeholder="默认取文件名" />
        </label>
        <div className="field-label">书库目录
          <button type="button" onClick={() => void chooseDirectory()} className="directory-field">
            <Icon name="folder" className="h-5 w-5 shrink-0" />
            <span className={root ? "text-ink" : "text-muted"}>{root || "选择本地文件夹"}</span>
            <span className="directory-action">浏览</span>
          </button>
        </div>
        {error && <p role="alert" className="form-error">{error}</p>}
        <div className="modal-actions">
          <button type="button" className="secondary-button" onClick={onClose}>取消</button>
          <button type="submit" disabled={!filename || !payload || !preview || !root || !name.trim() || pending}
            className="primary-button">
            {previewing ? "解析中…" : pending ? "正在导入…" : "开始导入"}
          </button>
        </div>
      </form>
    </ModalWindow>
  );
}