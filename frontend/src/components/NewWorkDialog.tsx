import { useEffect, useState, type FormEvent } from "react";
import type { ShellBridge } from "../shell";
import { Icon } from "./Icon";
import { ModalWindow } from "./ModalWindow";

export interface OpenWorkResult {
  ok: boolean;
  message?: string;
}

interface NewWorkDialogProps {
  open: boolean;
  shell: ShellBridge;
  busy: boolean;
  onClose: () => void;
  onCreate: (root: string, name: string) => Promise<OpenWorkResult>;
  /** P1-5：选择「导入已有书稿」时切换到导入流程（模板化新建入口之一）。 */
  onImportInstead?: () => void;
}

/** 「新建作品」：选择本地书库目录并创建作品，成功后直接进入写作台。 */
export function NewWorkDialog({ open, shell, busy, onClose, onCreate, onImportInstead }: NewWorkDialogProps) {
  const [kind, setKind] = useState<"blank" | "import">("blank");
  const [name, setName] = useState("未命名作品");
  const [root, setRoot] = useState("");
  const [pickError, setPickError] = useState("");
  const [submitError, setSubmitError] = useState("");
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    if (!open) return;
    setKind("blank");
    setName("未命名作品");
    setRoot("");
    setPickError("");
    setSubmitError("");
  }, [open]);

  if (!open) return null;

  const chooseDirectory = async () => {
    try {
      setPickError("");
      const selected = await shell.selectDirectory();
      if (selected) setRoot(selected);
    } catch {
      setPickError("目录选择器未能打开，请重试。");
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!root || !name.trim() || busy || creating) return;
    setSubmitError("");
    setCreating(true);
    try {
      const result = await onCreate(root, name.trim());
      if (!result.ok) {
        setSubmitError(result.message || "书库未能打开，请确认目录有效且具有写入权限。");
      }
    } finally {
      setCreating(false);
    }
  };

  const pending = busy || creating;
  return (
    <ModalWindow label="新建作品" title="新建作品" onClose={onClose}>
      <form className="space-y-4 pt-4" onSubmit={(event) => void submit(event)}>
        <p className="modal-hint">选择本地书库目录，创建后直接进入写作台。只写入你选择的目录，不扫描其他文件。</p>
        <div className="field-label">从哪里开始
          <div className="work-kind-picker" role="radiogroup" aria-label="作品类型">
            <button type="button" role="radio" aria-checked={kind === "blank"}
              className={kind === "blank" ? "is-active" : ""} onClick={() => setKind("blank")}>
              <strong>空白作品</strong>
              <small>新建空书库，从第一章开始写</small>
            </button>
            <button type="button" role="radio" aria-checked={kind === "import"}
              className={kind === "import" ? "is-active" : ""} onClick={() => onImportInstead?.()}>
              <strong>导入已有书稿</strong>
              <small>TXT / Markdown / DOCX，预览分章后入库</small>
            </button>
          </div>
        </div>
        <label className="field-label">作品名称
          <input value={name} onChange={(event) => setName(event.target.value)}
            maxLength={200} required className="text-field" placeholder="例如：雾都余烬" />
        </label>
        <div className="field-label">书库目录
          <button type="button" onClick={() => void chooseDirectory()} className="directory-field">
            <Icon name="folder" className="h-5 w-5 shrink-0" />
            <span className={root ? "text-ink" : "text-muted"}>{root || "选择本地文件夹"}</span>
            <span className="directory-action">浏览</span>
          </button>
        </div>
        {(pickError || submitError) && <p role="alert" className="form-error">{pickError || submitError}</p>}
        <div className="modal-actions">
          <button type="button" className="secondary-button" onClick={onClose}>取消</button>
          <button type="submit" disabled={!root || !name.trim() || pending} className="primary-button">
            {pending ? "正在打开书库…" : "进入工作台"}
            {!pending && <Icon name="chevron" className="h-4 w-4" />}
          </button>
        </div>
      </form>
    </ModalWindow>
  );
}
