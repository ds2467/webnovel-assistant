import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import type { ShellBridge } from "../shell";
import { Icon } from "./Icon";
import { ModalWindow } from "./ModalWindow";
import type { OpenWorkResult } from "./NewWorkDialog";

interface ImportTxtDialogProps {
  open: boolean;
  shell: ShellBridge;
  busy: boolean;
  onClose: () => void;
  onImport: (root: string, name: string, filename: string, content: string) => Promise<OpenWorkResult>;
}

const MAX_IMPORT_CHARS = 2_000_000;

async function readTextFile(file: File): Promise<string> {
  if (typeof file.text === "function") return file.text();
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(new Error("read failed"));
    reader.readAsText(file);
  });
}

function titleFromFilename(filename: string): string {
  return filename.replace(/\.txt$/i, "").trim() || "未命名作品";
}

/** 导入 TXT 书籍：只接受 .txt，按章节标题自动分章，存为新作品。 */
export function ImportTxtDialog({ open, shell, busy, onClose, onImport }: ImportTxtDialogProps) {
  const [filename, setFilename] = useState("");
  const [content, setContent] = useState("");
  const [name, setName] = useState("");
  const [root, setRoot] = useState("");
  const [error, setError] = useState("");
  const [importing, setImporting] = useState(false);

  useEffect(() => {
    if (!open) return;
    setFilename(""); setContent(""); setName(""); setRoot(""); setError("");
  }, [open]);

  if (!open) return null;

  const chooseFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    setError("");
    if (!/\.txt$/i.test(file.name)) {
      setFilename(""); setContent("");
      setError("仅支持导入 TXT 格式的文本文件（.txt）");
      return;
    }
    try {
      const text = await readTextFile(file);
      if (!text.trim()) {
        setFilename(""); setContent("");
        setError("TXT 文件内容为空，无法导入。");
        return;
      }
      if (text.length > MAX_IMPORT_CHARS) {
        setFilename(""); setContent("");
        setError(`TXT 文件超过 ${MAX_IMPORT_CHARS.toLocaleString("zh-CN")} 字上限，请拆分后再导入。`);
        return;
      }
      setFilename(file.name);
      setContent(text);
      setName((current) => current.trim() || titleFromFilename(file.name));
    } catch {
      setFilename(""); setContent("");
      setError("TXT 文件读取失败，请重试。");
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
    if (!filename || !content) { setError("请先选择要导入的 TXT 文件。"); return; }
    if (!root) { setError("请选择用来存放书库的本地目录。"); return; }
    if (!name.trim()) { setError("请填写作品名称。"); return; }
    if (busy || importing) return;
    setError("");
    setImporting(true);
    try {
      const result = await onImport(root, name.trim(), filename, content);
      if (!result.ok) setError(result.message || "导入失败，请检查 TXT 文件与目录权限后重试。");
    } finally {
      setImporting(false);
    }
  };

  const pending = busy || importing;
  return (
    <ModalWindow label="导入书籍（TXT）" title="导入书籍" onClose={onClose}>
      <form className="space-y-4 pt-4" onSubmit={(event) => void submit(event)}>
        <p className="modal-hint">仅支持 TXT 格式：按独占一行的「第 X 章」标题自动分章，序言会导为「序章」。导入后可在写作台逐章修改。</p>
        <label className="field-label">TXT 文件
          <input type="file" accept=".txt,text/plain" aria-label="选择 TXT 文件"
            onChange={(event) => void chooseFile(event)} className="txt-file-input" />
        </label>
        {filename && (
          <p className="import-file-note">
            <Icon name="check" className="h-3.5 w-3.5" />
            {filename} · {content.length.toLocaleString("zh-CN")} 字
          </p>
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
          <button type="submit" disabled={!filename || !content || !root || !name.trim() || pending}
            className="primary-button">
            {pending ? "正在导入…" : "开始导入"}
          </button>
        </div>
      </form>
    </ModalWindow>
  );
}
